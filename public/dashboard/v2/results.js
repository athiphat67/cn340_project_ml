import { el, getJson, postJson, fmtDate, today, roundLabel, taskLabel, downloadUrl } from './core.js';

const REASONS = {
  actual_not_available: 'Waiting for actual',
  reference_or_coverage_missing: 'Reference price missing',
  official_finality_pending: 'Waiting for final price',
  prediction_release_or_snapshot_missing: 'Prediction record incomplete',
  candidate_not_selected: 'No prediction',
  target_not_finished: 'Session not finished',
};
const CLOSE_MINUTES = 16 * 60 + 45;

function shiftDays(day, delta) {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + delta);
  return date.toISOString().slice(0, 10);
}

function bangkokMinutes() {
  const parts = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Bangkok', hour: '2-digit', minute: '2-digit', hour12: false }).formatToParts(new Date());
  const get = (type) => Number(parts.find((part) => part.type === type).value) % 24;
  return get('hour') * 60 + get('minute');
}

function isSessionClosed(day) {
  const now = today();
  return day < now || (day === now && bangkokMinutes() >= CLOSE_MINUTES);
}

const number = (value, digits = 2) => (typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : '—');
const percent = (value) => (typeof value === 'number' ? `${(value * 100).toFixed(1)}%` : '—');

function stat(label, value, note) {
  return el('div', { class: 'stat' },
    el('div', { class: 'stat-label', text: label }),
    el('div', { class: 'stat-value', text: value }),
    note ? el('div', { class: 'stat-note', text: note }) : null);
}

function scoreCard(title, stats, scores) {
  const size = scores?.sample_size ?? 0;
  const small = scores?.metric_status === 'SMALL_SAMPLE'
    ? el('p', { class: 'muted', text: `Only ${size} scored ${size === 1 ? 'result' : 'results'}; too few to judge the model.` })
    : null;
  return el('section', { class: 'card' }, el('h2', { text: title }), el('div', { class: 'stat-grid' }, ...stats), small, leftOutNote(scores));
}

const baselineNote = (comparison) => `${comparison?.name || 'Baseline'}, n = ${comparison?.paired_n ?? 0}`;

// Model and baseline are compared on the same results: those that have a baseline.
function pairedScores(scores) {
  const comparison = scores?.comparison;
  return comparison?.paired_n ? { ...comparison.model, sample_size: comparison.paired_n } : scores;
}

function leftOutNote(scores) {
  const missing = (scores?.sample_size ?? 0) - (scores?.comparison?.paired_n ?? 0);
  return missing > 0 ? el('p', { class: 'muted', text: `${missing} scored results have no baseline and are left out of these figures.` }) : null;
}

function directionCard(scores) {
  const comparison = scores?.comparison;
  const model = pairedScores(scores);
  const n = `n = ${model?.sample_size ?? 0}`;
  return scoreCard('Direction', [
    stat('Accuracy', percent(model?.accuracy), n),
    stat('Baseline accuracy', percent(comparison?.baseline?.accuracy), baselineNote(comparison)),
    stat('Balanced accuracy', percent(model?.balanced_accuracy), n),
  ], scores);
}

function priceCard(scores) {
  const comparison = scores?.comparison;
  const model = pairedScores(scores);
  const n = `n = ${model?.sample_size ?? 0}`;
  return scoreCard('Close price', [
    stat('MAE, THB', number(model?.mae), n),
    stat('RMSE, THB', number(model?.rmse), n),
    stat('Baseline MAE', number(comparison?.baseline?.mae), baselineNote(comparison)),
    stat('Baseline RMSE', number(comparison?.baseline?.rmse), baselineNote(comparison)),
  ], scores);
}

// Newest day first; "morning" sorts after "afternoon" alphabetically, so rounds are compared in reverse.
function sortSlots(slots) {
  return [...slots].sort((a, b) =>
    b.trade_date.localeCompare(a.trade_date) || b.round.localeCompare(a.round) ||
    a.symbol.localeCompare(b.symbol) || a.task.localeCompare(b.task));
}

function predictionText(slot) {
  if (slot.prediction == null) return '—';
  if (slot.task === 'task2') {
    return slot.probability_up == null ? String(slot.prediction) : `${slot.prediction} · P(Up) ${number(slot.probability_up)}`;
  }
  return `${number(slot.prediction)} THB`;
}

function actualText(slot) {
  if (slot.actual == null) return '—';
  return slot.task === 'task3' ? `${number(slot.actual)} THB` : String(slot.actual);
}

function resultTag(slot) {
  if (slot.status === 'scored' && slot.task === 'task2') {
    return el('span', { class: `tag ${slot.correct ? 'tag-good' : 'tag-bad'}`, text: slot.correct ? 'Correct' : 'Wrong' });
  }
  if (slot.status === 'scored') return el('span', { class: 'tag', text: `Off by ${number(slot.absolute_error)}` });
  return el('span', { class: 'tag tag-muted', text: REASONS[slot.reason] || slot.reason || slot.status });
}

