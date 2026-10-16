from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from src.live_fetcher.operations.server import Application


ROOT = Path(__file__).resolve().parents[1]
ASSET_FILES = (
    "index.html",
    "dashboard/styles.css",
    "dashboard/app.js",
    "dashboard/api.js",
    "dashboard/charts.js",
    "dashboard/format.js",
    "dashboard/demo.js",
)


def dashboard_source() -> str:
    return "\n".join((ROOT / "public" / name).read_text() for name in ASSET_FILES)


class DashboardTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_daily_chart_uses_bounded_official_history_range(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "api.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ getCandles, validHistoryRange }} from {module!r};
          assert.equal(validHistoryRange('2026-10-01', '2026-10-31'), true);
          assert.equal(validHistoryRange('2026-10-02', '2026-10-01'), false);
          assert.equal(validHistoryRange('2026-10-01', '2026-11-01'), false);
          assert.equal(validHistoryRange('2026-02-30', '2026-03-01'), false);
          let requested='';
          const rows=await getCandles('ADVANC','1d','2026-10-31','2026-10-01','2026-10-31',async url=>{{
            requested=url;
            return {{ok:true,json:async()=>({{candles:[{{trade_date:'2026-10-01',source:'set_web_daily',open:100,high:103,low:99,close:102}}]}})}};
          }});
          const query=new URL(requested,'https://dashboard.invalid').searchParams;
          assert.equal(query.get('source'),'set_web_daily');
          assert.equal(query.get('interval'),'1d');
          assert.equal(query.get('from'),'2026-10-01');
          assert.equal(query.get('to'),'2026-10-31');
          assert.equal(rows[0].close,102);
          assert.equal(rows[0].timestamp,'2026-10-01T00:00:00+07:00');
          assert.deepEqual(await getCandles('BBL','1d','2026-10-31','2026-10-01','2026-10-31',async()=>{{throw Error('must not fetch')}}),[]);
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_chart_window_tracks_latest_until_panned_and_reset_restores_following(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "charts.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ followLatest, resetLatest, chartWidth, hoverIndex, xLabelIndexes, shouldRedrawChart }} from {module!r};
          const view = {{start: 0, count: 0, followLatest: true, zoomed: false}};
          followLatest(view, 10);
          assert.deepEqual([view.start, view.count], [0, 10]);
          followLatest(view, 12); // untouched view keeps all history visible
          assert.deepEqual([view.start, view.count], [0, 12]);
          view.zoomed = true; view.count = 4; view.start = 8;
          followLatest(view, 12); // deliberately zoomed at the right edge
          assert.deepEqual([view.start, view.count], [8, 4]);
          followLatest(view, 10); // unchanged refresh
          assert.deepEqual([view.start, view.count], [6, 4]);
          followLatest(view, 12); // appended rows preserve window size
          assert.deepEqual([view.start, view.count], [8, 4]);
          view.followLatest = false; view.start = 2;
          followLatest(view, 13); // a manual pan stays where the user put it
          assert.deepEqual([view.start, view.count], [2, 4]);
          followLatest(view, 3); // shrink clamps the range safely
          assert.deepEqual([view.start, view.count], [0, 3]);
          resetLatest(view, 3);
          assert.equal(view.followLatest, true);
          assert.equal(view.zoomed, false);
          followLatest(view, 5);
          assert.deepEqual([view.start, view.count], [0, 5]);
          assert.equal(chartWidth(0, 390), 334);
          const mobileWidth = chartWidth(332, 390), left = 54, right = mobileWidth - 16;
          assert.equal(hoverIndex(left, 0, mobileWidth, mobileWidth, left, right, 8, 4, 12), 8);
          assert.equal(hoverIndex(right, 0, mobileWidth, mobileWidth, left, right, 8, 4, 12), 11);
          assert.deepEqual(xLabelIndexes(12, 262), [0, 3, 6, 9]);
          assert.deepEqual(xLabelIndexes(100, 262), [0, 25, 50, 75]);
          assert.equal(shouldRedrawChart('unavailable'), false);
          assert.equal(shouldRedrawChart('ok'), true);
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_api_failures_are_independent_and_invalid_dates_are_rejected(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "api.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ fetchJson, settleApis, validTradeDate, isCurrentRefresh }} from {module!r};
          const ok = async () => ({{ok: true, json: async () => ({{candles: [{{close: 12}}]}})}});
          const fail = async () => ({{ok: false, json: async () => ({{}})}});
          let [health, candles] = await settleApis(fetchJson('/api/health', fail), fetchJson('/api/candles', ok));
          assert.equal(health.status, 'rejected');
          assert.equal(candles.status, 'fulfilled');
          [health, candles] = await settleApis(fetchJson('/api/health', ok), fetchJson('/api/candles', fail));
          assert.equal(health.status, 'fulfilled');
          assert.equal(candles.status, 'rejected');
          assert.equal(validTradeDate('2026-09-28'), true);
          assert.equal(validTradeDate(''), false);
          assert.equal(validTradeDate('2026-02-30'), false);
          assert.equal(isCurrentRefresh(4, 4), true);
          assert.equal(isCurrentRefresh(4, 5), false);
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_prediction_slot_filters_combine_fields_and_keep_supported_statuses(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "api.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ filterPredictionSlots }} from {module!r};
          const slots = [
            {{symbol: 'ADVANC', task: 'task1', horizon: 'intraday', states: ['READY', 'PRESENT'], sources: ['oanor_set']}},
            {{symbol: 'KBANK', task: 'task3', horizon: 'next_day', states: ['MISSED', 'NO_RECORD'], sources: ['mt5_manual']}},
          ];
          assert.deepEqual(filterPredictionSlots(slots, {{symbol: 'ADVANC'}}), [slots[0]]);
          assert.deepEqual(filterPredictionSlots(slots, {{task: 'task3', horizon: 'next_day'}}), [slots[1]]);
          assert.deepEqual(filterPredictionSlots(slots, {{state: 'MISSED', source: 'mt5_manual'}}), [slots[1]]);
          assert.deepEqual(filterPredictionSlots(slots, {{symbol: 'ADVANC', state: 'MISSED'}}), []);
          assert.deepEqual(filterPredictionSlots(slots, {{}}), slots);
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_prediction_status_filter_survives_option_rebuild_when_status_disappears(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "api.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ filterPredictionSlots, predictionStateOptions }} from {module!r};
          const refreshOne = [{{symbol: 'ADVANC', task: 'task1', horizon: 'intraday', states: ['MISSED', 'NO_RECORD'], sources: []}}];
          const selected = 'MISSED';
          const firstOptions = predictionStateOptions(refreshOne.flatMap(slot => slot.states), selected);
          assert.ok(firstOptions.includes(selected));
          assert.deepEqual(filterPredictionSlots(refreshOne, {{state: selected}}), refreshOne);
          const refreshTwo = [{{symbol: 'ADVANC', task: 'task1', horizon: 'intraday', states: ['READY', 'PRESENT'], sources: []}}];
          const rebuiltOptions = predictionStateOptions(refreshTwo.flatMap(slot => slot.states), selected);
          assert.ok(rebuiltOptions.includes(selected), 'selected status remains a valid option after options rebuild');
          assert.equal(selected, 'MISSED');
          assert.deepEqual(filterPredictionSlots(refreshTwo, {{state: selected}}), [], 'disappeared status shows zero matching slots');
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_health_status_rows_preserve_existing_fields_and_unknown_vs_zero(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "api.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ healthStatusRows }} from {module!r};
          const payload = {{source: 'oanor_set', checked_at: '2026-10-15T02:00:00Z', database: 'connected', status: 'healthy', symbols: {{
            ADVANC: {{status: 'HEALTHY', last_source_data_time: 'source-time', last_observation_time: 'observation-time', last_successful_received_time: 'received-time', last_complete_bar_end: 'complete-end', latency_ms: 0, data_delay_seconds: 0, candle_ready: false, error: 'older timeout', candles: {{
              '5m': {{available: true, health: 'healthy', expected_observations: 5, actual_observations: 5, missing_observations: 0, coverage_ratio: 1, quality_flags: [], last_candle_bar_end: 'latest-end', last_complete_bar_end: 'complete-end'}},
              '10m': {{available: false, health: 'invalid', expected_observations: null, actual_observations: null, missing_observations: null, coverage_ratio: null, quality_flags: []}}
            }}}}
          }}}};
          const [row, absent] = healthStatusRows(payload, ['ADVANC', 'KBANK']);
          assert.equal(row.source, 'oanor_set');
          assert.deepEqual([row.last_source_data_time, row.last_observation_time, row.last_successful_received_time, row.last_complete_bar_end], ['source-time', 'observation-time', 'received-time', 'complete-end']);
          assert.equal(row.latency_ms, 0);
          assert.equal(row.data_delay_seconds, 0);
          assert.equal(row.candle_ready, false);
          assert.equal(row.latestRecordedError, 'older timeout');
          assert.equal(row.candles['5m'].coverage_ratio, 1);
          assert.equal(row.candles['5m'].missing_observations, 0);
          assert.equal(row.candles['5m'].last_complete_bar_end, 'complete-end');
          assert.equal(row.candles['10m'].known, true);
          assert.equal(row.candles['10m'].expected_observations, null);
          assert.equal(row.candles['30m'].known, false);
          assert.equal(absent.status, null);
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_local_root_serves_the_vercel_dashboard_file(self) -> None:
        app = Application(object(), lambda: {}, "secret")
        status, content_type, body = app.handle("GET", "/", {})

        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/html; charset=utf-8")
        self.assertEqual(body, (ROOT / "public" / "index.html").read_bytes())

    def test_local_server_serves_dashboard_assets_and_rejects_paths_outside_asset_root(self) -> None:
        app = Application(object(), lambda: {}, "secret")

        for name, content_type in (
            ("styles.css", "text/css; charset=utf-8"),
            ("app.js", "text/javascript; charset=utf-8"),
        ):
            status, actual_type, body = app.handle("GET", f"/dashboard/{name}", {})
            self.assertEqual(status, 200)
            self.assertEqual(actual_type, content_type)
            self.assertEqual(body, (ROOT / "public" / "dashboard" / name).read_bytes())

        status, _, _ = app.handle("GET", "/dashboard/%2e%2e/index.html", {})
        self.assertEqual(status, 404)

    def test_local_server_exposes_dashboard_api_aliases(self) -> None:
        class Storage:
            def health_rows(self, **_kwargs):
                return [], {"5m": [], "10m": [], "30m": []}

            def prediction_rows(self, **_kwargs):
                return []

        app = Application(Storage(), lambda: {}, "secret")
        health_status, _, _ = app.handle("GET", "/api/health", {})
        with patch("api.predictions.observe_prediction_slots", return_value={"slot_manifest": []}):
            prediction_status, content_type, body = app.handle(
                "GET", "/api/predictions?origin_date=2026-09-28&source=mt5_manual", {},
            )

        self.assertEqual(health_status, 200)
        self.assertEqual(prediction_status, 200)
        self.assertEqual(content_type, "application/json; charset=utf-8")
        self.assertIn(b'"predictions":[]', body)

    def test_dashboard_renders_state_provenance_and_quality_without_verification_claim(self) -> None:
        page = dashboard_source()

        self.assertIn("row.display_kind||'UNKNOWN'", page)
        self.assertIn("if(!slots.length)slotNode.textContent=`สถานะช่องผลลัพธ์: UNKNOWN", page)
        self.assertIn("สถานะช่องผลลัพธ์: STALE", page)
        for field in ("execution_mode", "run_id", "input_quality", "origin_trade_date", "target_trade_date",
                      "real_model_accuracy_eligible", "quality_flags", "expected_observations", "Replay dry-run"):
            self.assertIn(field, page)
        self.assertIn("ไม่ใช่การยืนยัน production", page)
        self.assertIn("quality flags unavailable", page)
        self.assertIn("quality.textContent=info.available?", page)
        self.assertNotIn("row.innerHTML=`<span>${item}</span>", page)
        self.assertIn("scheduled slots", page)
        self.assertIn("observation only · no scheduled obligation", page)
        self.assertIn("manifest.schedule_applicable", page)

    def test_dashboard_renders_two_market_symbols_twelve_slots_and_unknown_outcomes(self) -> None:
        page = dashboard_source()

        self.assertIn("const symbols=['ADVANC','KBANK']", page)
        self.assertIn("predictionSymbols=['ADVANC','KBANK'],tasks=['task1','task2','task3'],horizons=['intraday','next_day']", page)
        self.assertIn("for(const symbol of predictionSymbols)for(const task of tasks)for(const horizon of horizons)", page)
        self.assertIn("slots.find(item=>matches(item)&&item.schedule_applicable)||slots.find(matches)", page)
        self.assertIn("saved.length?'PRESENT':'NO_RECORD'", page)
        self.assertIn("12 logical slots", page)
        self.assertIn("database created ${text(row.created_at,true)}", page)
        self.assertIn("Outcome / accuracy: UNKNOWN", page)
        self.assertIn("no verified daily close source", page)
        self.assertIn("input gate eligible", page)
        self.assertIn("deadline ${text(row.deadline_at,true)}", page)

    def test_failed_refreshes_clear_old_prediction_and_slot_states(self) -> None:
        page = dashboard_source()
        self.assertIn("if(pageResult.status==='rejected')clearPredictionView('prediction API unavailable');", page)
        self.assertIn("document.querySelector('#predictions').replaceChildren()", page)
        self.assertIn("document.querySelector('#slot-state').textContent=`Slot status: UNKNOWN", page)
        self.assertIn("document.querySelector('#cards').replaceChildren()", page)
        self.assertIn("clearHealthStatus()", page)
        self.assertIn("const healthStatus=healthResult.status==='fulfilled'?'Health API: OK':'Health API: unavailable';", page)
        self.assertIn("document.querySelector('#health-rows').replaceChildren()", page)
        self.assertIn("document.querySelector('#data-rows').replaceChildren()", page)

    def test_health_and_data_views_label_status_provenance_and_recorded_errors(self) -> None:
        page = dashboard_source()
        for label in ("Health payload source", "Latest recorded error", "อาจเกิดก่อนการกู้คืนล่าสุด", "5m quality", "10m quality", "30m quality", "coverage ${coverage}", "latest ${text(candle.last_candle_bar_end,true)}", "complete ${text(candle.last_complete_bar_end,true)}"):
            self.assertIn(label, page)
        self.assertIn("info.latestRecordedError||'none recorded'", page)
        self.assertIn("const count=(value)=>value==null?'unknown':String(value)", page)
        self.assertIn("candle.coverage_ratio==null?'unknown'", page)

    def test_dashboard_shell_references_external_assets(self) -> None:
        page = (ROOT / "public" / "index.html").read_text()

        self.assertIn('href="/dashboard/styles.css"', page)
        self.assertIn('src="/dashboard/app.js"', page)
        self.assertNotIn("<style>", page)
        self.assertNotIn("<script>", page)

    def test_daily_history_range_controls_keep_snapshot_date_separate(self) -> None:
        page = (ROOT / "public" / "index.html").read_text()
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()
        api = (ROOT / "public" / "dashboard" / "api.js").read_text()
        self.assertIn('id="history-from"', page)
        self.assertIn('id="history-to"', page)
        self.assertIn("validHistoryRange(historyStart,historyEnd)", app)
        self.assertIn("history-range-control", app)
        self.assertIn("source:'set_web_daily'", api)
        self.assertIn("daily?'ประวัติรายวัน':statusThai(health.status)", app)
        self.assertIn("สถานะ snapshot สดดูที่หน้า Health", app)
        self.assertNotIn("POLLING_SNAPSHOT_DAILY_SUMMARY", api)

    def test_dashboard_navigation_and_views_cover_operational_sections(self) -> None:
        page = (ROOT / "public" / "index.html").read_text()
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()

        for view in ("overview", "stock", "predictions", "analysis", "health", "data"):
            self.assertIn(f'data-nav="{view}"', page)
            self.assertIn(f'data-view="{view}"', page)
        self.assertIn('href="#/stock/${symbol}"', app)
        self.assertIn("window.addEventListener('hashchange'", app)
        self.assertIn("history.replaceState(null,'','#/overview')", app)
        self.assertIn("60000-Date.now()%60000+1500", app)
        self.assertIn("if(!document.hidden)refresh()", app)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_demo_feed_validates_candles_and_reuses_one_request_per_minute(self):
        import base64

        source = (ROOT / "public/dashboard/demo.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ demoBars, createDemoFeed }} from {module!r};
          let now=Date.parse('2026-10-16T14:05:30Z'),calls=0;
          const payload={{status:'ok',meta:{{symbol:'AAPL',interval:'1min'}},values:[
            {{datetime:'2026-10-16 14:05:00',open:'100',high:'103',low:'99',close:'102',volume:'10'}},
            {{datetime:'2026-10-16 14:04:00',open:'100',high:'103',low:'99',close:'102',volume:'10'}}
          ]}};
          const data=demoBars(payload,now);
          assert.equal(data.rows.length,1,'forming bar excluded');
          assert.equal(data.rows[0].timestamp,'2026-10-16T14:04:00Z');
          assert.equal(data.rows[0].source,'twelvedata_demo');
          assert.equal(data.state,'recent');
          assert.equal(demoBars(payload,now+600000).state,'stale');
          assert.throws(()=>demoBars({{...payload,meta:{{symbol:'KBANK',interval:'1min'}}}},now));
          assert.throws(()=>demoBars({{...payload,values:[{{...payload.values[1],high:'90'}}]}},now));
          assert.throws(()=>demoBars({{...payload,values:[payload.values[1],payload.values[1]]}},now));
          for(const invalid of [true,null,'',Infinity])assert.throws(()=>demoBars({{...payload,values:[{{...payload.values[1],volume:invalid}}]}},now));
          assert.throws(()=>demoBars({{...payload,values:[{{...payload.values[1],datetime:'2026-02-30 14:04:00'}}]}},now));
          const load=createDemoFeed(async url=>{{calls++;assert.ok(url.includes('apikey=demo'));assert.ok(url.includes('timezone=UTC'));return {{ok:true,json:async()=>payload}}}},()=>now);
          await Promise.all([load(),load()]);assert.equal(calls,1);
          now+=60000;await load();assert.equal(calls,2);
          let errors=0;const failed=createDemoFeed(async()=>{{errors++;throw Error('fixture')}},()=>now);
          await assert.rejects(failed());await assert.rejects(failed());assert.equal(errors,1);
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_demo_route_remains_separate_from_set_data_and_predictions(self):
        page = (ROOT / "public/index.html").read_text()
        demo = (ROOT / "public/dashboard/demo.js").read_text()
        self.assertIn('data-nav="demo"', page)
        self.assertIn('data-view="demo"', page)
        self.assertIn("ไม่บันทึกฐานข้อมูล", page)
        self.assertNotIn("supabase", demo.lower())
        self.assertNotIn("/api/predictions", demo)

    def test_dashboard_theme_is_accessible_and_remembered(self) -> None:
        page = (ROOT / "public" / "index.html").read_text()
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()
        styles = (ROOT / "public" / "dashboard" / "styles.css").read_text()

        self.assertIn('id="theme-toggle"', page)
        self.assertIn("localStorage.setItem('dashboard-theme',selected)", app)
        self.assertIn("localStorage.getItem('dashboard-theme')", app)
        self.assertIn(':root[data-theme="light"]', styles)
        self.assertIn("@media (max-width: 900px)", styles)

    def test_overview_uses_compact_stock_cards_and_detail_has_ohlc_hover(self) -> None:
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()
        styles = (ROOT / "public" / "dashboard" / "styles.css").read_text()

        self.assertIn("buildOverviewCard(symbol", app)
        self.assertIn("buildSparkline(rows)", app)
        self.assertIn("เปิดกราฟรายตัว", app)
        self.assertIn("hover.textContent=", app)
        for value in ("O ${num(candle.open)}", "H ${num(candle.high)}", "L ${num(candle.low)}", "C ${num(candle.close)}"):
            self.assertIn(value, app)
        self.assertIn(".summary-card", styles)
        self.assertIn(".chart-hover", styles)


if __name__ == "__main__":
    unittest.main()
