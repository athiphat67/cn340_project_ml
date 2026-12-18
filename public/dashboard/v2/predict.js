// Predict page: pick a day and round, see all slots, run predictions.
import {
  el, getJson, postJson, fmtDate, fmtTime, fmtDateTime, today,
  roundLabel, taskLabel, downloadUrl,
} from './core.js';

const SYMBOLS = ['ADVANC', 'KBANK'];
const TASKS = ['task2', 'task3'];
const ROUNDS = ['both', 'morning', 'afternoon'];
const SVG_NS = 'http://www.w3.org/2000/svg';

export function addDays(date, count) {
  const [year, month, day] = date.split('-').map(Number);
  return new Date(Date.UTC(year, month - 1, day + count)).toISOString().slice(0, 10);
}

function isWeekend(date) {
  return [0, 6].includes(new Date(`${date}T00:00:00Z`).getUTCDay());
}

function latestWeekday(date) {
  let day = date;
  while (isWeekend(day)) day = addDays(day, -1);
  return day;
}

const slotKey = (round, task, symbol) => `${round}|${task}|${symbol}`;
const roundsFor = (round) => (round === 'both' ? ['morning', 'afternoon'] : [round]);

function plainText(value) {
  if (!value) return '';
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) return value.map(plainText).filter(Boolean).join('; ');
  return plainText(value.message || value.reason || value.text) || JSON.stringify(value);
}

// Same rule as workbench.attempt_rank: made after the round's event cutoff = complete data.
const COMPLETE_CLASSES = ['ROUND_AS_OF', 'LATE_ROUND_AS_OF', 'RETROSPECTIVE'];
function attemptQuality(slot, attempt) {
  const made = attempt.prediction_output_at || attempt.created_at;
  const late = Boolean(slot?.deadline_at && made && new Date(made) >= new Date(slot.deadline_at));
  const complete = COMPLETE_CLASSES.includes(attempt.temporal_classification);
  return `${complete ? 'complete data' : 'preliminary'}${late ? ', late' : ''}`;
}
function selectionOrigin(slot) {
  return slot?.current?.selected_by === 'user' ? 'Chosen by you' : 'Auto';
}

function currentAttempt(slot) {
  const id = slot?.current?.attempt_id;
  return slot?.attempts?.find((attempt) => attempt.attempt_id === id) || null;
}

function modelName(attempt) {
  if (typeof attempt.model === 'string') return attempt.model;
  return attempt.model?.actual_model || attempt.release_id || attempt.model?.release_id || 'Unknown model';
}

function attemptWarning(attempt) {
  return plainText(attempt.warning_text || attempt.output?.input_warning || attempt.input_warning);
}

// Every Task 3 prediction carries this code, so the grid does not flag it; the dialog still explains it.
function isRoutineWarning(attempt) {
  return plainText(attempt.output?.input_warning || attempt.input_warning).startsWith('authorized_incomplete_inputs');
}

// Returns {main, sub, tone} for a prediction, or null when there is none.
function predictionView(task, attempt) {
  if (!attempt?.output) return null;
  const output = attempt.output;
  if (task === 'task2') {
    const up = String(output.label || '').toLowerCase() === 'up';
    const prob = Number(output.probability_up);
    return {
      main: up ? '▲ Up' : '▼ Not up', tone: up ? 'up' : 'down',
      sub: Number.isFinite(prob) ? `P(Up) ${prob.toFixed(2)}` : '',
    };
  }
  const close = Number(output.predicted_close);
  return { main: Number.isFinite(close) ? `${close.toFixed(2)} THB` : '—', sub: '', tone: '' };
}