function slotRow(slot) {
  return el('tr', {},
    el('td', { text: fmtDate(slot.trade_date) }),
    el('td', { text: roundLabel(slot.round) }),
    el('td', { text: slot.symbol }),
    el('td', { text: taskLabel(slot.task) }),
    el('td', { text: predictionText(slot) }),
    el('td', { text: actualText(slot) }),
    el('td', {}, resultTag(slot), slot.replay ? el('span', { class: 'tag tag-muted', text: 'Replay' }) : null));
}

function resultsTable(slots) {
  const shown = sortSlots(slots.filter((slot) => slot.status !== 'unselected'));
  const omitted = slots.length - shown.length;
  if (!shown.length) return el('div', { class: 'empty', text: 'No predictions in this date range.' });
  const head = ['Date', 'Round', 'Symbol', 'Task', 'Prediction', 'Actual', 'Result'];
  return el('div', {},
    el('div', { class: 'table-wrap' }, el('table', { class: 'table' },
      el('thead', {}, el('tr', {}, ...head.map((name) => el('th', { text: name })))),
      el('tbody', {}, ...shown.map(slotRow)))),
    omitted ? el('p', { class: 'muted', text: `${omitted} slots without a prediction are not shown.` }) : null);
}

function datesNeedingActuals(slots) {
  const days = new Set();
  for (const slot of slots) {
    const selected = slot.status !== 'unselected';
    if (selected && (slot.actual == null || slot.actual_finality === 'provisional') && isSessionClosed(slot.trade_date)) {
      days.add(slot.trade_date);
    }
  }
  return [...days].sort();
}

export function mount(root, ctx) {
  const state = { from: shiftDays(today(), -30), to: today(), symbol: 'All', data: null, error: null, loading: true, progress: '' };
  const autoCollected = new Set();
  let requestId = 0;
  let alive = true;

  async function load() {
    const mine = ++requestId;
    state.loading = true;
    state.error = null;
    render();
    try {
      const data = await getJson(`/api/workbench/evaluations?from=${state.from}&to=${state.to}`);
      if (!alive || mine !== requestId) return;
      state.data = data.dashboard;
    } catch (error) {
      if (!alive || mine !== requestId) return;
      state.error = error.message;
    }
    state.loading = false;
    render();
    collectActuals(false);
  }

  async function collectActuals(manual) {
    const slots = state.data?.slots || [];
    const days = datesNeedingActuals(slots).filter((day) => manual || !autoCollected.has(day));
    if (!days.length) {
      if (manual) { state.progress = 'No closed days are waiting for actuals.'; render(); }
      return;
    }
    days.forEach((day) => autoCollected.add(day));
    try {
      for (const [index, day] of days.entries()) {
        state.progress = `Collecting actuals ${index + 1} of ${days.length} (${fmtDate(day)})...`;
        render();
        await postJson('/api/workbench/evaluations/resolve', { date: day, round: 'both', refresh_bars: false });
        if (!alive) return;
      }
      state.progress = 'Actuals collected.';
    } catch (error) {
      state.progress = `Could not collect actuals: ${error.message}`;
    }
    if (alive) { await load(); }
  }

  async function exportXlsx() {
    try {
      await downloadUrl(`/api/workbench/metrics-export.xlsx?through=${state.to}`, `cn340-metrics-through-${state.to}.xlsx`);
    } catch (error) {
      state.progress = `Export failed: ${error.message}`;
      render();
    }
  }

  function dateInput(key) {
    return el('input', { type: 'date', value: state[key], max: today(), 'aria-label': key === 'from' ? 'From date' : 'To date',
      onchange: (event) => { if (event.target.value) { state[key] = event.target.value; state.progress = ''; load(); } } });
  }

  function symbolFilter() {
    const buttons = ['All', 'ADVANC', 'KBANK'].map((name) => el('button', { class: 'btn', type: 'button', text: name,
      'aria-pressed': String(state.symbol === name), onclick: () => { state.symbol = name; render(); } }));
    return el('div', { class: 'segmented', role: 'group', 'aria-label': 'Symbol' }, ...buttons);
  }

  function body() {
    if (state.error) return el('div', { class: 'notice notice-error', text: `Could not load results: ${state.error}` });
    if (!state.data) return el('div', { class: 'empty', text: 'Loading results...' });
    const scores = state.symbol === 'All' ? state.data.overview : state.data.symbols?.[state.symbol];
    const slots = (state.data.slots || []).filter((slot) => state.symbol === 'All' || slot.symbol === state.symbol);
    return el('div', { class: 'results-body' },
      el('div', { class: 'score-grid' }, directionCard(scores?.task2), priceCard(scores?.task3)),
      resultsTable(slots));
  }

  function render() {
    root.replaceChildren(...[
      el('div', { class: 'page-head' }, el('h1', { text: 'Results' }),
        el('div', { class: 'controls' }, dateInput('from'), dateInput('to'), symbolFilter(),
          el('button', { class: 'btn', type: 'button', text: 'Collect actuals', onclick: () => collectActuals(true) }),
          el('button', { class: 'btn btn-primary', type: 'button', text: 'Export XLSX', onclick: exportXlsx }))),
      state.progress ? el('p', { class: 'muted', text: state.progress }) : null,
      state.loading && state.data ? el('p', { class: 'muted', text: 'Refreshing...' }) : null,
      body(),
    ].filter(Boolean));
  }

  load();
  return () => { alive = false; requestId += 1; root.replaceChildren(); };
}
