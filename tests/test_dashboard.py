from __future__ import annotations

from pathlib import Path
import json
import re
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
    "dashboard/router.js",
    "dashboard/stock.js",
    "dashboard/chart_interactions.js",
    "dashboard/predictions_view.js",
    "dashboard/metrics_view.js",
    "dashboard/system_view.js",
)


def dashboard_source() -> str:
    return "\n".join((ROOT / "public" / name).read_text() for name in ASSET_FILES)


class DashboardTests(unittest.TestCase):
    def test_dashboard_shell_uses_responsive_english_top_navigation(self) -> None:
        page = (ROOT / "public" / "index.html").read_text()
        styles = (ROOT / "public" / "dashboard" / "styles.css").read_text()
        frontend = "\n".join((ROOT / "public" / name).read_text() for name in ASSET_FILES)

        self.assertIn('<html lang="en">', page)
        self.assertIn('<nav class="primary-nav" aria-label="Primary navigation">', page)
        self.assertNotIn("class=\"sidebar\"", page)
        for section in ("Overview", "Stocks", "Predictions", "Metrics", "System", "Data", "US Market"):
            self.assertIn(section, page)
        self.assertIn("@media (max-width: 1120px)", styles)
        self.assertIn("overflow-x: auto", styles)
        self.assertIsNone(re.search(r"[\u0E00-\u0E7F]", frontend))

    def test_metrics_show_f1_support_and_confusion_matrix_disclosure(self) -> None:
        frontend = dashboard_source()
        self.assertIn("Macro F1", frontend)
        self.assertIn("Class scores and confusion matrix", frontend)
        self.assertIn("Rows: actual class; columns: predicted class", frontend)
        self.assertIn("support ${row.support_by_class", frontend)

    def test_mobile_prediction_history_uses_compact_labeled_records(self) -> None:
        frontend = dashboard_source()
        styles = (ROOT / "public/dashboard/styles.css").read_text()
        self.assertIn("prediction-ledger", frontend)
        self.assertIn("for(const [label,value] of [['Symbol',row.symbol],['Task',taskThai(row.task)]", frontend)
        self.assertIn("dataset.label='Issued at'", frontend)
        self.assertIn("dataset.label='Result'", frontend)
        self.assertIn("dataset.label='Status'", frontend)
        self.assertIn(".prediction-history-table table.prediction-ledger tr:not(.history-group-row) td::before", styles)
        self.assertIn("grid-template-columns: repeat(2, minmax(0, 1fr))", styles)

    def test_us_chart_has_same_pan_zoom_and_reset_interaction_module(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        app = (ROOT / "public/dashboard/app.js").read_text()
        interactions = (ROOT / "public/dashboard/chart_interactions.js").read_text()
        self.assertIn('id="us-chart-tools"', page)
        self.assertIn("attachChartInteractions", app)
        for behavior in ("Zoom in", "Zoom out", "Drag to pan", "wheel", "pointerdown", "resetLatest"):
            self.assertIn(behavior, interactions)

    def test_set_and_us_charts_share_interactions_and_disconnect_replaced_observers(self) -> None:
        app = (ROOT / "public/dashboard/app.js").read_text()
        interactions = (ROOT / "public/dashboard/chart_interactions.js").read_text()
        self.assertIn("const chartController=attachChartInteractions", app)
        self.assertIn("disposeChartInteractions(mount)", app)
        self.assertIn("observer?.disconnect()", interactions)
        self.assertIn("chart.dashboardDestroy=", interactions)

    def test_mobile_history_rules_follow_desktop_table_minimum_width(self) -> None:
        styles = (ROOT / "public/dashboard/styles.css").read_text()
        self.assertLess(styles.index("min-width: 930px"), styles.rindex(".prediction-history-table table.prediction-ledger { display: block; min-width: 0; }"))
        self.assertIn("--chart-axis:", styles)
        self.assertIn(".metrics-table { min-width: 920px; }", styles)
        page=(ROOT / "public/index.html").read_text()
        self.assertIn('class="card metrics-results" id="metrics-results"', page)
        self.assertNotIn('class="card prediction-history-table" id="metrics-results"', page)
        self.assertNotIn(".prediction-history-table tr:not(.history-group-row)", styles)
        self.assertIn(":root[data-theme=\"light\"]", styles)

    def test_us_market_updates_semantic_status_color_for_each_result(self) -> None:
        app = (ROOT / "public/dashboard/app.js").read_text()
        self.assertIn("#overall').dataset.status=latest?(fresh?'good':'warning'):'error'", app)
        self.assertIn("#overall').dataset.status='error'", app)
        self.assertIn("data.status==='no_data'?'empty':'unavailable'", app)

    def test_readiness_view_explains_unknown_execution_and_release_metadata(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        frontend = dashboard_source()
        self.assertIn('data-system-nav="readiness"', page)
        self.assertIn('id="readiness-cards"', page)
        self.assertIn("Unknown until observed", frontend)
        self.assertIn("Collector and scheduler process status are not observable", page)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_dashboard_router_resolves_public_routes_and_valid_symbols(self) -> None:
        import base64

        source = (ROOT / "public/dashboard/router.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ pageInfo, readRoute }} from {module!r};
          const symbols=['ADVANC','KBANK','BBL'];
          assert.equal(readRoute('#/overview',symbols).name,'overview');
          assert.deepEqual(readRoute('#/stock/BBL',symbols),{{name:'stock',symbol:'BBL'}});
          assert.deepEqual(readRoute('#/stock/FAKE',symbols),{{name:'stock',symbol:'ADVANC'}});
          assert.equal(readRoute('#/not-a-page',symbols).name,'overview');
          assert.equal(readRoute('#/demo',symbols).name,'us-market');
          assert.deepEqual(Object.keys(pageInfo),['overview','stock','predictions','analysis','health','data','readiness','us-market']);
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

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
    def test_minute_snapshots_remain_sampled_prices_not_synthetic_ohlc(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "api.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ getCandles }} from {module!r};
          const rows=await getCandles('BBL','1m','2026-10-16',undefined,undefined,async()=>({{
            ok:true,json:async()=>({{candles:[{{price:121.5,observation_time:'2026-10-16T04:00:00Z',source:'settrade_web'}}]}})
          }}));
          assert.equal(rows[0].price,121.5);
          assert.equal(rows[0].timestamp,'2026-10-16T04:00:00Z');
          for(const field of ['open','high','low','close'])assert.equal(Object.hasOwn(rows[0],field),false);
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_fetch_timeout_aborts_the_underlying_request(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "api.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ fetchJson }} from {module!r};
          let aborted=false;
          await assert.rejects(fetchJson('/slow',(_url,options)=>new Promise((resolve,reject)=>{{
            options.signal.addEventListener('abort',()=>{{aborted=true;reject(Object.assign(new Error('aborted'),{{name:'AbortError'}}));}});
          }}),1),/Request timed out/);
          assert.equal(aborted,true);
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_prediction_history_query_is_opt_in_and_server_filtered(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "api.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ loadPredictionHistory }} from {module!r};
          let requested='';
          const data=await loadPredictionHistory({{page:3,sort:'asc',source:'oanor_set',symbol:'ADVANC',task:'task1',prediction_type:'intraday',model_version:'m1',prediction_source:'baseline',status:'PREDICTED',issued_from:'2026-10-01T00:00:00+07:00'}},async url=>{{requested=url;return {{ok:true,json:async()=>({{history:true}})}};}});
          assert.deepEqual(data,{{history:true}});
          const query=new URL(requested,'https://dashboard.invalid').searchParams;
          assert.equal(query.get('view'),'history');assert.equal(query.get('page'),'3');assert.equal(query.get('sort'),'asc');
          assert.equal(query.get('symbol'),'ADVANC');assert.equal(query.get('task'),'task1');
          assert.equal(query.get('prediction_type'),'intraday');assert.equal(query.get('model_version'),'m1');
          assert.equal(query.get('prediction_source'),'baseline');assert.equal(query.get('status'),'PREDICTED');
          assert.equal(query.get('issued_from'),'2026-10-01T00:00:00+07:00');
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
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
    def test_chart_redraws_are_coalesced_to_one_per_animation_frame(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "charts.js").read_bytes()
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()
        interactions = (ROOT / "public" / "dashboard" / "chart_interactions.js").read_text()
        styles = (ROOT / "public" / "dashboard" / "styles.css").read_text()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        self.assertIn("let redrawPending=false", interactions)
        self.assertIn("redraw(rows)", interactions)
        self.assertNotIn("pointerdown", app.split("async function buildCard", 1)[1].split("function renderStockHealth", 1)[0])
        self.assertIn("touch-action: pan-y", styles)
        script = f"""
          import assert from 'node:assert/strict';
          import {{ createFrameScheduler }} from {module!r};
          const frames=[],draws=[];
          const schedule=createFrameScheduler(()=>draws.push('draw'),callback=>frames.push(callback));
          schedule();schedule();schedule();
          assert.equal(frames.length,1,'many input events request a single frame');
          assert.equal(draws.length,0,'drawing waits until the browser frame');
          frames.shift()();
          assert.deepEqual(draws,['draw']);
          schedule();
          assert.equal(frames.length,1,'the next input burst can schedule the next frame');
          frames.shift()();
          assert.deepEqual(draws,['draw','draw']);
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
            ("router.js", "text/javascript; charset=utf-8"),
            ("chart_interactions.js", "text/javascript; charset=utf-8"),
            ("predictions_view.js", "text/javascript; charset=utf-8"),
            ("metrics_view.js", "text/javascript; charset=utf-8"),
            ("system_view.js", "text/javascript; charset=utf-8"),
        ):
            path = f"/dashboard/{name}" if name.endswith(".css") else f"/dashboard/{name}"
            if name == "router.js":
                path = "/dashboard/router.js"
            status, actual_type, body = app.handle("GET", path, {})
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

    def test_capabilities_separate_live_symbols_prediction_targets_and_research_peers(self) -> None:
        from src.live_fetcher.dashboard.catalog import dashboard_capabilities
        from yaml import safe_load

        app = Application(object(), lambda: {}, "secret")
        status, content_type, body = app.handle("GET", "/api/capabilities", {})
        self.assertEqual((status, content_type), (200, "application/json; charset=utf-8"))
        payload = json.loads(body)
        self.assertEqual(len(payload["symbols"]), 7)
        self.assertEqual(payload["prediction_targets"], ["ADVANC", "KBANK"])
        self.assertTrue(all(item["prediction_target"] for item in payload["symbols"] if item["symbol"] in {"ADVANC", "KBANK"}))
        self.assertFalse(any(item["prediction_target"] for item in payload["symbols"] if item["symbol"] not in {"ADVANC", "KBANK"}))
        self.assertTrue(all(not item["prediction_target"] for item in payload["research_peers"]))
        self.assertEqual({item["symbol"] for item in payload["research_peers"] if item["live_quote_subscription"]}, {"BBL", "KTB"})
        self.assertEqual(len(payload["research_peers"]), 17)
        self.assertEqual({item["symbol"] for item in payload["research_peers"]} & {item["symbol"] for item in payload["symbols"]}, {"BBL", "KTB"})
        self.assertTrue(all(item["research_peer"] for item in payload["symbols"] if item["symbol"] in {"BBL", "KTB"}))
        peer_config = safe_load((ROOT / "configs" / "task3_v5_peer_symbols.yaml").read_text())
        configured_peers = set(peer_config["symbols"])
        self.assertEqual(
            {item["symbol"] for item in payload["research_peers"]},
            configured_peers,
        )
        releases = {(row["task"], row["horizon"]): row for row in payload["prediction_releases"]}
        self.assertFalse(releases[("task1", "next_day")]["release_available"])
        self.assertFalse(releases[("task2", "intraday")]["release_available"])
        self.assertTrue(releases[("task3", "next_day")]["baseline"])
        self.assertEqual(releases[("task3", "next_day")]["execution_status"], "unknown_until_observed")
        self.assertEqual(payload["us_market"]["status"], "credentials_required")
        self.assertEqual(dashboard_capabilities(), payload)

    def test_dashboard_renders_state_provenance_and_quality_without_verification_claim(self) -> None:
        page = dashboard_source()

        self.assertIn("if(!slots.length)slotNode.textContent='No schedule status is available for the selected date.'", page)
        for field in ("run_id", "input_quality", "target_trade_date", "real_model_accuracy_eligible"):
            self.assertIn(field, page)
        self.assertIn("Excluded from real-model metrics", page)
        self.assertIn("Schedule status last updated", page)
        self.assertIn("function intervalCards(info,diagnostic=false)", page)
        self.assertIn("Coverage", page)
        self.assertIn("10-minute bar readiness", page)
        self.assertNotIn("row.innerHTML=`<span>${item}</span>", page)
        self.assertIn("manifest.schedule_applicable", page)
        self.assertIn("prediction-details", page)
        self.assertIn("openDetails.has(recordKey)", page)
        self.assertIn("focusedKey", page)

    def test_dashboard_renders_two_market_symbols_twelve_slots_and_unknown_outcomes(self) -> None:
        page = dashboard_source()

        self.assertIn("symbols=(catalog.symbols||[]).filter(item=>item.quote_configured).map(item=>item.symbol)", page)
        self.assertIn("predictionSymbols=catalog.prediction_targets||[]", page)
        self.assertIn("research universe", page.lower())
        self.assertIn("tasks=catalog.prediction_tasks||[]", page)
        self.assertIn("horizons=catalog.prediction_horizons||[]", page)
        self.assertIn("for(const symbol of predictionSymbols)for(const task of tasks)for(const horizon of horizons)", page)
        self.assertIn("slots.find(item=>matches(item)&&item.schedule_applicable)||slots.find(matches)", page)
        self.assertIn("saved.length?'PRESENT':'NO_RECORD'", page)
        self.assertIn("showing ${visibleSlots.length} of 12 slots", page)
        self.assertIn("['Saved at',text(row.persisted_at||row.created_at,true)]", page)
        self.assertIn("Actual: awaiting a verified closing price", page)
        self.assertIn("predictionSourceThai(row.prediction_source)", page)
        self.assertIn("task==='task1'?'Probability of odd':'Probability of price increase'", page)

    def test_stock_refresh_preserves_same_scope_chart_and_empty_data_state(self) -> None:
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()
        charts = (ROOT / "public" / "dashboard" / "charts.js").read_text()
        self.assertIn("existing?.dataset.chartKey===chartKey&&typeof existing.dashboardUpdate==='function'", app)
        self.assertIn("chart.dashboardUpdate=(rows,nextHealth={})=>", app)
        self.assertIn("existing.dashboardUpdate(pageResult.status==='fulfilled'?pageResult.value:null,healthData.symbols?.[currentPage.symbol]||{})", app)
        self.assertIn("renderStockHealth(healthBox,nextHealth)", app)
        self.assertIn("chartController.setRows(rows||[])", app)
        self.assertIn("function renderStockHealth(healthBox,health={})", app)
        self.assertIn("rows.every(row=>row.price!=null&&row.close==null)", charts)
        self.assertIn("content.dataset.apiStatus=latest?'ok':'empty'", app)
        self.assertIn("'no price data'", app)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_stock_view_updater_preserves_chart_and_keeps_history_badge(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "stock.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ refreshStockView, stockBadge }} from {module!r};
          const chart={{dataset:{{}},textContent:'',classes:new Set(),classList:{{remove(value){{chart.classes.delete(value)}},add(value){{chart.classes.add(value)}}}}}};
          const original=chart;let state='healthy',prices=[];
          const refresh=(rows,health)=>refreshStockView({{chart,rows,health,redraw:()=>{{}},updatePrice:()=>{{}},updateHealth:value=>{{state=value.status||'unknown';}}}});
          refresh([{{close:10}}],{{status:'HEALTHY'}});
          refresh([{{close:11}}],{{status:'ERROR'}});
          assert.equal(state,'ERROR');assert.equal(chart,original);assert.equal(chart.dataset.apiStatus,'ok');
          refresh([{{close:12}}],{{}});
          assert.equal(state,'unknown');assert.equal(chart,original);
          assert.deepEqual(stockBadge('ERROR','Historical data'),{{text:'Historical data',className:'badge HISTORICAL'}});
          assert.deepEqual(stockBadge('ERROR',null),{{text:'ERROR',className:'badge ERROR'}});
          assert.equal(refreshStockView({{chart,rows:[],health:{{}},redraw:()=>{{}},updatePrice:()=>{{}},updateHealth:()=>{{}}}}),'empty');
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_prediction_history_controls_and_record_categories_are_present(self) -> None:
        page = dashboard_source()
        for control in ("history-issued-from", "history-issued-to", "history-model", "history-kind", "history-status", "history-group", "history-sort", "history-previous", "history-next"):
            self.assertIn(f'id="{control}"', page)
        self.assertIn("Saved prediction attempts, including revisions, failures, baselines and blocked outputs.", page)
        self.assertIn("function showPredictionHistory(data,{page=1,onData=()=>{}}={})", page)
        self.assertIn("loadPredictionHistory(historyFiltersFromControls())", page)
        self.assertIn("No saved prediction records match these filters.", page)
        self.assertIn("Promise.allSettled([loadPredictions(tradeDate),loadPredictionHistory(historyFiltersFromControls())])", page)
        self.assertIn("openDetails.has(recordKey)", page)
        self.assertIn("node.querySelector(`[data-focus-key=\"${CSS.escape(focusedKey)}\"]`)?.focus()", page)
        self.assertIn("['Error',row.error_message]", page)
        self.assertIn("Exact model version<input id=\"history-model\"", (ROOT / "public/index.html").read_text())

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_stock_health_payload_transitions_from_healthy_to_unknown(self) -> None:
        import base64

        source = (ROOT / "public" / "dashboard" / "api.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ healthStatusRows }} from {module!r};
          const healthy=healthStatusRows({{symbols:{{ADVANC:{{status:'HEALTHY',latency_ms:10}}}}}},['ADVANC'])[0];
          const unavailable=healthStatusRows({{}},['ADVANC'])[0];
          assert.equal(healthy.status,'HEALTHY');
          assert.equal(unavailable.status,null);
          assert.equal(unavailable.latency_ms,null);
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_failed_refreshes_clear_prediction_and_health_views(self) -> None:
        page = dashboard_source()
        self.assertIn("if(pageResult.status==='rejected'){clearPredictionView('Data connection unavailable');displayedPredictionScope=null;}", page)
        self.assertIn("document.querySelector('#predictions').replaceChildren()", page)
        self.assertIn("document.querySelector('#slot-state').textContent='Schedule status could not be checked.'", page)
        self.assertIn("document.querySelector('#cards').replaceChildren()", page)
        self.assertIn("clearHealthStatus()", page)
        self.assertIn("document.querySelector('#health-cards').replaceChildren()", page)
        self.assertIn("document.querySelector('#data-cards').replaceChildren()", page)
        self.assertIn("if(needsPredictionLoading(displayedPredictionScope,predictionScope,document.querySelector('#predictions').children.length>0))", page)
        self.assertIn("Refreshing · showing latest results", page)
        self.assertIn("function refresh(){return refreshCoordinator.run(performRefresh);}", page)

    def test_health_and_data_views_label_status_provenance_and_recorded_errors(self) -> None:
        page = dashboard_source()
        for label in ("Source:", "Latest error", "interval.slice(0,-1)", "Coverage"):
            self.assertIn(label, page)
        self.assertIn("info.latestRecordedError||'—'", page)
        self.assertIn("Invalid data", page)

    def test_health_data_indicator_uses_health_result_and_source_labels_are_clear(self) -> None:
        app = dashboard_source()
        shell = (ROOT / "public/index.html").read_text()
        self.assertIn("healthResult.status==='fulfilled'?healthResult.value.status:'unavailable'", app)
        self.assertIn("Feed data status: ${healthStatusThai(pageStatus)}", app)
        self.assertIn('id="page-api-status" aria-live="polite">Feed data status: waiting', shell)
        self.assertNotIn("Data status: Available", app)
        self.assertIn("settrade_web:'Settrade snapshot'", dashboard_source())
        self.assertIn("'No bars are available.'", app)
        self.assertIn("PENDING:'Pending'", (ROOT / "public/dashboard/format.js").read_text())

    def test_dashboard_metrics_are_live_and_require_matched_verified_outcomes(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        app = (ROOT / "public/dashboard/app.js").read_text()
        self.assertIn('id="metrics-window"', page)
        self.assertIn('id="metrics-results"', page)
        self.assertIn("loadMetrics(document.querySelector('#metrics-window').value)", app)
        self.assertIn("eligible live predictions matched to verified SET closing prices", page)
        self.assertIn("No evaluated prediction records for the selected period.", (ROOT / "public/dashboard/metrics_view.js").read_text())
        self.assertIn("real_model_accuracy_eligible", (ROOT / "api/metrics.py").read_text())

    def test_health_and_data_use_responsive_per_symbol_status_and_quality_cards(self) -> None:
        app = dashboard_source()
        styles = (ROOT / "public/dashboard/styles.css").read_text()
        self.assertIn("#health-cards", app)
        self.assertIn("#data-cards", app)
        self.assertIn("className='card diagnostic-card'", app)
        self.assertIn("className='diagnostic-details'", app)
        self.assertIn("interval-quality-grid", app)
        self.assertIn(".diagnostic-grid { display: grid", styles)
        self.assertNotIn("min-width: 1180px", styles)
        self.assertIn("snapshot", (ROOT / "public/index.html").read_text())

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard helper checks")
    def test_dashboard_format_helpers_use_clear_english_labels(self) -> None:
        import base64

        source = (ROOT / "public/dashboard/format.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ sourceThai, predictionSourceThai, taskThai, horizonThai, predictionStatusThai, predictionStatusClass, qualityThai }} from {module!r};
          assert.equal(sourceThai('settrade_web'),'Settrade snapshot');
          assert.equal(sourceThai('set_web_daily'),'SET published daily history');
          assert.equal(predictionSourceThai('baseline'),'Baseline');
          assert.equal(predictionSourceThai('legacy_unknown'),'Legacy result · source unknown');
          assert.equal(predictionSourceThai(null),'Unknown result source');
          assert.equal(taskThai('task1'),'Task 1 · Even or odd');
          assert.equal(horizonThai('next_day'),'Next session');
          assert.equal(predictionStatusThai('MISSED'),'No record observed after deadline');
          assert.equal(predictionStatusThai('PREDICTED_DEGRADED'),'Predicted · degraded input');
          assert.equal(predictionStatusClass('FAILED'),'status-error');
          assert.equal(predictionStatusClass('BLOCKED'),'status-warn');
          assert.equal(predictionStatusClass('LATE'),'status-warn');
          assert.equal(qualityThai('invalid'),'Failed quality checks');
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_prediction_refresh_state_preserves_same_scope_and_releases_busy_state(self) -> None:
        import base64

        source = (ROOT / "public/dashboard/format.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ predictionScopeKey, showPredictionLoading, createRefreshCoordinator, candleIntervalLabel, qualityFlagsLabel }} from {module!r};
          const scope=predictionScopeKey('2026-10-16','oanor_set');
          assert.equal(showPredictionLoading(scope,scope,true),false,'same date/source refresh keeps existing results visible');
          assert.equal(showPredictionLoading(scope,predictionScopeKey('2026-10-17','oanor_set'),true),true,'date change shows the new scope loading state');
          assert.equal(showPredictionLoading(scope,predictionScopeKey('2026-10-16','mt5_manual'),true),true,'source change shows the new scope loading state');
          assert.equal(candleIntervalLabel({{known:false,available:false,health:'invalid'}}),'Unknown');
          assert.equal(candleIntervalLabel({{known:true,available:false,health:'invalid'}}),'No bar');
          assert.equal(candleIntervalLabel({{available:true,health:'invalid'}}),'Invalid');
          assert.equal(qualityFlagsLabel(null),'Quality flags unknown');
          assert.equal(qualityFlagsLabel([]),'No quality flags');
          const changes=[],invalidations=[];
          let releaseFirst,resolveLatest,active=0,maxActive=0,generation=0,route='predictions';const coordinator=createRefreshCoordinator(value=>changes.push(value),()=>{{invalidations.push('stale');generation++;}}),rendered=[],latestDone=new Promise(resolve=>resolveLatest=resolve);
          const first=coordinator.run(async()=>{{const request=++generation;active++;maxActive=Math.max(maxActive,active);await new Promise(resolve=>releaseFirst=resolve);if(request===generation)rendered.push(route);active--;}});
          assert.equal(coordinator.isBusy(),true);
          route='overview';await coordinator.run(async()=>{{throw Error('superseded action must not run');}});
          route='predictions';await coordinator.run(async()=>{{const request=++generation;active++;maxActive=Math.max(maxActive,active);rendered.push(request===generation?route:'stale');active--;resolveLatest();}});
          assert.equal(invalidations.length,2,'navigation while busy invalidates the old route result');
          releaseFirst();await first;await latestDone;
          await new Promise(resolve=>setTimeout(resolve,0));
          assert.deepEqual(rendered,['predictions'],'latest route is refreshed after the old request settles');
          assert.equal(maxActive,1,'manual, timer, and route refresh requests never overlap');
          assert.equal(coordinator.isBusy(),false,'busy state clears after the queued refresh settles');
          assert.deepEqual(changes,[true,false],'pending indicator stays active across the queued refresh');
          const failureStates=[],failing=createRefreshCoordinator(value=>failureStates.push(value));
          await assert.rejects(failing.run(async()=>{{throw Error('refresh failure');}}));
          assert.equal(failing.isBusy(),false,'pending state clears after a failed refresh');
          assert.deepEqual(failureStates,[true,false]);
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_health_and_data_disclosures_keep_open_state_and_focus_on_refresh(self) -> None:
        import base64

        source = (ROOT / "public/dashboard/format.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ captureDisclosureState, restoreDisclosureState }} from {module!r};
          const makeNode=(key,open=false,focusable=false)=>({{dataset:{{disclosureKey:key,focusKey:focusable?key:undefined}},open,focus(){{document.activeElement=this;}}}});
          const makeRoot=items=>({{items,querySelectorAll(selector){{return this.items.filter(item=>selector==='details[data-disclosure-key]'?item.dataset.disclosureKey:selector==='[data-focus-key]'?item.dataset.focusKey:null);}}}});
          globalThis.document={{activeElement:null}};
          for(const kind of ['health','data']){{
            const key=`${{kind}}:ADVANC`,oldSummary=makeNode(key,false,true),oldDetails=makeNode(key,true);oldDetails.summary=oldSummary;
            const oldRoot=makeRoot([oldDetails,oldSummary]);document.activeElement=oldSummary;
            const state=captureDisclosureState(oldRoot),nextSummary=makeNode(key,false,true),nextDetails=makeNode(key,false);nextDetails.summary=nextSummary;
            const nextRoot=makeRoot([nextDetails,nextSummary]);restoreDisclosureState(nextRoot,state);
            assert.equal(nextDetails.open,true,`${{kind}} disclosure remains expanded after rerender`);
            assert.equal(document.activeElement,nextSummary,`${{kind}} keyboard focus returns after rerender`);
          }}
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_prediction_render_keeps_details_and_focus_and_separates_sources(self) -> None:
        import base64

        app = (ROOT / "public/dashboard/app.js").read_text()
        render = app[app.index("function showPredictions(data,tradeDate){"):app.index("\nfunction showPredictionLoading", app.index("function showPredictions(data,tradeDate){"))]
        format_source = (ROOT / "public/dashboard/format.js").read_bytes()
        api_source = (ROOT / "public/dashboard/api.js").read_bytes()
        format_module = "data:text/javascript;base64," + base64.b64encode(format_source).decode()
        api_module = "data:text/javascript;base64," + base64.b64encode(api_source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ text, num, sourceThai, predictionSourceThai, taskThai, horizonThai, predictionStatusThai, predictionStatusClass, qualityThai, predictionDetailKey, showPredictionLoading }} from {format_module!r};
          import {{ filterPredictionSlots, predictionStateOptions }} from {api_module!r};
          const predictionSymbols=['ADVANC','KBANK'],tasks=['task1','task2','task3'],horizons=['intraday','next_day'];
          class FakeNode{{constructor(tag='div'){{this.tagName=tag;this.children=[];this.dataset={{}};this.value='';this.open=false;this._text='';this.className='';}}append(...nodes){{for(const node of nodes)if(node)this.children.push(node);}}appendChild(node){{this.children.push(node);return node;}}replaceChildren(...nodes){{this.children=[...nodes];}}set textContent(value){{this._text=String(value);this.children=[];}}get textContent(){{return this._text;}}querySelectorAll(selector){{const nodes=[];const visit=node=>{{for(const child of node.children){{if(selector==='details[open]'&&child.tagName==='details'&&child.open)nodes.push(child);if(selector==='[data-focus-key]'&&child.dataset.focusKey)nodes.push(child);visit(child);}}}};visit(this);return nodes;}}focus(){{document.activeElement=this;}}}}
          const ids=['#prediction-source','#predictions','#prediction-state','#slot-state','#prediction-state-filter','#prediction-symbol-filter','#prediction-task-filter','#prediction-horizon-filter','#outcome-state'];
          const nodes=new Map(ids.map(id=>[id,new FakeNode(id==='#predictions'?'section':'div')]));
          nodes.get('#prediction-source').value='';nodes.get('#prediction-symbol-filter').value='';nodes.get('#prediction-task-filter').value='';nodes.get('#prediction-horizon-filter').value='';nodes.get('#prediction-state-filter').value='';
          globalThis.document={{activeElement:null,querySelector:id=>nodes.get(id),createElement:tag=>new FakeNode(tag)}};
          let predictionData=null,predictionDate=null;
          globalThis.Option=class FakeOption extends FakeNode{{constructor(label,value){{super('option');this.textContent=label;this.value=value;}}}};
          globalThis.text=text;globalThis.num=num;globalThis.sourceThai=sourceThai;globalThis.predictionSourceThai=predictionSourceThai;globalThis.taskThai=taskThai;globalThis.horizonThai=horizonThai;globalThis.predictionStatusThai=predictionStatusThai;globalThis.predictionStatusClass=predictionStatusClass;globalThis.predictionStateThai=predictionStatusThai;globalThis.qualityThai=qualityThai;globalThis.predictionDetailKey=predictionDetailKey;globalThis.showPredictionLoading=showPredictionLoading;globalThis.filterPredictionSlots=filterPredictionSlots;globalThis.predictionStateOptions=predictionStateOptions;
          {render}
          const row=(source,id)=>({{source,symbol:'ADVANC',task:'task1',prediction_horizon:'intraday',origin_trade_date:'2026-10-16',target_trade_date:'2026-10-16',prediction_id:id,revision_no:0,prediction_label:'Odd',prediction_source:source==='oanor_set'?'peer_model':'fallback',input_quality:'healthy',status:'PREDICTED',issued_at:'2026-10-16T08:00:00Z',generated_at:'2026-10-16T08:00:01Z',deadline_at:'2026-10-16T09:00:00Z',created_at:'2026-10-16T08:00:02Z',persisted_before_deadline:true,real_model_accuracy_eligible:source==='oanor_set',input_quality_details:{{run_id:'run-1'}},prediction_audit:{{quality_status:'PASS',fallback_used:source!=='oanor_set',fallback_reason:source==='mt5_manual'?'manual replay':'',}}}});
          const data={{predictions:[row('oanor_set','prediction-a'),row('mt5_manual','prediction-b')],slot_manifest:[],slot_manifest_observed_at:new Date().toISOString()}};
          showPredictions(data,'2026-10-16');
          const root=nodes.get('#predictions'),sameScopeChildren=root.children;
          assert.equal(showPredictionLoading('2026-10-16:oanor_set','2026-10-16:oanor_set',root.children.length>0),false);
          assert.equal(root.children,sameScopeChildren,'same-scope refresh leaves prior prediction cards mounted while request is pending');
          const allDetails=[];const walk=node=>{{for(const child of node.children){{if(child.tagName==='details')allDetails.push(child);walk(child);}}}};walk(root);
          assert.equal(allDetails.length,2);
          assert.notEqual(allDetails[0].dataset.detailKey,allDetails[1].dataset.detailKey,'same slot from separate sources has distinct disclosures');
          assert.equal(new Set(data.predictions.map(predictionDetailKey)).size,2);
          assert.ok(allDetails[0].children.some(child=>child.tagName==='dl'&&child.children.some(item=>item.textContent==='Issued at')));
          allDetails[0].open=true;const summary=allDetails[0].children[0];summary.dataset.focusKey=allDetails[0].dataset.detailKey;summary.focus();
          showPredictions(data,'2026-10-16');
          const refreshed=[];
          const visit=node=>{{for(const child of node.children){{if(child.tagName==='details')refreshed.push(child);visit(child);}}}};visit(root);
          assert.equal(refreshed[0].open,true,'open diagnostic remains open after same-scope refresh');
          assert.equal(document.activeElement.dataset.focusKey,refreshed[0].dataset.detailKey,'keyboard focus returns to the same result disclosure');
          assert.ok(refreshed[1].children.some(child=>child.tagName==='dl'&&child.children.some(item=>item.textContent==='Deadline')));
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_history_label_separates_old_prices_from_live_feed_status(self) -> None:
        import base64

        source = (ROOT / "public/dashboard/format.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ priceHistoryLabel }} from {module!r};
          assert.equal(priceHistoryLabel('1m','2026-10-16','2026-10-17'),'Historical data');
          assert.equal(priceHistoryLabel('1m','2026-10-17','2026-10-17'),null);
          assert.equal(priceHistoryLabel('1d','2026-10-17','2026-10-17'),'Daily history');
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_chart_accessible_quality_labels_are_english(self) -> None:
        import base64

        source = (ROOT / "public/dashboard/charts.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ candleSource, candleHealth, dailyBasis }} from {module!r};
          assert.equal(candleSource('settrade_web'),'Settrade snapshot');
          assert.equal(candleSource('set_web_daily'),'SET published daily close');
          assert.equal(candleHealth('degraded'),'Partial');
          assert.equal(dailyBasis('as_published'),'As published');
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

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
        self.assertIn("priceHistoryLabel(interval,tradeDate,todayThai())", app)
        self.assertIn("SET daily history", app)
        self.assertNotIn("POLLING_SNAPSHOT_DAILY_SUMMARY", api)

    def test_dashboard_navigation_and_views_cover_operational_sections(self) -> None:
        page = (ROOT / "public" / "index.html").read_text()
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()

        for view in ("overview", "stock", "predictions", "analysis", "health"):
            self.assertIn(f'data-nav="{view}"', page)
            self.assertIn(f'data-view="{view}"', page)
        self.assertIn('data-system-nav="data"', page)
        self.assertIn('data-view="data"', page)
        self.assertIn('data-system-nav="readiness"', page)
        self.assertIn('data-view="readiness"', page)
        self.assertIn('href="#/stock/${symbol}"', app)
        self.assertIn("window.addEventListener('hashchange'", app)
        self.assertIn("history.replaceState(null,'','#/overview')", app)
        self.assertIn("60000-Date.now()%60000+1500", app)
        self.assertIn("if(!document.hidden)refresh()", app)
        self.assertIn('id="refresh-button"', page)
        self.assertNotIn('id="prediction-refresh"', page)
        self.assertIn("const refreshCoordinator=createRefreshCoordinator", app)
        self.assertIn("refreshCoordinator.run(performRefresh)", app)

    def test_us_market_route_is_separate_from_set_data_and_predictions(self):
        page = (ROOT / "public/index.html").read_text()
        self.assertIn('data-nav="us-market"', page)
        self.assertIn('data-view="us-market"', page)
        self.assertIn("Alpaca IEX · USD · America/New_York · exchange session status unknown", page)
        self.assertIn('id="us-symbol"', page)
        self.assertNotIn('data-nav="demo"', page)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_us_market_api_coalesces_and_caches_provider_requests_per_symbol(self):
        import base64

        source = (ROOT / "public/dashboard/api.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ loadUSMarket }} from {module!r};
          let now=1000,calls=0;
          const request=async (url)=>{{calls++;assert.equal(url,'/api/us_market?symbol=AAPL');return {{ok:true,json:async()=>({{status:'available'}})}}}};
          const [first,coalesced]=await Promise.all([loadUSMarket('AAPL',request,()=>now),loadUSMarket('AAPL',request,()=>now)]);
          assert.equal(calls,1);assert.equal(first.status,'available');assert.equal(coalesced.status,'available');
          await loadUSMarket('AAPL',request,()=>now+54000);assert.equal(calls,1);
          await loadUSMarket('AAPL',request,()=>now+56000);assert.equal(calls,2);
          let error;
          try{{await loadUSMarket('MSFT',async()=>({{ok:false,status:403,json:async()=>({{reason:'provider_access_denied'}})}}),()=>now)}}catch(value){{error=value}}
          assert.equal(error.payload.reason,'provider_access_denied');
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_us_market_freshness_advances_from_checked_at_when_cached(self):
        import base64

        source = (ROOT / "public/dashboard/format.js").read_bytes()
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ usBarFreshness }} from {module!r};
          const checked=Date.parse('2026-10-16T20:05:30Z'),bar='2026-10-16T20:04:00Z';
          assert.deepEqual(usBarFreshness(bar,new Date(checked).toISOString(),checked),{{known:true,ageSeconds:90,fresh:true}});
          assert.deepEqual(usBarFreshness(bar,new Date(checked).toISOString(),checked+200000),{{known:true,ageSeconds:290,fresh:false}});
          assert.deepEqual(usBarFreshness('bad','bad',checked),{{known:false,ageSeconds:null,fresh:false}});
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_dashboard_theme_is_accessible_and_remembered(self) -> None:
        page = (ROOT / "public" / "index.html").read_text()
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()
        styles = (ROOT / "public" / "dashboard" / "styles.css").read_text()

        self.assertIn('id="theme-toggle"', page)
        self.assertIn("localStorage.setItem('dashboard-theme',selected)", app)
        self.assertIn("localStorage.getItem('dashboard-theme')", app)
        self.assertIn(':root[data-theme="light"]', styles)
        self.assertIn("@media (max-width: 1120px)", styles)

    def test_overview_uses_compact_stock_cards_and_detail_has_ohlc_hover(self) -> None:
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()
        interactions = (ROOT / "public" / "dashboard" / "chart_interactions.js").read_text()
        styles = (ROOT / "public" / "dashboard" / "styles.css").read_text()

        self.assertIn("buildOverviewCard(symbol", app)
        self.assertIn("buildSparkline(rows)", app)
        self.assertIn("Open symbol chart", app)
        self.assertIn("hover.textContent=formatPoint(rows[index])", interactions)
        for value in ("O ${num(candle.open)}", "H ${num(candle.high)}", "L ${num(candle.low)}", "C ${num(candle.close)}"):
            self.assertIn(value, app)
        self.assertIn(".summary-card", styles)
        self.assertIn(".chart-hover", styles)


if __name__ == "__main__":
    unittest.main()
