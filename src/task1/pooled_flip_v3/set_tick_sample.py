"""Audit the official public SET ITCH JSON-lines sample and reconstruct cutoff states."""
from __future__ import annotations

import argparse
import io
import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..minute_research.data import sha256, write_json
from ..target import official_set_tick_size

INVALID_PRICE = -2147483648


@dataclass
class Book:
    maximum_level: int = 10
    levels: dict[str, list[dict]] = field(default_factory=lambda: {'B': [], 'A': []})

    def update(self, message: dict) -> None:
        self.maximum_level = int(message['maximumLevel'])
        for item in message.get('items', []):
            side, level, action = item['side'], int(item['level']) - 1, item['levelUpdateAction']
            values = self.levels[side]
            if action == 'D':
                count = int(item['numberOfDeletes'])
                if count <= 0 or level < 0 or level >= len(values):
                    raise ValueError(f'Invalid book deletion: {item}')
                del values[level:level + count]
            else:
                entry = {'price': int(item['price']), 'quantity': int(item['quantity'])}
                # INVALID_PRICE is a documented MP/ATO/ATC sentinel and can
                # carry real queue quantity. Preserve the level but suppress
                # price-derived features while it is best.
                if entry['quantity'] < 0 or level < 0:
                    raise ValueError(f'Invalid book level: {item}')
                if action == 'N':
                    if level > len(values):
                        raise ValueError(f'Book insertion skipped levels: {item}')
                    values.insert(level, entry)
                elif action == 'C':
                    if level >= len(values):
                        raise ValueError(f'Book change references absent level: {item}')
                    values[level] = entry
                else:
                    raise ValueError(f'Unknown book action: {action}')
            del values[self.maximum_level:]

    def best(self, side: str) -> dict | None:
        return self.levels[side][0] if self.levels[side] else None


def _scaled(raw: int | None, decimals: int) -> float:
    return np.nan if raw is None or raw == INVALID_PRICE else raw / (10 ** decimals)


def _depth_imbalance(book: Book, levels: int) -> float:
    bid = sum(item['quantity'] for item in book.levels['B'][:levels])
    ask = sum(item['quantity'] for item in book.levels['A'][:levels])
    return (bid - ask) / (bid + ask) if bid + ask else np.nan


def _ofi(previous: tuple[int, int, int, int] | None, current: tuple[int, int, int, int] | None) -> float:
    if previous is None or current is None:
        return np.nan
    b0, B0, a0, A0 = previous
    b1, B1, a1, A1 = current
    return float((b1 >= b0) * B1 - (b1 <= b0) * B0 - (a1 <= a0) * A1 + (a1 >= a0) * A0)


def _top(book: Book) -> tuple[int, int, int, int] | None:
    bid, ask = book.best('B'), book.best('A')
    return None if (bid is None or ask is None or bid['price'] == INVALID_PRICE
                    or ask['price'] == INVALID_PRICE) else (
        bid['price'], bid['quantity'], ask['price'], ask['quantity'])


