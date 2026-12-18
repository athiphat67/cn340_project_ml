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
    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_candidate_actual_state_requires_a_value_for_provisional(self) -> None:
        module = (ROOT / "public" / "dashboard" / "review_view.js").as_uri()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ candidateActualState }} from {module!r};
          assert.equal(candidateActualState({{actual:null,actual_finality:'provisional',actual_status:'BLOCKED'}}),'pending');
          assert.equal(candidateActualState({{actual:246,actual_finality:'provisional'}}),'provisional');
          assert.equal(candidateActualState({{actual:246,actual_finality:'final'}}),'final');
          assert.equal(candidateActualState({{selection_state:'superseded',actual:null}}),'not-linked');
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script],
                               capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_provider_only_fifteen_minute_interval_is_exposed_with_health_coverage(self) -> None:
        import base64

        page = (ROOT / "public" / "index.html").read_text()
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()
        charts = (ROOT / "public" / "dashboard" / "charts.js").read_text()
        system = (ROOT / "public" / "dashboard" / "system_view.js").read_text()
        module = (ROOT / "public" / "dashboard" / "api.js").as_uri()
        self.assertIn('<option value="15m">15 minutes · Yahoo bars</option>', page)
        self.assertIn("interval==='15m'?'15 minutes'", app)
        self.assertIn("['5m','10m','15m','30m']", app)
        self.assertIn("['5m','10m','15m','30m']", system)
        self.assertIn("Provider OHLCV · Unverified · ${candleSource(c.source)}", charts)
        self.assertIn("Provider OHLCV · Unverified · ${sourceThai(source)}", app)
        self.assertIn("text(latest?.received_at,true)", app)
        script = f"""
          import assert from 'node:assert/strict';
          import {{ getCandles, healthStatusRows }} from {module!r};
          let requested='';
          const fetcher=async url=>{{requested=String(url);return {{ok:true,json:async()=>({{source:'yahoo_chart_1m',data_kind:'provider_aggregate',candles:[{{timestamp:'2026-10-16T10:00:00+07:00',source:'yahoo_chart_1m',close:101}}]}})}};}};
          const rows=await getCandles('ADVANC','15m','2026-10-16',null,null,fetcher,'auto');
          assert.equal(new URL(requested,'https://local').searchParams.get('interval'),'15m');
          assert.equal(rows[0].data_kind,'provider_aggregate');
          const [health]=healthStatusRows({{symbols:{{ADVANC:{{candles:{{'15m':{{available:true,health:'degraded',actual_observations:15,expected_observations:15}}}}}}}}}},['ADVANC']);
          assert.equal(health.candles['15m'].available,true);
          assert.equal(health.candles['15m'].actual_observations,15);
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script],
                               capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_dashboard_shell_uses_responsive_english_top_navigation(self) -> None:
        page = (ROOT / "public" / "index.html").read_text()
        styles = (ROOT / "public" / "dashboard" / "styles.css").read_text()
        frontend = "\n".join((ROOT / "public" / name).read_text() for name in ASSET_FILES)

        self.assertIn('<html lang="en">', page)
        self.assertIn('<nav class="primary-nav" aria-label="Primary navigation">', page)
        self.assertNotIn("class=\"sidebar\"", page)
        for section in ("Overview", "Stocks", "Candidate history", "Predictions", "Metrics"):
            self.assertIn(section, page)
        for section in ("System</a>", "US Market", "Data quality", "Model readiness"):
            self.assertNotIn(section, page)
        self.assertIn("@media (max-width: 1120px)", styles)
        self.assertIn("overflow-x: auto", styles)
        self.assertIsNone(re.search(r"[\u0E00-\u0E7F]", frontend))

    def test_metrics_show_f1_support_and_confusion_matrix_disclosure(self) -> None:
        frontend = dashboard_source()
        self.assertIn("Macro F1", frontend)
        self.assertIn("Class support, distributions, and confusion counts", frontend)
        self.assertIn("Rows are actual labels; columns are predicted labels", frontend)
        self.assertIn("support_by_class", frontend)

    def test_prediction_history_shared_attempt_renderer_keeps_status_and_audit_details(self) -> None:
        view = (ROOT / "public/dashboard/predictions_view.js").read_text()
        styles = (ROOT / "public/dashboard/styles.css").read_text()
        self.assertIn("attempt.className = 'matrix-attempt'", view)
        self.assertIn("attempt.append(...pieces)", view)
        self.assertIn("item.append(summary, renderMatrixAttempt(row, openDetails))", view)
        self.assertIn("detail.className = 'history-detail matrix-attempt-details'", view)
        self.assertIn("['Deadline', text(row.deadline_at, true)]", view)
        self.assertIn("['Error', row.error_message]", view)
        self.assertIn("text(row.issued_at, true)", view)
        self.assertIn("row.model_version || 'Model version unknown'", view)
        self.assertIn(".matrix-unclassified-list { display: grid; gap: 8px; }", styles)
        self.assertIn("@media (max-width: 650px)", styles)
        self.assertNotIn(".prediction-matrix", styles)

    def test_scheduled_prediction_cards_keep_symbol_names_readable_at_responsive_widths(self) -> None:
        styles = (ROOT / "public/dashboard/styles.css").read_text()

        self.assertIn(".prediction-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));", styles)
        self.assertIn(".prediction-item-head { display: grid; grid-template-columns: minmax(0, 1fr) auto;", styles)
        self.assertIn(".prediction-item-head .symbol-identity-label { flex: 0 0 auto; white-space: nowrap; overflow-wrap: normal; }", styles)
        self.assertIn(".prediction-item-head > h3 { grid-column: 1 / -1; grid-row: 2;", styles)
        self.assertIn(".prediction-item-head > .status-pill { grid-column: 2; grid-row: 1;", styles)
        self.assertIn("@media (max-width: 1250px) { .grid, .prediction-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }", styles)
        self.assertIn(".grid, .prediction-grid, .metric-grid, .health-summary-grid, .readiness-grid { grid-template-columns: 1fr; }", styles)

    def test_set_charts_use_shared_pan_zoom_and_reset_interaction_module(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        app = (ROOT / "public/dashboard/app.js").read_text()
        interactions = (ROOT / "public/dashboard/chart_interactions.js").read_text()
        self.assertIn("attachChartInteractions", app)
        self.assertNotIn('id="us-chart-tools"', page)
        for behavior in ("Zoom in", "Zoom out", "Drag to pan", "wheel", "pointerdown", "resetLatest"):
            self.assertIn(behavior, interactions)

    def test_set_and_us_charts_share_interactions_and_disconnect_replaced_observers(self) -> None:
        app = (ROOT / "public/dashboard/app.js").read_text()
        interactions = (ROOT / "public/dashboard/chart_interactions.js").read_text()
        self.assertIn("const chartController=attachChartInteractions", app)
        self.assertIn("disposeChartInteractions(mount)", app)
        self.assertIn("observer?.disconnect()", interactions)
        self.assertIn("chart.dashboardDestroy=", interactions)

    def test_prediction_history_table_pairs_horizons_and_keeps_details_accessible(self) -> None:
        styles = (ROOT / "public/dashboard/styles.css").read_text()
        view = (ROOT / "public/dashboard/predictions_view.js").read_text()
        self.assertIn("function groupPredictionHistoryBySymbolDate(records, sort='desc')", view)
        self.assertIn("function renderDateSheet(group, openDetails)", view)
        self.assertIn("for (const label of ['Intraday', 'Next session'])", view)
        self.assertIn("['timestamp', 'Timestamp']", view)
        self.assertIn("['result', 'Result']", view)
        self.assertIn(".prediction-sheet-wrap { min-width: 0; overflow-x: auto;", styles)
        self.assertIn("openDetails.has(recordKey)", view)
        self.assertIn("summary.dataset.focusKey = recordKey", view)
        self.assertIn("--chart-axis:", styles)
        self.assertNotIn(".metrics-table { min-width: 920px; }", styles)
        page=(ROOT / "public/index.html").read_text()
        self.assertIn('class="card metrics-results" id="metrics-results"', page)
        self.assertNotIn('class="card prediction-history-table" id="metrics-results"', page)
        self.assertNotIn(".prediction-horizon-cards", styles)
        self.assertIn(":root[data-theme=\"light\"]", styles)

    def test_unused_system_and_us_market_pages_are_absent_from_the_app_shell(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        app = (ROOT / "public/dashboard/app.js").read_text()
        self.assertNotIn('data-nav="health"', page)
        self.assertNotIn('data-nav="us-market"', page)
        self.assertNotIn('data-view="health"', page)
        self.assertNotIn('data-view="data"', page)
        self.assertNotIn('data-view="readiness"', page)
        self.assertNotIn('data-view="us-market"', page)
        self.assertNotIn("refreshUSMarket", app)

    def test_symbol_marks_and_status_severity_are_visible_across_dashboard_views(self) -> None:
        app = (ROOT / "public/dashboard/app.js").read_text()
        predictions = (ROOT / "public/dashboard/predictions_view.js").read_text()
        system = (ROOT / "public/dashboard/system_view.js").read_text()
        metrics = (ROOT / "public/dashboard/metrics_view.js").read_text()
        styles = (ROOT / "public/dashboard/styles.css").read_text()

        helper = (ROOT / "public/dashboard/symbol_identity.js").read_text()
        for source in (app, predictions, system, metrics):
            self.assertIn("import { symbolIdentity } from './symbol_identity.js'", source)
        for symbol in ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB"):
            self.assertIn(f"{symbol}:'./dashboard/logos/{symbol}.svg'", helper)
        self.assertIn("className='symbol-logo'", helper)
        self.assertIn("image.addEventListener('error'", helper)
        self.assertNotIn("SET symbol", app)
        self.assertIn(".symbol-logo", styles)
        self.assertIn("className = 'status-detail'", predictions)
        self.assertIn("row.status === 'PREDICTED_DEGRADED'", predictions)
        self.assertIn("!complete ? 'status-warn' : status === 'available'", metrics)
        self.assertIn(".status-pill::before", styles)
        self.assertIn(".status-error { border-color:", styles)
        self.assertIn(".status-warn { border-color:", styles)
        self.assertIn(".status-good { border-color:", styles)

    def test_local_workbench_keeps_its_own_readiness_action(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        self.assertIn('id="wb-readiness-results"', page)
        self.assertIn('id="wb-check-inputs"', page)  # kept under developer options; readiness runs on open
        self.assertNotIn('data-system-nav="readiness"', page)
        self.assertNotIn('data-view="readiness"', page)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for readiness rendering")
    def test_round_readiness_shows_session_states_and_handles_missing_data(self) -> None:
        module = (ROOT / "public/dashboard/system_view.js").as_uri()
        script = f"""
          import assert from 'node:assert/strict';
          import {{renderRoundReadiness}} from {module!r};
          class Element {{constructor(){{this.children=[];this.textContent='';}} append(...items){{this.children.push(...items);}} replaceChildren(){{this.children=[];this.textContent='';}}}}
          const root=new Element();globalThis.document={{querySelector:()=>root,createElement:()=>new Element()}};
          const entries=[{{symbol:'ADVANC',task:'task2',round:'morning',release_state:'PENDING_HANDOFF',release_reason:'model_handoff_missing'}},{{symbol:'KBANK',task:'task3',round:'afternoon',release_state:'BLOCKED',release_reason:'input review'}}];
          renderRoundReadiness({{status:'ok',contract_version:'cn340-two-round-v1',readiness:entries}},'2026-11-09');
          assert.equal(root.children.length,2);assert.match(root.children[0].children[0].textContent,/ADVANC.*Morning/);
          assert.equal(root.children[1].children[1].children[3].textContent,'BLOCKED');
          renderRoundReadiness({{status:'ok',contract_version:'cn340-two-round-v1',readiness:[]}},'2026-11-08');assert.match(root.textContent,/No scheduled slots/);
          renderRoundReadiness(null,'2026-11-09');assert.match(root.textContent,/unavailable/);
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_company_logos_render_with_ticker_fallback_when_asset_fails(self) -> None:
        import base64

        helper = ROOT / "public/dashboard/symbol_identity.js"
        logos = ROOT / "public/dashboard/logos"
        for symbol in ("ADVANC", "KBANK", "BBL", "KTB", "SCB", "TRUE", "TTB"):
            self.assertTrue((logos / f"{symbol}.svg").is_file())
        self.assertIn("Wikimedia Commons", (logos / "README.md").read_text())
        module = "data:text/javascript;base64," + base64.b64encode(helper.read_bytes()).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ symbolIdentity }} from {module!r};
          class Element {{
            constructor(tag) {{ this.tag=tag; this.children=[]; this.events={{}}; this.classes=new Set(); this.classList={{add:(name)=>this.classes.add(name),remove:(name)=>this.classes.delete(name)}}; }}
            set className(value) {{ this.classes=new Set(value.split(/\s+/).filter(Boolean)); }}
            get className() {{ return [...this.classes].join(' '); }}
            setAttribute() {{}}
            append(...children) {{ for(const child of children) {{ child.parent=this; this.children.push(child); }} }}
            addEventListener(name,callback) {{ this.events[name]=callback; }}
            remove() {{ this.parent.children=this.parent.children.filter(child=>child!==this); }}
          }}
          globalThis.document={{createElement:(tag)=>new Element(tag)}};
          const advanc=symbolIdentity('ADVANC');
          const mark=advanc.children[0];
          const image=mark.children.find(child=>child.className==='symbol-logo');
          assert.equal(image.src,'./dashboard/logos/ADVANC.svg');
          assert.equal(mark.classes.has('has-logo'),true);
          assert.equal(advanc.children[1].textContent,'ADVANC');
          image.events.error();
          assert.equal(mark.classes.has('has-logo'),false);
          assert.equal(mark.children.some(child=>child.className==='symbol-logo'),false);
          assert.equal(mark.children[0].textContent,'AD');
          const unknown=symbolIdentity('AAPL');
          assert.equal(unknown.children[0].children.length,1);
          assert.equal(unknown.children[0].children[0].textContent,'AA');
        """
        result = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_dashboard_router_resolves_public_routes_and_valid_symbols(self) -> None:
        import base64

        source = (ROOT / "public/dashboard/router.js").read_bytes().replace(
            b"import { reviewDeployment, reviewModules } from './deploy_config.js';",
            b"const reviewDeployment=false;const reviewModules=new Set(['overview','stocks','metrics','candidate_history']);",
        )
        module = "data:text/javascript;base64," + base64.b64encode(source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ pageInfo, readRoute }} from {module!r};
          const symbols=['ADVANC','KBANK','BBL'];
          assert.equal(readRoute('#/overview',symbols).name,'overview');
          assert.deepEqual(readRoute('#/stock/BBL',symbols),{{name:'stock',symbol:'BBL'}});
          assert.deepEqual(readRoute('#/stock/FAKE',symbols),{{name:'stock',symbol:'ADVANC'}});
          assert.equal(readRoute('#/not-a-page',symbols).name,'overview');
          assert.equal(readRoute('#/demo',symbols).name,'overview');
          assert.equal(readRoute('#/health',symbols).name,'overview');
          assert.equal(readRoute('#/us-market',symbols).name,'overview');
          assert.equal(readRoute('#/candidates',symbols,false).name,'candidates');
          assert.equal(readRoute('#/predictions',symbols,false).name,'predictions');
          assert.equal(readRoute('#/predictions',symbols,true).name,'overview');
          assert.deepEqual(Object.keys(pageInfo),['overview','stock','predictions','candidates','analysis']);
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_daily_chart_uses_bounded_official_history_range(self) -> None:
        import base64

        module = (ROOT / "public" / "dashboard" / "api.js").as_uri()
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

        module = (ROOT / "public" / "dashboard" / "api.js").as_uri()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ getCandles }} from {module!r};
          const rows=await getCandles('BBL','1m','2026-10-16',undefined,undefined,async()=>({{
            ok:true,json:async()=>({{candles:[{{price:121.5,observation_time:'2026-10-16T04:00:00Z',source:'settrade_web'}}]}})
          }}));
          assert.equal(rows[0].price,121.5);
          assert.equal(rows[0].timestamp,'2026-10-16T04:00:00Z');
          for(const field of ['open','high','low','close'])assert.equal(Object.hasOwn(rows[0],field),false);
          let requested;
          const bars=await getCandles('BBL','1m','2026-10-19',undefined,undefined,async url=>{{
            requested=url;return {{ok:true,json:async()=>({{source:'yahoo_chart_1m',data_kind:'provider_1m_bar',
              candles:[{{timestamp:'2026-10-19T10:00:00+07:00',open:100,high:102,low:99,close:101,volume:10}}]}})}};
          }},'yahoo_chart_1m');
          assert.equal(new URL(requested,'http://localhost').searchParams.get('source'),'yahoo_chart_1m');
          assert.equal(bars[0].timestamp,'2026-10-19T10:00:00+07:00');
          assert.equal(bars[0].source,'yahoo_chart_1m');
          assert.equal(bars[0].close,101);
          assert.equal(bars[0].data_kind,'provider_1m_bar');
          let selectedRequest='';
          const snapshots=await getCandles('BBL','1m','2026-10-19',undefined,undefined,async url=>{{
            selectedRequest=url;return {{ok:true,json:async()=>({{source:'settrade_web',data_kind:'quote_snapshot',candles:[{{price:121.5,observation_time:'2026-10-19T10:00:00+07:00'}}]}})}};
          }},'settrade_web');
          assert.equal(new URL(selectedRequest,'http://localhost').searchParams.get('source'),'settrade_web');
          assert.equal(snapshots[0].price,121.5);
          assert.equal(snapshots[0].data_kind,'quote_snapshot');
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_fetch_timeout_aborts_the_underlying_request(self) -> None:
        import base64

        module = (ROOT / "public" / "dashboard" / "api.js").as_uri()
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

        module = (ROOT / "public" / "dashboard" / "api.js").as_uri()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ loadPredictionHistory }} from {module!r};
          let requested='';
          const data=await loadPredictionHistory({{page:3,sort:'asc',source:'oanor_set',symbol:'ADVANC',task:'task2',prediction_type:'intraday',model_version:'m1',prediction_source:'baseline',status:'PREDICTED',issued_from:'2026-10-01T00:00:00+07:00'}},async url=>{{requested=url;return {{ok:true,json:async()=>({{history:true}})}};}});
          assert.deepEqual(data,{{history:true}});
          const query=new URL(requested,'https://dashboard.invalid').searchParams;
          assert.equal(query.get('view'),'history');assert.equal(query.get('page'),'3');assert.equal(query.get('sort'),'asc');
          assert.equal(query.get('symbol'),'ADVANC');assert.equal(query.get('task'),'task2');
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

        module = (ROOT / "public" / "dashboard" / "api.js").as_uri()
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

        module = (ROOT / "public" / "dashboard" / "api.js").as_uri()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ filterPredictionSlots }} from {module!r};
          const slots = [
            {{symbol: 'ADVANC', task: 'task2', horizon: 'intraday', states: ['READY', 'PRESENT'], sources: ['oanor_set']}},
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

        module = (ROOT / "public" / "dashboard" / "api.js").as_uri()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ filterPredictionSlots, predictionStateOptions }} from {module!r};
          const refreshOne = [{{symbol: 'ADVANC', task: 'task2', horizon: 'intraday', states: ['MISSED', 'NO_RECORD'], sources: []}}];
          const selected = 'MISSED';
          const firstOptions = predictionStateOptions(refreshOne.flatMap(slot => slot.states), selected);
          assert.ok(firstOptions.includes(selected));
          assert.deepEqual(filterPredictionSlots(refreshOne, {{state: selected}}), refreshOne);
          const refreshTwo = [{{symbol: 'ADVANC', task: 'task2', horizon: 'intraday', states: ['READY', 'PRESENT'], sources: []}}];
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

        module = (ROOT / "public" / "dashboard" / "api.js").as_uri()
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

    def test_local_review_route_serves_the_vercel_dashboard_file(self) -> None:
        app = Application(object(), lambda: {}, "secret")
        status, content_type, body = app.handle("GET", "/review", {})

        self.assertEqual(status, 200)
        self.assertEqual(content_type, "text/html; charset=utf-8")
        self.assertEqual(body, (ROOT / "public" / "index.html").read_bytes())

    def test_local_server_serves_dashboard_assets_and_rejects_paths_outside_asset_root(self) -> None:
        app = Application(object(), lambda: {}, "secret")

        for name, content_type in (
            ("styles.css", "text/css; charset=utf-8"),
            ("app.js", "text/javascript; charset=utf-8"),
            ("logos/ADVANC.svg", "image/svg+xml"),
            ("logos/KBANK.svg", "image/svg+xml"),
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
        self.assertEqual({task for task, _horizon in releases}, {"task2", "task3"})
        self.assertFalse(releases[("task2", "intraday")]["release_available"])
        self.assertTrue(releases[("task3", "next_day")]["baseline"])
        self.assertEqual(releases[("task3", "next_day")]["execution_status"], "unknown_until_observed")
        round_contract = payload["round_prediction_contract"]
        self.assertEqual(round_contract["release_readiness"], "READY")
        round_releases = round_contract["release_readiness_by_slot"]
        self.assertEqual(len(round_releases), 8)
        self.assertEqual(
            {(item["task"], item["round"], item["symbol"]) for item in round_releases},
            {(task, round_name, symbol)
             for task in ("task2", "task3")
             for round_name in ("morning", "afternoon")
             for symbol in ("ADVANC", "KBANK")},
        )
        self.assertTrue(all(item["release_state"] == "READY" and item["release_id"]
                            and (item["release_reason"] is None or
                                 (item["task"] == "task2" and item["round"] == "afternoon"
                                  and item["release_reason"].startswith("owner_approved_2026-11-09")))
                            for item in round_releases))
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

    def test_dashboard_renders_two_market_symbols_eight_slots_and_unknown_outcomes(self) -> None:
        page = dashboard_source()
        fixtures = (ROOT / "public/dashboard/dev_fixtures.js").read_text()

        self.assertIn("symbols=(catalog.symbols||[]).filter(item=>item.quote_configured).map(item=>item.symbol)", page)
        self.assertIn("predictionSymbols=catalog.prediction_targets||[]", page)
        self.assertIn("research universe", page.lower())
        self.assertIn("tasks=catalog.prediction_tasks||[]", page)
        self.assertIn("horizons=catalog.prediction_horizons||[]", page)
        self.assertIn("for(const symbol of predictionSymbols)for(const task of tasks)for(const horizon of horizons)", page)
        self.assertIn("slots.find(item=>matches(item)&&item.schedule_applicable)||slots.find(matches)", page)
        self.assertIn("saved.length?'PRESENT':'NO_RECORD'", page)
        self.assertIn("showing ${visibleSlots.length} of 8 slots", page)
        self.assertNotIn("task1", page.lower())
        self.assertNotIn("task1", fixtures.lower())
        self.assertNotIn("even", fixtures.lower())
        self.assertNotIn("odd", fixtures.lower())
        self.assertIn("['Saved at',text(row.persisted_at||row.created_at,true)]", page)
        self.assertIn("View evaluation metrics", page)
        self.assertIn("predictionSourceThai(row.prediction_source)", page)
        self.assertIn("task==='task2'", page)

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

    def test_unavailable_chart_error_survives_interaction_redraw_until_refresh(self) -> None:
        app = (ROOT / "public" / "dashboard" / "app.js").read_text()
        self.assertIn("if(chart.dataset.apiStatus==='unavailable')return;drawChart(chart,rows,interval,tradeDate,view)", app)
        self.assertIn("chartController.clear('Chart data could not be loaded.','unavailable')", app)
        self.assertIn("else chartController.setRows(rows||[])", app)

    def test_active_top_navigation_reveals_route_and_keyboard_focus_without_page_scrolling(self) -> None:
        app = (ROOT / "public/dashboard/app.js").read_text()
        self.assertIn("revealPrimaryNavLink(primaryNav,link)", app)
        self.assertIn("document.querySelectorAll('.primary-nav')", app)
        self.assertIn("addEventListener('focusin'", app)
        self.assertIn("nav.scrollTo({left:target", app)
        self.assertNotIn("scrollIntoView", app)
        self.assertIn("prefers-reduced-motion: reduce", app)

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
        for control in ("history-issued-from", "history-issued-to", "history-model", "history-kind", "history-status", "history-sort", "history-previous", "history-next"):
            self.assertIn(f'id="{control}"', page)
        self.assertNotIn("Saved attempts, grouped by task.", page)
        self.assertIn("<summary>More filters</summary>", page)
        self.assertIn('<summary><span><strong>Filter saved attempts</strong></span></summary>', page)
        self.assertNotIn("Task groups apply within each horizon table.", page)
        self.assertIn('id="prediction-history-table"', page)
        self.assertIn("function groupPredictionHistoryBySymbolDate(records, sort='desc')", page)
        self.assertIn("Other or unknown horizon", page)
        self.assertNotIn('id="history-group"', page)
        self.assertNotIn("#history-group", (ROOT / "public/dashboard/app.js").read_text())
        self.assertIn("new Option('All symbols','')", page)
        self.assertIn("function showPredictionHistory(data,{page=1,onData=()=>{},view='table'}={})", page)
        self.assertIn("loadPredictionHistory(historyFiltersFromControls())", page)
        self.assertIn("No attempt in current results", page)
        self.assertIn("loadRoundSlots(tradeDate,roundSlotsFiltersFromControls())", page)
        self.assertIn("loadPredictionHistory(historyFiltersFromControls())", page)
        self.assertIn("openDetails.has(recordKey)", page)
        self.assertIn("node.querySelector(`[data-focus-key=\"${CSS.escape(focusedKey)}\"]`)?.focus()", page)
        self.assertIn("['Error', row.error_message]", page)
        self.assertIn("Exact model version<input id=\"history-model\"", (ROOT / "public/index.html").read_text())

    def test_two_round_slots_and_metrics_have_dedicated_dashboard_views(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        app = (ROOT / "public/dashboard/app.js").read_text()
        view = (ROOT / "public/dashboard/round_view.js").read_text()
        self.assertIn('id="round-slots"', page)
        self.assertIn('id="round-metrics-round"', page)
        self.assertIn('id="round-metrics-results"', page)
        for control in ('round-slot-symbol','round-slot-task','round-slot-round','round-metrics-window',
                        'round-metrics-from','round-metrics-to','round-metrics-symbol','round-metrics-task'):
            self.assertIn(f'id="{control}"',page)
        self.assertIn("roundMetricsFiltersFromControls()",app)
        self.assertIn("renderRoundSlots(roundResult?.status==='fulfilled'?roundResult.value:null,tradeDate,roundSlotsFiltersFromControls())", app)
        self.assertIn("One current selected candidate per date, round, symbol and task", page)
        self.assertIn("No final outcome matched an on-time prediction", view)
        self.assertIn("Confusion matrix", view)

    def test_two_round_views_are_primary_and_legacy_views_are_archived(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        round_metrics = page.index('id="round-metrics-results"')
        evaluation_archive = page.index('<details class="legacy-archive">')

        self.assertIn('<details id="round-metrics-diagnostics" class="legacy-archive">', page)
        self.assertLess(page.index('id="local-metrics-results"'), page.index('id="round-metrics-diagnostics"'))
        self.assertLess(round_metrics, evaluation_archive)
        self.assertEqual(page.count('<summary>Legacy archive · intraday / next_day'), 1)
        self.assertNotIn('<details class="legacy-archive" open>', page)
        self.assertIn('id="round-slots-title">Current predictions · Morning / Afternoon', page)
        self.assertIn('id="round-metrics-title">Current contract metrics · Morning / Afternoon', page)

    def test_filter_controls_use_consistent_cards_across_dashboard_pages(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        styles = (ROOT / "public/dashboard/styles.css").read_text()

        for marker in (
            '<section class="filter-card toolbar" aria-label="Page filters">',
            'id="prediction-symbol-control" class="control-group" hidden',
            'id="prediction-advanced-filters" class="prediction-filter-panel" hidden',
            'class="filter-card prediction-filter-panel history-filter-panel"',
            'class="filter-card metrics-filter-card" aria-label="Metrics filters"',
        ):
            self.assertIn(marker, page)
        for selector in (
            ".filter-card {",
            ".filter-card-controls { display: grid;",
            ".filter-card input, .filter-card select {",
            ".filter-card input:focus-visible, .filter-card select:focus-visible {",
            ".filter-card-heading { align-items: flex-start; flex-direction: column;",
        ):
            self.assertIn(selector, styles)
        self.assertIn(".history-filter-panel", styles)
        self.assertIn(".prediction-sheet-wrap { min-width: 0; overflow-x: auto;", styles)
        self.assertIn(".prediction-sheet { min-width: 940px; }", styles)
        self.assertIn(".prediction-sheet-field { position: sticky; left: 150px;", styles)
        self.assertIn(".prediction-sheet-subvalue + .prediction-sheet-subvalue", styles)
        self.assertNotIn(".prediction-matrix", styles)
        self.assertNotIn('data-history-view="cards"', page)
        self.assertIn('data-history-view="table"', page)
        self.assertIn('data-history-view="tasks"', page)
        self.assertNotIn("renderSymbolDateGroup", (ROOT / "public/dashboard/predictions_view.js").read_text())
        self.assertIn("predictionHistoryView='table'", (ROOT / "public/dashboard/app.js").read_text())
        self.assertIn('aria-label="Task detail view"', page)
        self.assertIn('aria-pressed="true"', page)
        self.assertIn('aria-pressed="false"', page)
        self.assertIn("predictionHistoryView=button.dataset.historyView", (ROOT / "public/dashboard/app.js").read_text())
        self.assertIn("function renderTaskSheetGroup(group, openDetails)", (ROOT / "public/dashboard/predictions_view.js").read_text())
        predictions = (ROOT / "public/dashboard/predictions_view.js").read_text()
        self.assertIn("['timestamp', 'Timestamp']", predictions)
        self.assertIn("['result', 'Result']", predictions)
        self.assertIn("['input', 'Input quality']", predictions)
        self.assertIn("['model', 'Model type / version']", predictions)
        self.assertIn("['status', 'Run status / details']", predictions)
        self.assertIn("renderSheetFieldCell(task?.intraday || [], field, openDetails)", predictions)
        self.assertIn("renderSheetFieldCell(task?.next_day || [], field, openDetails)", predictions)
        self.assertIn(".prediction-task-sheet-table { width: 100%; min-width: 940px;", styles)
        self.assertIn(".prediction-task-sheet-wrap { min-width: 0; overflow-x: auto;", styles)
        self.assertIn("className = 'prediction-task-sheet-table'", (ROOT / "public/dashboard/predictions_view.js").read_text())
        self.assertIn(".task-sheet-result.outcome-positive", styles)
        self.assertIn(".task-sheet-result.outcome-negative", styles)
        self.assertIn(".toolbar .control-group { grid-template-columns: minmax(0, 1fr); }", styles)
        self.assertNotIn('class="filter-card prediction-primary-filter"', page)
        app = (ROOT / "public/dashboard/app.js").read_text()
        self.assertIn("document.querySelector('#prediction-symbol-control').hidden=!predictionPage", app)
        self.assertIn("document.querySelector('#prediction-advanced-filters').hidden=!predictionPage", app)
        self.assertIn("document.querySelector('#prediction-filter-title').hidden=!predictionPage", app)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_prediction_history_excludes_retired_task_and_groups_active_tasks(self) -> None:
        import base64

        format_source = (ROOT / "public/dashboard/format.js").read_bytes()
        identity_source = (ROOT / "public/dashboard/symbol_identity.js").read_bytes()
        format_module = "data:text/javascript;base64," + base64.b64encode(format_source).decode()
        identity_module = "data:text/javascript;base64," + base64.b64encode(identity_source).decode()
        source = (ROOT / "public/dashboard/predictions_view.js").read_text().replace("'./format.js'", repr(format_module)).replace("'./symbol_identity.js'", repr(identity_module))
        module = "data:text/javascript;base64," + base64.b64encode(source.encode()).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ groupPredictionHistoryBySymbolDate, groupPredictionHistoryByDate, predictionOutcomeClass }} from {module!r};
          const records=[
            {{ symbol: 'ADVANC', task: 'task2', prediction_type: 'intraday', issued_at: '2026-10-16T03:00:00Z', prediction_id: '2i' }},
            {{ symbol: 'ADVANC', task: 'task2', prediction_type: 'intraday', issued_at: '2026-10-16T02:00:00Z', prediction_id: '2i-revision' }},
            {{ symbol: 'ADVANC', task: 'task3', prediction_type: 'unexpected', issued_at: '2026-10-16T09:00:00Z', prediction_id: '3u' }},
            {{ symbol: 'KBANK', task: 'task1', prediction_type: 'intraday', issued_at: '2026-10-16T03:00:00Z', prediction_id: 'legacy-task1' }},
          ];
          const result = groupPredictionHistoryBySymbolDate(records);
          assert.equal(result.length, 1);
          assert.equal(result[0].symbol, 'ADVANC');
          assert.equal(result[0].date, '2026-10-16');
          assert.deepEqual(result[0].tasks.map(task => task.task), ['task2', 'task3']);
          assert.deepEqual(result[0].tasks[0].intraday.map(row => row.prediction_id), ['2i', '2i-revision']);
          assert.deepEqual(result[0].otherHorizon.map(row => row.prediction_id), ['3u']);
          const sheets=groupPredictionHistoryByDate(records);
          assert.equal(sheets.length,1);
          assert.equal(sheets[0].date,'2026-10-16');
          assert.equal(sheets[0].attempts,3);
          assert.deepEqual(sheets[0].symbols.map(symbol=>symbol.symbol),['ADVANC']);
          assert.deepEqual(sheets[0].symbols[0].tasks[0].intraday.map(row=>row.prediction_id),['2i','2i-revision']);
          assert.equal(predictionOutcomeClass('task2','Up'),'outcome-positive');
          assert.equal(predictionOutcomeClass('task2','Not Up'),'outcome-negative');
          assert.equal(predictionOutcomeClass('task2','not_up'),'outcome-negative');
          assert.equal(predictionOutcomeClass('task3','344.00'),'outcome-neutral');
          assert.equal(predictionOutcomeClass('task1','Even'),'outcome-neutral');
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_stock_health_payload_transitions_from_healthy_to_unknown(self) -> None:
        import base64

        module = (ROOT / "public" / "dashboard" / "api.js").as_uri()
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
        self.assertIn("renderRoundSlots(roundResult?.status==='fulfilled'?roundResult.value:null,tradeDate,roundSlotsFiltersFromControls())", page)
        self.assertIn("document.querySelector('#predictions').replaceChildren()", page)
        self.assertIn("document.querySelector('#slot-state').textContent='Schedule status could not be checked.'", page)
        self.assertIn("document.querySelector('#cards').replaceChildren()", page)
        self.assertIn("clearStatusBanner()", page)
        shell = (ROOT / "public/index.html").read_text()
        self.assertNotIn("health-cards", shell)
        self.assertNotIn("data-cards", shell)
        self.assertIn("roundSlotsFiltersFromControls()", page)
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
        self.assertIn("if(!reviewDeployment){if(healthResult.status==='fulfilled')updateMarketStatus(healthResult.value);else clearStatusBanner();}", app)
        self.assertIn("Feed data status: ${overall}", app)
        self.assertIn('id="page-api-status" aria-live="polite">Feed data status: waiting', shell)
        self.assertNotIn("Data status: Available", app)
        self.assertIn("settrade_web:'Settrade snapshot'", dashboard_source())
        self.assertIn('id="market-data-source"', shell)
        self.assertIn('value="yahoo_chart_1m"', shell)
        self.assertIn('value="settrade_web"', shell)
        self.assertIn("source-pill ${sourceClass", app)
        styles = (ROOT / "public/dashboard/styles.css").read_text()
        self.assertIn(".source-yahoo", styles)
        self.assertIn(".source-settrade", styles)
        self.assertIn("'No bars are available.'", app)
        self.assertIn("PENDING:'Pending'", (ROOT / "public/dashboard/format.js").read_text())

    def test_dashboard_metrics_are_live_and_require_matched_verified_outcomes(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        app = (ROOT / "public/dashboard/app.js").read_text()
        self.assertIn('id="metrics-window"', page)
        self.assertIn('id="metrics-results"', page)
        self.assertIn("loadMetrics(metricsFiltersFromControls())", app)
        self.assertNotIn("Scores stay separate by task, symbol, and horizon.", page)
        self.assertNotIn('id="page-subtitle"', page)
        self.assertNotIn('class="note metrics-contract-note"', page)
        self.assertNotIn('id="metrics-fallback-help"', page)
        self.assertNotIn('id="metrics-degraded-help"', page)
        self.assertIn('id="metrics-status" role="status"', page)
        self.assertIn('id="research-coverage"', page)
        self.assertIn("Persisted on-time evidence only; user delivery is unverified.", (ROOT / "public/dashboard/metrics_view.js").read_text())
        self.assertIn("No evaluated prediction records for the selected period.", (ROOT / "public/dashboard/metrics_view.js").read_text())
        self.assertIn("real_model_accuracy_eligible", (ROOT / "api/metrics.py").read_text())

    def test_metrics_controls_and_charts_are_responsive_and_accessible(self) -> None:
        page = (ROOT / "public/index.html").read_text()
        app = (ROOT / "public/dashboard/app.js").read_text()
        view = (ROOT / "public/dashboard/metrics_view.js").read_text()
        styles = (ROOT / "public/dashboard/styles.css").read_text()
        for control in ("metrics-window", "metrics-from", "metrics-to", "metrics-symbol", "metrics-horizon",
                        "metrics-include-fallback", "metrics-include-degraded", "metrics-scope", "metrics-model", "metrics-source"):
            self.assertIn(f'id="{control}"', page)
        self.assertIn('role="tablist" aria-label="Task metrics"', page)
        self.assertNotIn('id="metrics-fallback-help"', page)
        self.assertNotIn('id="metrics-degraded-help"', page)
        self.assertIn(".metrics-filter-card .metrics-switch { display: flex;", styles)
        self.assertIn("event.key==='ArrowRight'", app)
        self.assertIn("event.key==='Home'", app)
        self.assertIn("aria-selected", app)
        self.assertIn("scored_samples", view)
        self.assertIn("chartWidth(container.clientWidth", view)
        self.assertIn("xLabelIndexes(series.length", view)
        self.assertIn("createElementNS(NS, 'title')", view)
        self.assertIn("customMetricsRangeReady", app)
        self.assertIn("metricsRefreshBlockedByCustomRange", app)
        self.assertIn("addEventListener('resize'", app)
        self.assertIn("redrawMetrics()", app)
        self.assertIn("selected>Same day (intraday)", page)
        self.assertIn('aria-selected="true" aria-controls="metrics-results" tabindex="0" data-metrics-task="task2"', page)
        self.assertIn("@media (max-width: 650px)", styles)
        self.assertIn(".metrics-groups { display: grid;", styles)
        self.assertNotIn("min-width: 920px", styles)
        self.assertNotIn("innerHTML", view)
        controls = page[page.index('<div class="metrics-controls">'):page.index('</div>\n          <div id="metrics-custom-range"')]
        self.assertNotIn('id="metrics-custom-range"', controls)
        self.assertIn(".metrics-custom-range:not([hidden]) { grid-template-columns: repeat(2, minmax(0, 1fr)); }", styles)

    def test_metrics_pending_and_incomplete_states_hide_nondefinitive_counts(self) -> None:
        app = (ROOT / "public/dashboard/app.js").read_text()
        view = (ROOT / "public/dashboard/metrics_view.js").read_text()
        self.assertIn("renderMetricsPending();", app)
        self.assertIn("refreshRequest++;", app)
        self.assertIn("if(!isCurrentRefresh(request,refreshRequest))return;", app)
        self.assertIn("if (!complete || status === 'error')", view)
        self.assertIn("KPI values and counts are not definitive", view)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for metrics filter behavior checks")
    def test_metrics_query_serializes_period_scope_and_independent_switches(self) -> None:
        import base64

        module = (ROOT / "public/dashboard/api.js").as_uri()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ metricsQuery, loadMetrics, loadRoundSlots }} from {module!r};
          const query=metricsQuery({{period:'custom',from:'2026-10-01',to:'2026-10-17',task:'task3',symbol:'ADVANC',horizon:'next_day',scope:'system',model:'baseline-v1',source:'settrade_web',include_fallback:true,include_degraded:false,page:2,page_size:50}});
          assert.equal(query.get('from'),'2026-10-01');
          assert.equal(query.get('to'),'2026-10-17');
          assert.equal(query.get('task'),'task3');
          assert.equal(query.get('include_fallback'),'true');
          assert.equal(query.get('include_degraded'),'false');
          assert.equal(query.get('page'),'2');
          assert.equal(query.has('days'),false);
          const rolling=metricsQuery({{period:'30'}});
          assert.equal(rolling.get('days'),'30');
          assert.equal(metricsQuery({{period:'all_time'}}).has('days'),false);
          assert.throws(()=>metricsQuery({{period:'custom'}}),/Invalid metrics date range/);
          assert.throws(()=>metricsQuery({{period:'custom',from:'2026-10-01'}}),/Invalid metrics date range/);
          assert.throws(()=>metricsQuery({{period:'31'}}),/Invalid metrics period/);
          let requested='';
          await loadMetrics({{period:'7',include_fallback:false,include_degraded:true}},async url=>{{requested=url;return {{ok:true,json:async()=>({{complete:true}})}};}});
          assert.match(requested,/days=7/);
          assert.match(requested,/include_fallback=false/);
          assert.match(requested,/include_degraded=true/);
          await loadMetrics({{period:'custom',from:'2026-10-01',to:'2026-10-17'}},async url=>{{requested=url;return {{ok:true,json:async()=>({{complete:true}})}};}});
          assert.match(requested,/from=2026-10-01/);assert.match(requested,/to=2026-10-17/);
          for(const fallback of [false,true])for(const degraded of [false,true]){{
            const toggles=metricsQuery({{period:'all_time',include_fallback:fallback,include_degraded:degraded}});
            assert.equal(toggles.get('include_fallback'),String(fallback));
            assert.equal(toggles.get('include_degraded'),String(degraded));
          }}
          const rounds=metricsQuery({{period:'30',contract_version:'cn340-two-round-v1',round:'morning',task:'task2',symbol:'KBANK',horizon:'next_day',scope:'system'}});
          assert.equal(rounds.get('contract_version'),'cn340-two-round-v1');
          assert.equal(rounds.get('round'),'morning');
          assert.equal(rounds.get('task'),'task2');assert.equal(rounds.get('symbol'),'KBANK');
          assert.equal(rounds.has('horizon'),false);assert.equal(rounds.has('scope'),false);
          await loadRoundSlots('2026-11-09',{{round:'afternoon',task:'task3',symbol:'ADVANC'}},async url=>{{requested=url;return {{ok:true,json:async()=>({{status:'ok'}})}};}});
          assert.match(requested,/contract_version=cn340-two-round-v1/);
          assert.match(requested,/view=slots/);assert.match(requested,/round=afternoon/);
        """
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for metrics interaction behavior checks")
    def test_metrics_custom_guard_stale_response_and_keyboard_tabs(self) -> None:
        app = (ROOT / "public/dashboard/app.js").read_text()
        custom_guard = app[app.index("function metricsCustomRangePending"):app.index("\nfunction invalidateMetricsFilters")]
        apply_range = app[app.index("function applyMetricsDateRange"):app.index("\nfunction selectMetricsTask")]
        task_helpers = app[app.index("function selectMetricsTask"):app.index("\nfunction applyRoute")]
        current_result = app[app.index("function renderCurrentMetricsResult"):app.index("\nasync function performRefresh")]
        script = """
          import assert from 'node:assert/strict';
          const tabs=['','task2','task3'].map((task,index)=>({id:task||'all',dataset:{metricsTask:task},tabIndex:index===1?0:-1,attrs:{},setAttribute(key,value){this.attrs[key]=value;},focus(){document.activeElement=this;}}));
          const results={setAttribute(key,value){this[key]=value;}};
          const windowControl={value:'custom'};let currentPage={name:'analysis'},customMetricsRangeReady=false,refreshRequest=1,invalidations=0;
          const rendered=[];let rangePrompts=0,metricRequest='';const error={textContent:''},legacyArchive={open:true};const document={activeElement:null,querySelector(key){return key==='#metrics-window'?windowControl:key==='#view-analysis .legacy-archive'?legacyArchive:results;},querySelectorAll(){return tabs;}};
          function invalidateMetricsFilters(){invalidations++;}
          function renderMetricsRangeNeeded(){rangePrompts++;}
          function isCurrentRefresh(request,current){return request===current;}
          function renderMetrics(payload){rendered.push(payload.version);}
          let validTradeDate=value=>/^2026-10-\\d{2}$/.test(value),todayThai=()=> '2026-10-18';
          __HELPERS__
          let fetches=0;async function refreshAction(){if(metricsRefreshBlockedByCustomRange())return;fetches++;}
          await refreshAction();await refreshAction();assert.equal(fetches,0,'blank custom draft blocks manual and minute refresh before fetch');assert.equal(rangePrompts,2,'blocked refreshes show a non-loading choose-dates state');
          assert.equal(applyMetricsDateRange('','2026-10-16',error),false);assert.match(error.textContent,/valid range/);assert.equal(metricRequest,'','partial Apply does not request metrics');
          assert.equal(applyMetricsDateRange('2026-10-14','2026-10-16',error),true);assert.equal(error.textContent,'');assert.equal(invalidations,1,'valid Apply invalidates and requests the selected population');
          customMetricsRangeReady=true;await refreshAction();assert.equal(fetches,1,'applied valid range reaches the metrics request path');
          customMetricsRangeReady=false;assert.equal(metricsCustomRangePending(),true,'partial custom draft remains pending');
          const pendingResponse=Promise.resolve({status:'fulfilled',value:{version:'old-filter'}}).then(result=>renderCurrentMetricsResult(1,result));
          refreshRequest=2;await pendingResponse;
          assert.deepEqual(rendered,[],'response for previous filters cannot render after invalidation');
          assert.equal(renderCurrentMetricsResult(2,{status:'fulfilled',value:{version:'latest-filter'}}),true);
          assert.deepEqual(rendered,['latest-filter'],'latest queued result renders');
          const right={key:'ArrowRight',preventDefault(){this.prevented=true;}};handleMetricsTaskKeydown(right,tabs[0]);
          assert.equal(tabs[1].attrs['aria-selected'],'true');assert.equal(tabs[1].tabIndex,0);assert.equal(document.activeElement,tabs[1]);assert.equal(right.prevented,true);
          const home={key:'Home',preventDefault(){}};handleMetricsTaskKeydown(home,tabs[1]);assert.equal(document.activeElement,tabs[0]);
          const end={key:'End',preventDefault(){}};handleMetricsTaskKeydown(end,tabs[0]);assert.equal(document.activeElement,tabs[2]);
          assert.ok(invalidations>=3,'keyboard task changes invalidate the previous population');
        """.replace("__HELPERS__", "\n" + custom_guard + "\n" + apply_range + "\n" + task_helpers + "\n" + current_result)
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard renderer checks")
    def test_metrics_dom_renders_task_charts_samples_details_and_incomplete_state(self) -> None:
        import base64

        source = (ROOT / "public/dashboard/metrics_view.js").read_text()
        source = source.replace(
            "import { num, sourceThai, predictionSourceThai, taskThai, horizonThai } from './format.js';",
            "const num=value=>value==null?'—':Number(value).toFixed(2); const sourceThai=value=>value; const predictionSourceThai=value=>value; const taskThai=value=>value; const horizonThai=value=>value; const captureDisclosureState=root=>({openKeys:new Set(root.querySelectorAll('details[data-disclosure-key]').filter(node=>node.open).map(node=>node.dataset.disclosureKey)),focusedKey:document.activeElement?.dataset?.focusKey}); const restoreDisclosureState=(root,state)=>{for(const node of root.querySelectorAll('details[data-disclosure-key]'))node.open=state.openKeys.has(node.dataset.disclosureKey);if(state.focusedKey)root.querySelectorAll('[data-focus-key]').find(node=>node.dataset.focusKey===state.focusedKey)?.focus();};",
        ).replace(
            "import { captureDisclosureState, restoreDisclosureState } from './format.js';",
            "",
        ).replace(
            "import { symbolIdentity } from './symbol_identity.js';",
            "const symbolIdentity=value=>{const node=document.createElement('span');node.textContent=value;return node;};",
        ).replace(
            "import { chartWidth, xLabelIndexes } from './charts.js';",
            "const chartWidths=globalThis.__chartWidths||(globalThis.__chartWidths=[]); const chartWidth=value=>{chartWidths.push(value);return value||420;}; const xLabelIndexes=(count)=>Array.from({length:count},(_,index)=>index);",
        )
        module = "data:text/javascript;base64," + base64.b64encode(source.encode()).decode()
        script = """
          import assert from 'node:assert/strict';
          import {{ renderMetrics, renderMetricsRangeNeeded, redrawMetrics }} from "__MODULE__";
          class Node {{
            constructor(tag){{this.tag=tag;this.children=[];this.attrs={{}};this.dataset={{}};this.style={{}};this._text='';this.open=false;}}
            append(...nodes){{for(const node of nodes){{node.parent=this;this.children.push(node);}}}}
            replaceChildren(...nodes){{this.children=[...nodes];this._text='';}}
            set textContent(value){{this._text=String(value);this.children=[];}}
            get textContent(){{return this._text+this.children.map(child=>child.textContent||'').join('');}}
            setAttribute(key,value){{this.attrs[key]=String(value);if(key.startsWith('data-'))this.dataset[key.slice(5).replace(/-([a-z])/g,(_,letter)=>letter.toUpperCase())]=String(value);}}
            getAttribute(key){{return this.attrs[key]||null;}}
            get options(){{return this.children;}}
            get clientWidth(){{return this.className==='metrics-chart'&&this.parent?(globalThis.__chartContainerWidth||((this.parent.parent?.children.length||0)>1?360:1266)):0;}}
            querySelectorAll(selector){{const found=[];const visit=node=>{{for(const child of node.children){{if(selector==='details[data-disclosure-key]'&&child.tag==='details'&&child.dataset.disclosureKey)found.push(child);if(selector==='[data-focus-key]'&&child.dataset.focusKey)found.push(child);visit(child);}}}};visit(this);return found;}}
            focus(){{document.activeElement=this;}}
          }}
          const nodes=new Map(['#metrics-status-badge','#metrics-status','#metrics-results','#metrics-model','#metrics-source'].map(key=>[key,new Node('div')]));
          globalThis.document={{activeElement:null,createElement:tag=>new Node(tag),createElementNS:(_ns,tag)=>new Node(tag),createTextNode:text=>new Node('#text'),querySelector:key=>nodes.get(key)||null}};
          globalThis.window={{innerWidth:768}};
          globalThis.Option=class extends Node{{constructor(text,value){{super('option');this.textContent=text;this.value=value;}}}};
          const fixture={{status:'available',complete:true,window:{{from:null,to:'2026-10-17'}},population_label:'Genuine ML',scope:'model',closed_recorded_slots:2,actual_closed_slots:2,actual_coverage:1,evaluation_coverage:1,matched_slots:2,scored_slots:2,scored_counts:{{peer_healthy:2}},diagnostic_cells:{{peer_healthy:2}},diagnostic_marginals:{{fallback:0,degraded:0,fallback_and_degraded_overlap:0}},excluded:{{}},unresolved_record_count:168,unresolved_record_scope:'all_complete_raw_prediction_history',groups:[{{group_id:'g1',task:'task3',symbol:'ADVANC',horizon:'intraday',model_version:'v1',prediction_method:'peer_model',input_source:'settrade_web',n:2,mae:1,rmse:1.4,oosr2:null,oosr2_reason:'matching_b0_anchor_unavailable',regression_sample_count:2,series:[{{target_trade_date:'2026-10-16',n:1,mae:1,rmse:1}},{target_trade_date:'2026-10-17',n:2,mae:1,rmse:1.4}],scored_samples:[{{target_trade_date:'2026-10-16',prediction_id:'p1',prediction:11,actual:10,error:1}},{{target_trade_date:'2026-10-17',prediction_id:'p2',prediction:12,actual:10,error:2}}],error_histogram:{{bins:[{{from:'1',to:'1',count:1}},{{from:'2',to:'2',count:1}}]}}}}],comparisons:[],detail_scored_total:2,detail_ledger_total:2,detail_pagination:{{page:1,pages:1,has_more:false,rows:[{{eligible:true,symbol:'ADVANC',task:'task3',horizon:'intraday',target_trade_date:'2026-10-16',prediction_id:'p1',prediction_value:11,actual_value:10,prediction_evidence:{{created_at:'2026-10-16T15:50:00+07:00',execution_mode:'LIVE'}}}}]}},filter_options:{{models:['v1'],sources:['settrade_web']}}}};
          fixture.groups.push({{group_id:'task2-zero-support',task:'task2',symbol:'KBANK',horizon:'intraday',model_version:'v1',prediction_method:'peer_model',input_source:'settrade_web',n:1,accuracy:0,balanced_accuracy:null,f1_positive:0,f1_macro:null,support_by_class:{{'Not Up':0,Up:1}},predicted_distribution:{{'Not Up':1,Up:0}},recall_by_class:{{'Not Up':null,Up:0}},f1_by_class:{{'Not Up':0,Up:0}},confusion_matrix:{{labels:['Not Up','Up'],values:[[0,0],[1,0]]}},series:[],scored_samples:[{{target_trade_date:'2026-10-16',prediction_id:'c1',prediction:'Not Up',actual:'Up',error:1}}]}});
          renderMetrics(fixture);
          const output=nodes.get('#metrics-results');
          assert.match(nodes.get('#metrics-status').textContent,/Across all recorded prediction history, 168 records have unresolved slot identity/);
          assert.match(output.textContent,/Actual versus predicted/);
          assert.match(output.textContent,/Error distribution/);
          assert.match(output.textContent,/Recorded timing and quality evidence/);
          assert.match(output.textContent,/Support 0 · Predicted 1 · Recall — · F1 0.0%/);
          assert.match(output.textContent,/Rows are actual labels; columns are predicted labels/);
          const allNodes=[];const collect=node=>{{for(const child of node.children||[]){{allNodes.push(child);collect(child);}}}};collect(output);
          assert.equal(allNodes.filter(node=>node.className==='metrics-group').length,2);
          assert.deepEqual(globalThis.__chartWidths,[360,360,360],'charts measure after every grid card is mounted and the two-column width is settled');
          globalThis.__chartContainerWidth=320;redrawMetrics();
          assert.deepEqual(globalThis.__chartWidths,[360,360,360,320,320,320],'resize redraw measures the new connected container width');
          const currentNodes=[];const collectCurrent=node=>{{for(const child of node.children||[]){{currentNodes.push(child);collectCurrent(child);}}}};collectCurrent(output);
          assert.equal(currentNodes.filter(node=>node.tag==='svg').every(node=>node.getAttribute('viewBox').startsWith('0 0 320 ')),true,'redrawn chart viewBoxes fit the resized width');
          const evidence=output.querySelectorAll('details[data-disclosure-key]').find(node=>node.dataset.disclosureKey==='evidence:p1');
          evidence.open=true;const summary=evidence.children[0];summary.dataset.focusKey=evidence.dataset.disclosureKey;summary.focus();
          renderMetrics(fixture);
          const refreshedEvidence=nodes.get('#metrics-results').querySelectorAll('details[data-disclosure-key]').find(node=>node.dataset.disclosureKey==='evidence:p1');
          assert.equal(refreshedEvidence.open,true,'same-population refresh preserves open evidence details');
          assert.equal(document.activeElement.dataset.focusKey,'evidence:p1','same-population refresh restores detail focus');
          const charts=[];const walk=node=>{{if(node.dataset?.sampleCount)charts.push(node.dataset.sampleCount);for(const child of node.children||[])walk(child);}};walk(output);
          assert.deepEqual(charts,['2','2']);
          renderMetricsRangeNeeded();
          assert.equal(nodes.get('#metrics-status-badge').textContent,'Range required');
          assert.match(nodes.get('#metrics-status').textContent,/Choose both dates, then apply/);
          assert.doesNotMatch(output.textContent,/Closed recorded slots/);
          renderMetrics({{status:'incomplete',complete:false,reason:'history_read_incomplete',matched_slots:0,closed_recorded_slots:0,groups:[]}});
          assert.match(output.textContent,/not definitive/);
          assert.doesNotMatch(output.textContent,/Closed recorded slots/);
        """
        script = script.replace("{{", "{").replace("}}", "}").replace("__MODULE__", module)
        result = subprocess.run([shutil.which("node"), "--input-type=module", "-e", script], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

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
          import {{ sourceThai, sourceClass, predictionSourceThai, taskThai, horizonThai, predictionStatusThai, predictionStatusClass, qualityThai }} from {module!r};
          assert.equal(sourceThai('settrade_web'),'Settrade snapshot');
          assert.match(sourceThai('yahoo_chart_1m'),/Yahoo Finance.*OHLCV/);
          assert.equal(sourceClass('yahoo_chart_1m'),'source-yahoo');
          assert.equal(sourceClass('settrade_web'),'source-settrade');
          assert.equal(sourceClass('hybrid'),'source-mixed');
          assert.equal(sourceThai('set_web_daily'),'SET published daily history');
          assert.equal(predictionSourceThai('baseline'),'Baseline');
          assert.equal(predictionSourceThai('legacy_unknown'),'Legacy result · source unknown');
          assert.equal(predictionSourceThai(null),'Unknown result source');
          assert.equal(taskThai('task1'),'task1');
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
        identity_source = (ROOT / "public/dashboard/symbol_identity.js").read_bytes()
        identity_module = "data:text/javascript;base64," + base64.b64encode(identity_source).decode()
        render = app[app.index("function showPredictions(data,tradeDate){"):app.index("\nfunction showPredictionLoading", app.index("function showPredictions(data,tradeDate){"))]
        format_source = (ROOT / "public/dashboard/format.js").read_bytes()
        api_module = (ROOT / "public/dashboard/api.js").as_uri()
        format_module = "data:text/javascript;base64," + base64.b64encode(format_source).decode()
        script = f"""
          import assert from 'node:assert/strict';
          import {{ text, num, sourceThai, predictionSourceThai, taskThai, horizonThai, predictionStatusThai, predictionStatusClass, qualityThai, predictionDetailKey, showPredictionLoading }} from {format_module!r};
          import {{ symbolIdentity }} from {identity_module!r};
          import {{ filterPredictionSlots, predictionStateOptions }} from {api_module!r};
          const predictionSymbols=['ADVANC','KBANK'],tasks=['task2','task3'],horizons=['intraday','next_day'];
          class FakeNode{{constructor(tag='div'){{this.tagName=tag;this.children=[];this.dataset={{}};this.value='';this.open=false;this._text='';this._className='';this.classList={{add:name=>this._className=[...new Set([...this._className.split(' '),name])].filter(Boolean).join(' '),remove:name=>this._className=this._className.split(' ').filter(item=>item!==name).join(' ')}};}}set className(value){{this._className=value;}}get className(){{return this._className;}}setAttribute(){{}}addEventListener(){{}}append(...nodes){{for(const node of nodes)if(node){{node.parent=this;this.children.push(node);}}}}appendChild(node){{this.append(node);return node;}}remove(){{this.parent.children=this.parent.children.filter(node=>node!==this);}}replaceChildren(...nodes){{this.children=[...nodes];}}set textContent(value){{this._text=String(value);this.children=[];}}get textContent(){{return this._text;}}querySelectorAll(selector){{const nodes=[];const visit=node=>{{for(const child of node.children){{if(selector==='details[open]'&&child.tagName==='details'&&child.open)nodes.push(child);if(selector==='[data-focus-key]'&&child.dataset.focusKey)nodes.push(child);visit(child);}}}};visit(this);return nodes;}}focus(){{document.activeElement=this;}}}}
          const ids=['#prediction-source','#predictions','#prediction-state','#slot-state','#prediction-state-filter','#prediction-symbol-filter','#prediction-task-filter','#prediction-horizon-filter','#outcome-state'];
          const nodes=new Map(ids.map(id=>[id,new FakeNode(id==='#predictions'?'section':'div')]));
          nodes.get('#prediction-source').value='';nodes.get('#prediction-symbol-filter').value='';nodes.get('#prediction-task-filter').value='';nodes.get('#prediction-horizon-filter').value='';nodes.get('#prediction-state-filter').value='';
          globalThis.document={{activeElement:null,querySelector:id=>nodes.get(id),createElement:tag=>new FakeNode(tag)}};
          let predictionData=null,predictionDate=null;
          globalThis.Option=class FakeOption extends FakeNode{{constructor(label,value){{super('option');this.textContent=label;this.value=value;}}}};
          globalThis.symbolIdentity=symbolIdentity;globalThis.text=text;globalThis.num=num;globalThis.sourceThai=sourceThai;globalThis.predictionSourceThai=predictionSourceThai;globalThis.taskThai=taskThai;globalThis.horizonThai=horizonThai;globalThis.predictionStatusThai=predictionStatusThai;globalThis.predictionStatusClass=predictionStatusClass;globalThis.predictionStateThai=predictionStatusThai;globalThis.qualityThai=qualityThai;globalThis.predictionDetailKey=predictionDetailKey;globalThis.showPredictionLoading=showPredictionLoading;globalThis.filterPredictionSlots=filterPredictionSlots;globalThis.predictionStateOptions=predictionStateOptions;
          {render}
          const row=(source,id)=>({{source,symbol:'ADVANC',task:'task2',prediction_horizon:'intraday',origin_trade_date:'2026-10-16',target_trade_date:'2026-10-16',prediction_id:id,revision_no:0,prediction_label:'Up',prediction_source:source==='oanor_set'?'peer_model':'fallback',input_quality:'healthy',status:'PREDICTED',issued_at:'2026-10-16T08:00:00Z',generated_at:'2026-10-16T08:00:01Z',deadline_at:'2026-10-16T09:00:00Z',created_at:'2026-10-16T08:00:02Z',persisted_before_deadline:true,real_model_accuracy_eligible:source==='oanor_set',input_quality_details:{{run_id:'run-1'}},prediction_audit:{{quality_status:'PASS',fallback_used:source!=='oanor_set',fallback_reason:source==='mt5_manual'?'manual replay':'',}}}});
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

        for view in ("overview", "stock", "predictions", "analysis", "candidates"):
            self.assertIn(f'data-nav="{view}"', page)
            self.assertIn(f'data-view="{view}"', page)
        self.assertNotIn('data-system-nav=', page)
        self.assertNotIn('data-nav="health"', page)
        self.assertNotIn('data-nav="us-market"', page)
        self.assertIn('link.href=`#/stock/${symbol}`', app)
        self.assertIn("window.addEventListener('hashchange'", app)
        self.assertIn("history.replaceState(null,'','#/overview')", app)
        self.assertNotIn("scheduleRefresh", app)
        self.assertNotIn("visibilitychange", app)
        self.assertIn('id="refresh-button"', page)
        self.assertNotIn('id="prediction-refresh"', page)
        self.assertIn("const refreshCoordinator=createRefreshCoordinator", app)
        self.assertIn("refreshCoordinator.run(performRefresh)", app)

    def test_system_and_us_market_pages_are_removed_from_local_navigation(self):
        page = (ROOT / "public/index.html").read_text()
        router = (ROOT / "public/dashboard/router.js").read_text()
        self.assertNotIn('data-nav="health"', page)
        self.assertNotIn('data-nav="us-market"', page)
        self.assertNotIn('data-view="health"', page)
        self.assertNotIn('data-view="data"', page)
        self.assertNotIn('data-view="readiness"', page)
        self.assertNotIn('data-view="us-market"', page)
        self.assertNotIn("'us-market':{title:", router)

    def test_batch_e_replay_is_explicitly_separate_from_live_metrics(self):
        page = (ROOT / "public/index.html").read_text()
        replay = (ROOT / "public/dashboard/replay_view.js").read_text()
        api = (ROOT / "api/batch_e_replay.py").read_text()
        app = (ROOT / "public/dashboard/app.js").read_text()
        self.assertIn('id="batch-e-replay"', page)
        self.assertIn("REPLAY_EVENT_TIME_ONLY", replay)
        self.assertIn("historical receipt-before-cutoff was not established", replay)
        self.assertIn("These results are excluded from LIVE metrics", replay)
        self.assertIn("group.fallback ? ' fallback'", replay)
        self.assertIn("loadBatchEReplay()", app)
        self.assertIn("def read_latest_replay", api)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for dashboard behavior checks")
    def test_us_market_api_coalesces_and_caches_provider_requests_per_symbol(self):
        import base64

        module = (ROOT / "public/dashboard/api.js").as_uri()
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
        self.assertIn('aria-label="Dark theme"', page)
        self.assertIn('class="theme-icon theme-icon-sun"', page)
        self.assertIn('class="theme-icon theme-icon-moon"', page)
        self.assertIn('class="theme-toggle-thumb" aria-hidden="true"', page)
        self.assertNotIn('id="theme-label"', page)
        self.assertIn('aria-label="Refresh dashboard"', page)
        self.assertIn('id="refresh-button" type="button" aria-label="Refresh dashboard"', page)
        self.assertIn('<path d="M20 7v5h-5"/>', page)
        self.assertIn('<path d="M4 17v-5h5"/>', page)
        self.assertIn("button.setAttribute('aria-busy',String(busy))", app)
        self.assertIn("toggle.setAttribute('aria-pressed',String(isDark))", app)
        self.assertIn(".button-secondary.refresh-button", styles)
        self.assertIn("border-radius: 50%", styles)
        self.assertIn(".refresh-button.is-refreshing svg", styles)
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

    def test_prediction_dashboard_separates_local_execution_from_live_eligibility(self) -> None:
        page=(ROOT/"public"/"index.html").read_text()
        app=(ROOT/"public"/"dashboard"/"app.js").read_text()

        self.assertIn("Predict always runs locally and saves every slot",page)
        self.assertIn("Auto · past dates use historical replay",page)
        self.assertIn("const localPredictionSelection=()=>",app)
        self.assertIn("canonical_submission_eligibility",app)
        self.assertIn("Execution error",app)
        self.assertIn("cause.textContent=slot.execution_error||slot.reason",app)
        self.assertIn("fallback ${slot.fallback_used==null?'unknown'",app)
        self.assertIn("Readiness assessed per slot",app)
        self.assertIn("input diagnostics per slot",app)
        self.assertIn("loading persisted Local inputs and running inference",app)
        self.assertIn("Local M1 read",app)


if __name__ == "__main__":
    unittest.main()
