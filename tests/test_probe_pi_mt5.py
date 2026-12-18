"""Candidate feed checks, using fixture bars rather than claiming live evidence."""
from datetime import UTC, datetime, timedelta
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts.probe_pi_mt5 import Observations, main


class ProbeTests(unittest.TestCase):
    def setUp(self):
        self.received = datetime(2026, 11, 10, 3, 3, tzinfo=UTC)
        self.start = self.received - timedelta(minutes=2)
        self.bar = dict(time=int(self.start.timestamp()), open=100, high=102, low=99,
                        close=101, tick_volume=7, real_volume=500, spread=1)
        self.state = Observations()

    def observe(self, bars, received=None):
        return self.state.observe('ADVANC', bars, received or self.received, 180)

    def test_separate_clocks_volumes_and_closed_latest_bar(self):
        events = self.observe([self.bar, {**self.bar, 'time': int(self.received.timestamp())}])
        row, quality = events
        self.assertEqual(row['bar_time_bangkok'], '2026-11-10T10:01:00+07:00')
        self.assertEqual(row['received_at_utc'], self.received.isoformat())
        self.assertEqual((row['real_volume'], row['tick_volume']), (500, 7))
        self.assertEqual(quality['unfinished_rows'], 1)
        self.assertTrue(quality['fresh'])

    def test_unchanged_poll_deduplicates_but_revisions_keep_actual_receipt(self):
        self.observe([self.bar])
        events = self.observe([self.bar, self.bar])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['unchanged_rows'], 1)
        self.assertEqual(events[0]['duplicate_rows'], 1)
        later = self.received + timedelta(seconds=10)
        row = self.observe([{**self.bar, 'close': 102}], later)[0]
        self.assertEqual(row['revision_no'], 1)
        self.assertEqual(row['received_at_utc'], later.isoformat())

    def test_invalid_or_future_rows_reject_entire_cycle(self):
        changes = ({'high': 99}, {'close': float('nan')}, {'open': 0}, {'low': -1},
                   {'real_volume': -1}, {'tick_volume': 0.5}, {'spread': float('inf')},
                   {'time': self.bar['time'] + 1},
                   {'time': int((self.received + timedelta(minutes=1)).timestamp())})
        for change in changes:
            with self.subTest(change=change):
                events = self.observe([self.bar, {**self.bar, **change}])
                self.assertEqual(len(events), 1)
                self.assertFalse(events[0]['fresh'])
        self.assertEqual(self.state.seen, {})

    def test_conflicting_duplicate_is_not_silently_admitted(self):
        events = self.observe([self.bar, {**self.bar, 'close': 102}])
        self.assertEqual(events[0]['invalid_rows'], 1)
        self.assertEqual(self.state.seen, {})

    def test_overlapping_window_recovers_bars_and_reports_gaps_without_filling(self):
        self.observe([self.bar])
        earlier = {**self.bar, 'time': self.bar['time'] - 120}
        events = self.observe([self.bar, earlier])
        self.assertEqual(sum(e['type'] == 'bar_observation' for e in events), 1)
        self.assertEqual(events[-1]['unobserved_grid_minutes'], 1)
        self.assertEqual(len(self.state.seen), 2)

    def test_live_proof_requires_multiple_new_bars_for_every_requested_symbol(self):
        self.observe([self.bar])
        self.observe([self.bar])
        self.assertFalse(self.state.verified(['ADVANC']))
        self.observe([{**self.bar, 'time': self.bar['time'] + 60}])
        self.assertTrue(self.state.verified(['ADVANC']))
        self.assertFalse(self.state.verified(['ADVANC', 'KBANK']))
        self.observe([], self.received + timedelta(hours=1))
        self.assertFalse(self.state.verified(['ADVANC']))

    def test_stale_or_empty_response_cannot_prove_live_data(self):
        self.assertFalse(self.observe([self.bar], self.received + timedelta(hours=1))[-1]['fresh'])
        self.assertFalse(self.observe([])[-1]['fresh'])
        self.assertFalse(self.state.verified(['ADVANC']))

    def test_receipt_must_be_timezone_aware(self):
        with self.assertRaises(ValueError):
            self.observe([self.bar], self.received.replace(tzinfo=None))

    def test_explicit_broker_wall_clock_preserves_raw_timestamp(self):
        raw = self.bar['time'] + 7 * 3600
        self.assertFalse(self.observe([{**self.bar, 'time': raw}])[-1]['fresh'])
        state = Observations('broker-wall-bangkok')
        row, quality = state.observe('ADVANC', [{**self.bar, 'time': raw}], self.received, 180)
        self.assertEqual(row['raw_mt5_epoch'], raw)
        self.assertEqual(row['bar_time_utc'], self.start.isoformat())
        self.assertEqual(row['bar_time_bangkok'], '2026-11-10T10:01:00+07:00')
        self.assertEqual(row['clock_mode'], 'broker-wall-bangkok')
        self.assertTrue(quality['fresh'])

    def test_existing_session_still_refuses_non_demo_before_reading(self):
        mt5 = Mock(ACCOUNT_TRADE_MODE_DEMO=0)
        mt5.initialize.return_value = True
        mt5.terminal_info.return_value = SimpleNamespace(connected=True)
        mt5.account_info.return_value = SimpleNamespace(trade_mode=2)
        with (patch.dict('sys.modules', {'MetaTrader5': mt5}),
              patch.dict('os.environ', {}, clear=True),
              patch('sys.argv', ['probe', '--existing-session']),
              patch('builtins.print')):
            self.assertEqual(main(), 1)
        self.assertNotIn('login', mt5.initialize.call_args.kwargs)
        mt5.copy_rates_from_pos.assert_not_called()
        mt5.shutdown.assert_called_once()

    def test_portable_initialization_uses_bounded_timeout(self):
        mt5 = Mock()
        mt5.initialize.return_value = False
        mt5.last_error.return_value = (-10005, 'fixture')
        with (patch.dict('sys.modules', {'MetaTrader5': mt5}),
              patch.dict('os.environ', {'MT5_LOGIN': '123', 'MT5_PASSWORD': 'fixture', 'MT5_SERVER': 'fixture'}),
              patch('sys.argv', ['probe', '--portable', '--timeout-seconds', '180']),
              patch('builtins.print')):
            self.assertEqual(main(), 1)
        self.assertTrue(mt5.initialize.call_args.kwargs['portable'])
        self.assertEqual(mt5.initialize.call_args.kwargs['timeout'], 180000)

    def test_demo_gate_and_unproven_collection_exit_unsuccessfully(self):
        for mode in (0, 2):
            with self.subTest(mode=mode), TemporaryDirectory() as directory:
                mt5 = Mock(ACCOUNT_TRADE_MODE_DEMO=0, TIMEFRAME_M1=1)
                mt5.initialize.return_value = True
                mt5.terminal_info.return_value = SimpleNamespace(connected=True)
                mt5.account_info.return_value = SimpleNamespace(trade_mode=mode, company='Fixture broker')
                mt5.symbol_info.return_value = SimpleNamespace(currency_profit='THB', chart_mode=0, trade_calc_mode=0)
                mt5.symbol_select.return_value = True
                mt5.copy_rates_from_pos.return_value = [self.bar]
                output = Path(directory) / 'observations.jsonl'
                with (patch.dict('sys.modules', {'MetaTrader5': mt5}),
                      patch.dict('os.environ', {'MT5_LOGIN': '123', 'MT5_PASSWORD': 'fixture',
                                 'MT5_SERVER': 'fixture', 'MT5_SYMBOLS': 'ADVANC'}),
                      patch('sys.argv', ['probe', '--minutes', '15', '--output', str(output)]),
                      patch('scripts.probe_pi_mt5.datetime', wraps=datetime) as clock,
                      patch('scripts.probe_pi_mt5.time.monotonic', side_effect=[0, 0, 0, 0, 900, 900]),
                      patch('scripts.probe_pi_mt5.time.sleep'), patch('builtins.print')):
                    clock.now.return_value = self.received
                    self.assertEqual(main(), 1)
                mt5.shutdown.assert_called_once()
                if mode == 2:
                    mt5.copy_rates_from_pos.assert_not_called()
                else:
                    self.assertIn('LIVE_DATA_UNVERIFIED', output.read_text())


if __name__ == '__main__':
    unittest.main()