def _snapshot(symbol: str, cutoff_ns: int, directory: dict, book: Book, state: str | None,
              last_quote_ns: int | None, trades: dict[str, dict], ofi_events: list[tuple[int, float]],
              equilibrium: dict | None) -> dict:
    decimals = int(directory['decimalsInPrice'])
    top = _top(book)
    cutoff = pd.Timestamp(cutoff_ns, tz='UTC').tz_convert('Asia/Bangkok')
    row = {'symbol': symbol, 'cutoff': cutoff, 'state': state, 'book_levels_bid': len(book.levels['B']),
           'book_levels_ask': len(book.levels['A']), 'quote_age_seconds': (cutoff_ns-last_quote_ns)/1e9 if last_quote_ns else np.nan}
    if top:
        b, B, a, A = top
        bid, ask = _scaled(b, decimals), _scaled(a, decimals)
        tick = float(official_set_tick_size((bid + ask) / 2))
        row.update(best_bid=bid, best_ask=ask, spread_ticks=(ask-bid)/tick,
                   imbalance_1=_depth_imbalance(book, 1), imbalance_5=_depth_imbalance(book, 5),
                   imbalance_10=_depth_imbalance(book, 10),
                   weighted_mid=(ask*B + bid*A)/(B+A) if B+A else np.nan)
    for minutes in [1, 5, 15, 30]:
        start = cutoff_ns - minutes * 60 * 1_000_000_000
        active = [trade for trade in trades.values() if start < int(trade['messageTime']) <= cutoff_ns]
        signed = sum((1 if trade.get('aggressor') == 'B' else -1 if trade.get('aggressor') == 'A' else 0)
                     * int(trade['quantity']) for trade in active)
        volume = sum(int(trade['quantity']) for trade in active)
        row[f'trade_imbalance_{minutes}m'] = signed/volume if volume else np.nan
        row[f'trade_count_{minutes}m'] = len(active)
        row[f'ofi_{minutes}m'] = float(sum(value for time, value in ofi_events if start < time <= cutoff_ns and np.isfinite(value)))
    auction_state = bool(state and 'CLOSE' in state.upper())
    row['equilibrium_available_in_current_auction'] = bool(auction_state and equilibrium and equilibrium.get('price') != INVALID_PRICE)
    if row['equilibrium_available_in_current_auction']:
        row['equilibrium_price'] = _scaled(equilibrium['price'], decimals)
        bidq, askq = int(equilibrium['bidQuantity']), int(equilibrium['askQuantity'])
        row['equilibrium_imbalance'] = (bidq-askq)/(bidq+askq) if bidq+askq else np.nan
    else:
        row['equilibrium_price'] = np.nan
        row['equilibrium_imbalance'] = np.nan
    return row