function svgNode(tag, attrs, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

function buildChart(candles) {
  const points = candles
    .map((c) => ({ t: Date.parse(c.timestamp), v: Number(c.close) }))
    .filter((p) => Number.isFinite(p.t) && Number.isFinite(p.v));
  if (!points.length) return el('p', { class: 'empty', text: 'No price data for this day' });
  const W = 640, H = 180, LEFT = 52, RIGHT = 8, TOP = 8, BOTTOM = 24;
  const t0 = points[0].t, t1 = points[points.length - 1].t;
  let lo = Math.min(...points.map((p) => p.v)), hi = Math.max(...points.map((p) => p.v));
  if (hi === lo) { hi += 0.5; lo -= 0.5; }
  const x = (t) => LEFT + (t1 === t0 ? 0 : ((t - t0) / (t1 - t0)) * (W - LEFT - RIGHT));
  const y = (v) => TOP + ((hi - v) / (hi - lo)) * (H - TOP - BOTTOM);
  const path = points.map((p, i) => {
    const jump = i > 0 && p.t - points[i - 1].t > 15 * 60000; // break the line across lunch
    return `${i === 0 || jump ? 'M' : 'L'}${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`;
  }).join('');
  const chart = svgNode('svg', {
    viewBox: `0 0 ${W} ${H}`, class: 'chart', role: 'img',
    'aria-label': `Closing price from ${fmtTime(new Date(t0).toISOString())} to ${fmtTime(new Date(t1).toISOString())}`,
  });
  chart.append(
    svgNode('line', { class: 'chart-grid', x1: LEFT, x2: W - RIGHT, y1: y(hi), y2: y(hi) }),
    svgNode('line', { class: 'chart-grid', x1: LEFT, x2: W - RIGHT, y1: y(lo), y2: y(lo) }),
    svgNode('path', { class: 'chart-line', d: path }),
    svgNode('text', { x: LEFT - 6, y: y(hi) + 4, 'text-anchor': 'end' }, hi.toFixed(2)),
    svgNode('text', { x: LEFT - 6, y: y(lo) + 4, 'text-anchor': 'end' }, lo.toFixed(2)),
    svgNode('text', { x: LEFT, y: H - 6, 'text-anchor': 'start' }, fmtTime(new Date(t0).toISOString())),
    svgNode('text', { x: W - RIGHT, y: H - 6, 'text-anchor': 'end' }, fmtTime(new Date(t1).toISOString())),
  );
  return chart;
}

export function mount(root, ctx) {
  const state = { date: latestWeekday(today()), round: 'both' };
  const data = { slots: new Map(), readiness: new Map(), checking: false, running: false, runDate: null, elapsed: 0,
    run: null, notice: null, freshness: 'Checking price refresh…', log: [], logSeq: 0 };
  const dialogState = { key: null, candles: null, selected: null, token: 0 };
  let alive = true;
  let runTimer = null;
  let logTimer = null;
  const LOG_KEEP = 200;
  async function pollActivity() {
    try {
      const feed = await getJson(`/api/workbench/activity?since=${data.logSeq}`);
      if (!alive) return;
      if (feed.last < data.logSeq) data.log = []; // the server restarted
      data.logSeq = feed.last;
      if (feed.lines.length) {
        data.log = data.log.concat(feed.lines).slice(-LOG_KEEP);
        renderLog();
      }
    } catch (_) { /* the log is a convenience; predictions do not depend on it */ }
  }
  const stale = (snap) => !alive || snap.date !== state.date || snap.round !== state.round;
  const modeFor = (date) => (date < today() ? 'HISTORICAL_REPLAY' : 'PREVIEW');
  const readinessFor = (round, task, symbol) => data.readiness.get(slotKey(round, task, symbol));
  // data loading
  async function loadCandidates(snap) {
    try {
      const url = `/api/workbench/candidates?date=${snap.date}&round=${snap.round}`;
      const body = await getJson(url);
      if (stale(snap)) return;
      data.slots = new Map(body.slots.map((s) => [slotKey(s.round, s.task, s.symbol), s]));
      data.notice = null;
    } catch (error) {
      if (!stale(snap)) data.notice = { error: true, text: `Could not load predictions: ${error.message}` };
    }
    if (!stale(snap)) render();
  }
  async function checkReadiness(snap) {
    try {
      const body = await postJson('/api/workbench/preview', {
        date: snap.date, round: snap.round, mode: modeFor(snap.date),
        input_policy: 'ROUND_AS_OF', check_only: true,
      });
      if (stale(snap)) return;
      data.readiness = new Map(body.slots.map((s) => [slotKey(s.round, s.task, s.symbol), s]));
    } catch (error) {
      if (stale(snap)) return;
      data.notice = { error: true, text: `Could not check data: ${error.message}` };
    }
    data.checking = false;
    render();
  }
  async function refresh() {
    const snap = { ...state };
    data.slots = new Map();
    data.readiness = new Map();
    data.checking = true;
    render();
    await loadCandidates(snap);
    checkReadiness(snap);
  }
  async function pollFreshness() {
    try {
      const status = await getJson('/api/workbench/backfill-status');
      if (!alive) return;
      const finished = status.finished_at || status.started_at;
      if (!status.enabled) data.freshness = 'Automatic refresh is off';
      else if (status.state === 'RUNNING') data.freshness = 'Refreshing prices…';
      else if (finished) data.freshness = `Prices refreshed ${fmtTime(finished)}${status.state === 'PASS' ? '' : ' (some parts failed)'}`;
      else data.freshness = 'Prices not refreshed yet';
    } catch (_) {
      if (!alive) return;
      data.freshness = 'Price refresh status unavailable';
    }
    renderFreshness();
  }
  // actions
  function setState(change) {
    Object.assign(state, change);
    data.notice = null;
    refresh();
  }
  function summarizeRun(result, date) {
    const slots = result.slots || [];
    const passed = slots.filter((s) => s.inference === 'PASS').length;
    const problems = slots.filter((s) => s.save_status === 'FAILED').map((s) => s.save_error).filter(Boolean);
    if (result.save_status === 'FAILED' && result.save_error) problems.push(result.save_error);
    if (result.auto_select_error) problems.push(result.auto_select_error);
    const saved = problems.length ? 'predicted, with problems' : 'predicted and saved';
    return { date, text: `${fmtDate(date)}: ${passed} of ${slots.length} ${saved}`, problems: problems.map(plainText), error: problems.length > 0 };
  }
  async function runPredictions() {
    if (data.running) return;
    const snap = { ...state };
    data.running = true;
    data.runDate = snap.date;
    data.elapsed = 0;
    data.run = null;
    runTimer = setInterval(() => { data.elapsed += 1; renderRun(); }, 1000);
    logTimer = setInterval(pollActivity, 700);
    logBox.open = true;
    render();
    try {
      const result = await postJson('/api/workbench/preview', {
        date: snap.date, round: snap.round, mode: modeFor(snap.date),
        input_policy: 'ROUND_AS_OF', auto_select: true,
      });
      data.run = summarizeRun(result, snap.date);
    } catch (error) {
      data.run = { date: snap.date, text: `${fmtDate(snap.date)}: predictions failed`, problems: [error.message], error: true };
    }
    clearInterval(runTimer);
    clearInterval(logTimer);
    data.running = false;
    if (!alive) return;
    await pollActivity();
    render();
    if (!stale(snap)) loadCandidates(snap);
  }
  async function exportCsv() {
    const date = state.date;
    try {
      await downloadUrl(`/api/workbench/export?format=csv&date=${date}`, `cn340-predictions-${date}.csv`);
    } catch (error) {
      data.notice = { error: true, text: `Export failed: ${error.message}` };
      renderRun();
    }
  }
  function useAttempt(slot, attemptId) {
    return changeCandidate(slot, { attempt_id: attemptId, expected_revision: slot.current?.revision_no || 0, confirm: true });
  }
  function useAutomatic(slot) {
    return changeCandidate(slot, { automatic: true });
  }
  async function changeCandidate(slot, change) {
    const snap = { ...state };
    let failure = null;
    try {
      await postJson('/api/workbench/candidates', {
        date: snap.date, round: slot.round, task: slot.task, symbol: slot.symbol, ...change,
      });
    } catch (error) {
      failure = { error: true, text: `Could not change prediction: ${error.message}` };
    }
    await loadCandidates(snap);
    if (!failure) {
      dialogState.selected = data.slots.get(dialogState.key)?.current?.attempt_id || null;
      renderDialog();
      return;
    }
    dialog.close(); // the page notice would be hidden behind the dialog
    data.notice = failure;
    renderRun();
  }
  // slot cells
  function readinessView(round, task, symbol) {
    if (isWeekend(state.date)) return { text: 'Market closed', note: 'Weekend: pick a trading day', tone: 'muted' };
    const info = readinessFor(round, task, symbol);
    if (!info) return { text: data.checking ? 'Checking data…' : 'Not checked', note: '', tone: 'muted' };
    const open = info.session_in_progress ? 'Session still open: uses data up to now' : '';
    if (info.readiness === 'BLOCKED') {
      return { text: 'Not enough data', note: [plainText(info.reason_text) || plainText(info.warning), open].filter(Boolean).join('. '), tone: 'bad' };
    }
    const warning = plainText(info.warning_text || info.warning);
    return { text: warning ? 'Ready, with a warning' : 'Ready', note: [warning, open].filter(Boolean).join('. '), tone: warning ? 'warn' : 'good' };
  }
  function slotContent(round, task, symbol) {
    const attempt = currentAttempt(data.slots.get(slotKey(round, task, symbol)));
    const view = predictionView(task, attempt);
    if (!view) {
      const status = readinessView(round, task, symbol);
      return { main: status.text, sub: '', note: status.note, tone: `state-${status.tone}`, small: true };
    }
    const slot = data.slots.get(slotKey(round, task, symbol));
    const when = fmtTime(attempt.prediction_output_at || attempt.created_at);
    const origin = `${selectionOrigin(slot)} · ${attemptQuality(slot, attempt)} · ${when}`;
    const warning = isRoutineWarning(attempt) ? '' : attemptWarning(attempt);
    return { ...view, note: warning ? `${warning} · ${origin}` : origin, small: false, warn: Boolean(warning) };
  }
  function slotButton(round, task, symbol) {
    const content = slotContent(round, task, symbol);
    return el('button', {
      type: 'button', class: `slot${content.warn ? ' slot-warn' : ''}`,
      'aria-label': `${roundLabel(round)} ${taskLabel(task)} ${symbol}: ${content.main} ${content.sub}`.trim(),
      onclick: () => openDialog(slotKey(round, task, symbol)),
    },
    el('span', { class: 'slot-kind', text: taskLabel(task) }),
    el('span', { class: 'slot-value' },
      el('span', { class: `slot-main ${content.tone || ''}${content.small ? ' slot-main-small' : ''}`, text: content.main }),
      content.sub ? el('span', { class: 'slot-sub', text: content.sub }) : null),
    el('span', { class: 'slot-note', title: content.note, text: content.note }));
  }
  function roundSection(round) {
    return el('section', { class: 'round-group', 'aria-label': roundLabel(round) },
      el('h2', { text: roundLabel(round) }),
      el('div', { class: 'symbol-grid' }, SYMBOLS.map((symbol) =>
        el('div', { class: 'symbol-col' },
          el('h3', { text: symbol }),
          el('div', { class: 'slot-pair' }, TASKS.map((task) => slotButton(round, task, symbol)))))));
  }
  // dialog
  const dialog = el('dialog', { class: 'slot-dialog', 'aria-labelledby': 'slot-title' });
  dialog.addEventListener('close', () => { dialogState.key = null; dialogState.token += 1; });
  async function openDialog(key) {
    const symbol = key.split('|')[2];
    Object.assign(dialogState, { key, candles: null, token: dialogState.token + 1 });
    dialogState.selected = data.slots.get(key)?.current?.attempt_id || null;
    renderDialog();
    if (!dialog.open) dialog.showModal();
    const token = dialogState.token;
    try {
      const url = `/api/candles?symbol=${symbol}&interval=1m&date=${state.date}&limit=500`;
      const body = await getJson(url);
      if (token === dialogState.token) dialogState.candles = body.candles || [];
    } catch (_) {
      if (token === dialogState.token) dialogState.candles = [];
    }
    if (token === dialogState.token) renderDialog();
  }
  function attemptList(slot) {
    if (!slot || slot.attempts.length < 2) return null;
    const current = slot.current?.attempt_id;
    const rows = slot.attempts.map((attempt) => {
      const view = predictionView(slot.task, attempt);
      const label = `${fmtDateTime(attempt.prediction_output_at || attempt.created_at)} · ${attemptQuality(slot, attempt)} · ${view ? `${view.main} ${view.sub}`.trim() : 'No output'} · ${modelName(attempt)}${attempt.attempt_id === current ? ` (in use, ${selectionOrigin(slot).toLowerCase()})` : ''}`;
      return el('label', { class: 'attempt' },
        el('input', {
          type: 'radio', name: 'attempt', value: attempt.attempt_id,
          checked: attempt.attempt_id === dialogState.selected,
          onchange: () => { dialogState.selected = attempt.attempt_id; renderDialog(); },
        }), el('span', { text: label }));
    });
    const useButton = el('button', {
      type: 'button', class: 'btn', text: 'Use this prediction',
      disabled: !dialogState.selected || dialogState.selected === current,
      onclick: () => useAttempt(slot, dialogState.selected),
    });
    const autoButton = slot.current?.selected_by === 'user' ? el('button', {
      type: 'button', class: 'btn', text: 'Back to automatic',
      title: 'Use the best prediction made before the deadline: complete data first, then the newest',
      onclick: () => useAutomatic(slot),
    }) : null;
    return el('fieldset', { class: 'attempts' }, el('legend', { text: 'Attempts' }), rows,
      el('div', { class: 'attempt-actions' }, useButton, autoButton));
  }
  function renderDialog() {
    if (!dialogState.key) return;
    const [round, task, symbol] = dialogState.key.split('|');
    const slot = data.slots.get(dialogState.key);
    const attempt = currentAttempt(slot);
    const view = predictionView(task, attempt);
    const info = readinessFor(round, task, symbol);
    const latest = info?.input_diagnostics?.find((d) => d.symbol === symbol)?.latest_event;
    const readiness = readinessView(round, task, symbol);
    const warning = attempt ? attemptWarning(attempt) : readiness.note;
    const rows = [
      ['Model', attempt ? modelName(attempt) : 'No prediction yet'],
      ['Predicted at', attempt ? fmtDateTime(attempt.prediction_output_at || attempt.created_at) : '—'],
      ['Data up to', latest ? fmtDateTime(latest) : data.checking ? 'Checking data…' : 'Not available'],
    ];
    dialog.replaceChildren(...[
      el('h2', { id: 'slot-title', text: `${roundLabel(round)} · ${taskLabel(task)} · ${symbol} · ${fmtDate(state.date)}` }),
      el('p', { class: 'slot-value' },
        el('span', { class: `slot-main ${view ? view.tone : `state-${readiness.tone}`}`, text: view ? view.main : readiness.text }),
        view?.sub ? el('span', { class: 'slot-sub', text: view.sub }) : null),
      warning ? el('p', { class: 'notice', text: warning }) : null,
      el('dl', { class: 'facts' }, rows.flatMap(([k, v]) => [el('dt', { text: k }), el('dd', { text: v })])),
      dialogState.candles === null ? el('p', { class: 'muted', text: 'Loading prices…' }) : buildChart(dialogState.candles),
      attemptList(slot),
      el('div', { class: 'dialog-actions' },
        el('button', { type: 'button', class: 'btn', text: 'Close', onclick: () => dialog.close() })),
    ].filter(Boolean));
  }
  // page shell
  const dateInput = el('input', {
    type: 'date', 'aria-label': 'Date', value: state.date, max: today(),
    onchange: (event) => {
      const value = event.target.value;
      if (value && value <= today()) setState({ date: value });
      else event.target.value = state.date;
    },
  });
  const prevButton = el('button', { type: 'button', class: 'btn', 'aria-label': 'Previous day', text: '‹',
    onclick: () => setState({ date: addDays(state.date, -1) }) });
  const nextButton = el('button', { type: 'button', class: 'btn', 'aria-label': 'Next day', text: '›',
    onclick: () => setState({ date: addDays(state.date, 1) }) });
  const roundButtons = ROUNDS.map((round) => el('button', {
    type: 'button', text: round === 'both' ? 'Both' : roundLabel(round), onclick: () => setState({ round }) }));
  const predictButton = el('button', { type: 'button', class: 'btn btn-primary', onclick: runPredictions });
  const exportButton = el('button', { type: 'button', class: 'btn', text: 'Export CSV', onclick: exportCsv });
  const freshnessLine = el('p', { class: 'muted' });
  const runLine = el('div', { role: 'status', 'aria-live': 'polite' });
  const gridHost = el('div', { class: 'predict-grid' });
  const logLines = el('div', { class: 'term', role: 'log', 'aria-live': 'polite', 'aria-label': 'System log' });
  const logBox = el('details', { class: 'activity' }, el('summary', { text: 'System log' }), logLines);
  logBox.open = true; // open by default so the log is easy to find
  function renderLog() {
    const nearBottom = logLines.scrollHeight - logLines.scrollTop - logLines.clientHeight < 40;
    logLines.replaceChildren(...(data.log.length ? data.log.map((line) => el('div', { class: `term-line term-${line.level}` },
      el('span', { class: 'term-time', text: line.at }),
      el('span', { class: 'term-src', text: line.source }),
      el('span', { text: line.text }))) : [el('div', { class: 'term-line term-info', text: 'No activity yet. Press Predict to see each step here.' })]));
    if (nearBottom || data.running) logLines.scrollTop = logLines.scrollHeight;
  }
  function renderFreshness() { freshnessLine.textContent = data.freshness; }
  function renderRun() {
    predictButton.textContent = data.running ? 'Predicting…' : 'Predict';
    predictButton.disabled = data.running;
    const lines = [];
    if (data.running) lines.push(el('p', { class: 'notice', text: `Running predictions for ${fmtDate(data.runDate)}: ${data.elapsed} s. This can take up to two minutes.` }));
    if (data.run && !data.running) {
      lines.push(el('p', { class: `notice${data.run.error ? ' notice-error' : ''}`, text: data.run.text }));
      data.run.problems.forEach((text) => lines.push(el('p', { class: 'notice notice-error', text })));
    }
    if (data.notice) lines.push(el('p', { class: `notice${data.notice.error ? ' notice-error' : ''}`, text: data.notice.text }));
    runLine.replaceChildren(...lines);
  }
  function render() {
    dateInput.value = state.date;
    nextButton.disabled = state.date >= today();
    roundButtons.forEach((button, i) => button.setAttribute('aria-pressed', String(ROUNDS[i] === state.round)));
    gridHost.replaceChildren(...roundsFor(state.round).map(roundSection));
    renderRun();
    renderFreshness();
  }
  root.replaceChildren(
    el('div', { class: 'page-head' }, el('h1', { text: 'Predictions' })),
    el('div', { class: 'controls' }, prevButton, dateInput, nextButton,
      el('div', { class: 'segmented', role: 'group', 'aria-label': 'Round' }, roundButtons),
      predictButton, exportButton),
    freshnessLine, runLine, logBox, gridHost, dialog);
  renderLog();
  refresh();
  pollFreshness();
  pollActivity();
  const pollTimer = setInterval(() => { pollFreshness(); if (!data.running) pollActivity(); }, 60000);
  return function cleanup() {
    alive = false;
    clearInterval(pollTimer);
    clearInterval(runTimer);
    clearInterval(logTimer);
    if (dialog.open) dialog.close();
  };
}