def audit_sample(path: Path, symbols: list[str], cutoffs: list[str]) -> tuple[pd.DataFrame, dict]:
    with zipfile.ZipFile(path) as outer:
        if outer.testzip() is not None:
            raise ValueError('Outer sample ZIP failed CRC')
        candidates = [name for name in outer.namelist() if 'Sample Data - 20230508 onwards/1.4 ' in name]
        if len(candidates) != 1:
            raise ValueError('Expected one post-2023 all-in-one sample')
        nested_bytes = outer.read(candidates[0])
    with zipfile.ZipFile(io.BytesIO(nested_bytes)) as nested:
        if nested.testzip() is not None or len(nested.namelist()) != 1:
            raise ValueError('Nested sample ZIP failed validation')
        member = nested.namelist()[0]
        directories, target_ids, events, counts = {}, {}, [], {}
        parse_errors, time_regressions, previous_time = 0, 0, None
        type_previous: dict[tuple[str, str], int] = {}
        type_regressions: dict[str, int] = {}
        with nested.open(member) as stream:
            for line_number, line in enumerate(stream, start=1):
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    parse_errors += 1
                    continue
                timestamp = message.get('messageTime')
                if timestamp is not None and previous_time is not None and timestamp < previous_time:
                    time_regressions += 1
                if timestamp is not None:
                    previous_time = timestamp
                if message.get('msgType') == 'R' and message.get('symbol') in symbols and message.get('financialProduct') == 'CS':
                    symbol = message['symbol']; directories[symbol] = message; target_ids[message['orderBookId']] = symbol
                symbol = target_ids.get(message.get('orderBookId'))
                if symbol:
                    key = (symbol, str(message.get('msgType')))
                    if key in type_previous and int(message.get('messageTime', 0)) < type_previous[key]:
                        label = f'{key[0]}:{key[1]}'
                        type_regressions[label] = type_regressions.get(label, 0) + 1
                    type_previous[key] = int(message.get('messageTime', 0))
                    events.append((int(message.get('messageTime', 0)), line_number, symbol, message))
                    counts[f'{symbol}:{message.get("msgType")}'] = counts.get(f'{symbol}:{message.get("msgType")}', 0) + 1
    if set(directories) != set(symbols) or parse_errors:
        raise ValueError(f'Missing directories or JSON failures: {directories.keys()}, errors={parse_errors}')
    events.sort(key=lambda item: (item[0], item[1]))
    trade_ids: dict[str, dict[str, dict]] = {symbol: {} for symbol in symbols}
    books = {symbol: Book() for symbol in symbols}
    states = {symbol: None for symbol in symbols}
    last_quote = {symbol: None for symbol in symbols}
    equilibria = {symbol: None for symbol in symbols}
    ofi_events: dict[str, list[tuple[int, float]]] = {symbol: [] for symbol in symbols}
    invalid_book_updates, crossed_snapshots = 0, 0
    sample_date = pd.Timestamp('2023-04-03', tz='Asia/Bangkok')
    deadlines = [(str(cutoff), int((sample_date + pd.Timedelta(cutoff+':00' if len(cutoff)==5 else cutoff)).tz_convert('UTC').value))
                 for cutoff in cutoffs]
    deadline_index, rows = 0, []

    def capture_until(timestamp: int) -> None:
        nonlocal deadline_index, crossed_snapshots
        while deadline_index < len(deadlines) and timestamp > deadlines[deadline_index][1]:
            _, cutoff_ns = deadlines[deadline_index]
            for symbol in symbols:
                row = _snapshot(symbol, cutoff_ns, directories[symbol], books[symbol], states[symbol],
                                last_quote[symbol], trade_ids[symbol], ofi_events[symbol], equilibria[symbol])
                if pd.notna(row.get('best_bid')) and row['best_bid'] > row['best_ask']:
                    crossed_snapshots += 1
                rows.append(row)
            deadline_index += 1

    for timestamp, _, symbol, message in events:
        capture_until(timestamp)
        kind = message['msgType']
        if kind == 'b':
            previous = _top(books[symbol])
            try:
                books[symbol].update(message)
            except ValueError:
                invalid_book_updates += 1
                raise
            ofi_events[symbol].append((timestamp, _ofi(previous, _top(books[symbol]))))
            last_quote[symbol] = timestamp
        elif kind == 'i':
            deal = str(message['dealId'])
            if int(message['action']) == 1:
                trade_ids[symbol][deal] = message
            elif int(message['action']) == 3:
                trade_ids[symbol].pop(deal, None)
        elif kind == 'O':
            states[symbol] = message['stateName']
        elif kind == 'Z':
            equilibria[symbol] = message
    capture_until(2**63-1)
    frame = pd.DataFrame(rows)
    audit = {'status': 'PARSER_SAMPLE_PASS', 'source_sha256': sha256(path), 'outer_member': candidates[0],
             'nested_member': member, 'sample_date': '2023-04-03', 'symbols': symbols, 'cutoffs': cutoffs,
             'directories': {symbol: {'orderBookId': directories[symbol]['orderBookId'],
                                      'decimalsInPrice': directories[symbol]['decimalsInPrice'],
                                      'maximum_levels_observed': books[symbol].maximum_level} for symbol in symbols},
             'message_counts': counts, 'json_parse_errors': parse_errors, 'file_order_time_regressions': time_regressions,
             'target_within_message_type_time_regressions': type_regressions,
             'invalid_book_updates': invalid_book_updates, 'crossed_cutoff_snapshots': crossed_snapshots,
             'limitations': ['One public sample day cannot estimate accuracy or historical coverage.',
                             'Events are sorted by messageTime with file line order as equal-time tie break.',
                             'Historical entitlement and live delivery are still required for a model.']}
    return frame, audit


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sample', default='data/processed/task1-minute-controlled-v1/reference_specs/SET_Tick_Data_Sample_File.zip')
    parser.add_argument('--output', default='data/processed/task1-pooled-flip-v3')
    args = parser.parse_args()
    frame, audit = audit_sample(Path(args.sample), ['ADVANC', 'KBANK'], ['15:45', '16:34:59'])
    output = Path(args.output)
    frame.to_csv(output / 'set_tick_sample_features.csv', index=False)
    write_json(output / 'set_tick_sample_audit.json', audit)
    print(frame.to_string(index=False))
    print(json.dumps(audit, indent=2))


if __name__ == '__main__':
    main()
