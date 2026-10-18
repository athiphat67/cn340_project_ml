import { text, num, sourceThai, predictionSourceThai, taskThai, horizonThai, predictionStatusThai, predictionStatusClass, qualityThai, predictionDetailKey } from './format.js';
import { symbolIdentity } from './symbol_identity.js';

const HORIZONS = ['intraday', 'next_day'];
const TASK_ORDER = { task1: 1, task2: 2, task3: 3 };

function predictionOutcomeClass(task, label){
  const outcome = String(label || '').trim().toLowerCase().replace(/[_-]+/g, ' ').replace(/\s+/g, ' ');
  if (task === 'task1' && outcome === 'even' || task === 'task2' && outcome === 'up') return 'outcome-positive';
  if (task === 'task1' && outcome === 'odd' || task === 'task2' && outcome === 'not up') return 'outcome-negative';
  return 'outcome-neutral';
}

function issueDateKey(row){
  const issuedAt = new Date(row.issued_at || '');
  if (!Number.isFinite(issuedAt.getTime())) return 'unknown';
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Bangkok', year: 'numeric', month: '2-digit', day: '2-digit',
  }).formatToParts(issuedAt);
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

function groupPredictionHistoryBySymbolDate(records, sort='desc'){
  const groups = new Map();
  for (const row of records) {
    const symbol = row.symbol || 'Unknown symbol';
    const date = issueDateKey(row);
    const key = `${symbol}\u0000${date}`;
    if (!groups.has(key)) {
      const tasks = new Map(Object.keys(TASK_ORDER).map(task => [task, { task, intraday: [], next_day: [] }]));
      groups.set(key, { symbol, date, attempts: 0, tasks, otherHorizon: [] });
    }
    const group = groups.get(key);
    group.attempts += 1;
    const task = row.task || 'unknown';
    const horizon = row.prediction_type || row.prediction_horizon;
    if (!HORIZONS.includes(horizon)) {
      group.otherHorizon.push(row);
      continue;
    }
    if (!group.tasks.has(task)) group.tasks.set(task, { task, intraday: [], next_day: [] });
    const taskGroup = group.tasks.get(task);
    taskGroup[horizon].push(row);
  }

  return [...groups.values()]
    .sort((left, right) => {
      if (left.date === 'unknown' && right.date !== 'unknown') return 1;
      if (right.date === 'unknown' && left.date !== 'unknown') return -1;
      const dateDelta = left.date.localeCompare(right.date);
      return (sort === 'asc' ? dateDelta : -dateDelta) || left.symbol.localeCompare(right.symbol);
    })
    .map(group => ({
      ...group,
      tasks: [...group.tasks.values()].sort((left, right) => {
        const leftRank = TASK_ORDER[left.task] || 99;
        const rightRank = TASK_ORDER[right.task] || 99;
        return leftRank - rightRank || left.task.localeCompare(right.task);
      }),
    }));
}

function groupPredictionHistoryByDate(records, sort='desc'){
  const dates = new Map();
  for (const group of groupPredictionHistoryBySymbolDate(records, sort)) {
    if (!dates.has(group.date)) dates.set(group.date, { date: group.date, attempts: 0, symbols: [] });
    const date = dates.get(group.date);
    date.attempts += group.attempts;
    date.symbols.push(group);
  }
  return [...dates.values()].sort((left, right) => {
    if (left.date === 'unknown' && right.date !== 'unknown') return 1;
    if (right.date === 'unknown' && left.date !== 'unknown') return -1;
    const delta = left.date.localeCompare(right.date);
    return sort === 'asc' ? delta : -delta;
  });
}

function issueDateLabel(date){
  if (date === 'unknown') return 'Unknown issue date';
  return new Intl.DateTimeFormat(undefined, {
    timeZone: 'Asia/Bangkok', day: 'numeric', month: 'short', year: 'numeric',
  }).format(new Date(`${date}T12:00:00+07:00`));
}

function createDisclosure(row, openDetails){
  const recordKey = predictionDetailKey(row);
  const detail = document.createElement('details');
  detail.className = 'history-detail matrix-attempt-details';
  detail.dataset.detailKey = recordKey;
  detail.open = openDetails.has(recordKey);
  const summary = document.createElement('summary');
  summary.textContent = 'Details';
  summary.dataset.focusKey = recordKey;
  detail.append(summary);

  const audit = row.prediction_audit || {};
  const auditEntries = [
    ['Source', sourceThai(row.source)],
    ['Result type', predictionSourceThai(row.prediction_source)],
    ['Input quality', qualityThai(row.input_quality)],
    ['Model version', row.model_version],
    ['Run ID', row.input_quality_details?.run_id],
    ['Input cutoff', text(row.feature_cutoff_at, true)],
    ['Origin date', row.origin_trade_date],
    ['Target date', row.target_trade_date],
    ['Deadline', text(row.deadline_at, true)],
    ['Saved at', text(row.created_at, true)],
    ['Saved before deadline', row.persisted_before_deadline === true ? 'Yes' : row.persisted_before_deadline === false ? 'No' : 'Unknown'],
    ['Evaluation eligibility', row.real_model_accuracy_eligible ? 'Eligible' : 'Ineligible'],
    ['Audit status', audit.quality_status],
    ['Fallback used', audit.fallback_used == null ? 'Unknown' : audit.fallback_used ? 'Yes' : 'No'],
    ['Fallback reason', audit.fallback_reason || row.input_quality_details?.reason],
    ['Error', row.error_message],
  ];
  const list = document.createElement('dl');
  for (const [label, value] of auditEntries) {
    const term = document.createElement('dt');
    term.textContent = label;
    const description = document.createElement('dd');
    description.textContent = value || 'Unknown';
    list.append(term, description);
  }
  detail.append(list);
  return detail;
}

function renderMatrixAttempt(row, openDetails){
  const attempt = document.createElement('article');
  attempt.className = 'matrix-attempt';

  const head = document.createElement('div');
  head.className = 'matrix-attempt-head';
  const value = document.createElement('strong');
  value.className = 'matrix-attempt-value';
  value.textContent = row.prediction_label ?? (row.prediction_value == null ? 'No output' : `${num(row.prediction_value)} THB`);
  const kind = document.createElement('span');
  kind.className = `status-pill ${row.display_kind === 'REAL_MODEL' ? 'status-good' : row.display_kind === 'FALLBACK' ? 'status-warn' : 'status-neutral'}`;
  kind.textContent = row.display_kind === 'REAL_MODEL' ? 'Model' : row.display_kind === 'BASELINE' ? 'Baseline' : row.display_kind === 'FALLBACK' ? 'Fallback' : row.display_kind || 'Unknown';
  head.append(value, kind);

  const status = document.createElement('span');
  status.className = `status-pill ${predictionStatusClass(row.status)}`;
  status.textContent = predictionStatusThai(row.status);

  const meta = document.createElement('div');
  meta.className = 'matrix-attempt-meta';
  const issued = document.createElement('span');
  issued.textContent = text(row.issued_at, true);
  const model = document.createElement('span');
  model.className = 'matrix-attempt-model';
  model.textContent = row.model_version || 'Model version unknown';
  meta.append(issued, model);

  const pieces = [head, status, meta];
  const audit = row.prediction_audit || {};
  const statusDetail = row.status === 'FAILED' ? (row.error_message || 'The model run failed.')
    : row.status === 'BLOCKED' ? (audit.fallback_reason || row.error_message || 'Output was blocked.')
      : row.status === 'LATE' ? 'Saved after the scheduled deadline.'
        : row.status === 'PREDICTED_DEGRADED' ? `Input quality: ${qualityThai(row.input_quality)}.`
          : row.real_model_accuracy_eligible === false ? 'Excluded from real-model metrics.' : '';
  if (statusDetail) {
    const note = document.createElement('small');
    note.className = 'status-detail';
    note.textContent = statusDetail;
    pieces.push(note);
  }
  pieces.push(createDisclosure(row, openDetails));
  attempt.append(...pieces);
  return attempt;
}

function renderTaskSheetAttempt(row, horizon, openDetails){
  const attempt = document.createElement('tr');
  attempt.className = 'task-sheet-attempt';
  const horizonCell = document.createElement('th');
  horizonCell.scope = 'row';
  horizonCell.textContent = horizon === 'intraday' ? 'Intraday' : 'Next session';
  const timestamp = document.createElement('td');
  timestamp.textContent = text(row.issued_at, true);
  const result = document.createElement('td');
  const value = document.createElement('strong');
  value.className = `task-sheet-result ${predictionOutcomeClass(row.task, row.prediction_label)}`;
  value.textContent = row.prediction_label ?? (row.prediction_value == null ? 'No output' : `${num(row.prediction_value)} THB`);
  result.append(value);
  const quality = document.createElement('td');
  quality.textContent = qualityThai(row.input_quality);
  const model = document.createElement('td');
  const kind = document.createElement('span');
  kind.className = `status-pill ${row.display_kind === 'REAL_MODEL' ? 'status-good' : row.display_kind === 'FALLBACK' ? 'status-warn' : 'status-neutral'}`;
  kind.textContent = row.display_kind === 'REAL_MODEL' ? 'Model' : row.display_kind === 'BASELINE' ? 'Baseline' : row.display_kind === 'FALLBACK' ? 'Fallback' : row.display_kind || 'Unknown';
  const version = document.createElement('span');
  version.className = 'task-sheet-model-version';
  version.textContent = row.model_version || 'Version unknown';
  model.append(kind, version);
  const status = document.createElement('td');
  const statusPill = document.createElement('span');
  statusPill.className = `status-pill ${predictionStatusClass(row.status)}`;
  statusPill.textContent = predictionStatusThai(row.status);
  status.append(statusPill, createDisclosure(row, openDetails));
  attempt.append(horizonCell, timestamp, result, quality, model, status);
  return attempt;
}

function renderTaskSheetHorizon(body, records, horizon, openDetails){
  if (records.length) {
    for (const row of records) body.append(renderTaskSheetAttempt(row, horizon, openDetails));
    return;
  }
  const empty = document.createElement('tr');
  empty.className = 'task-sheet-empty';
  const label = document.createElement('th');
  label.scope = 'row';
  label.textContent = horizon === 'intraday' ? 'Intraday' : 'Next session';
  const message = document.createElement('td');
  message.colSpan = 5;
  message.className = 'matrix-empty';
  message.textContent = 'No attempt in current results';
  empty.append(label, message);
  body.append(empty);
}

function renderTaskSheetGroup(group, openDetails){
  const section = document.createElement('section');
  section.className = 'prediction-task-sheet-group';
  section.setAttribute('aria-label', `${group.symbol} · ${issueDateLabel(group.date)}`);
  const heading = document.createElement('div');
  heading.className = 'prediction-date-heading';
  const date = document.createElement('h4');
  date.textContent = issueDateLabel(group.date);
  const attempts = document.createElement('span');
  attempts.className = 'prediction-horizon-count';
  attempts.textContent = `${group.attempts} attempts`;
  heading.append(symbolIdentity(group.symbol), date, attempts);
  section.append(heading);

  const wrap = document.createElement('div');
  wrap.className = 'prediction-task-sheet-wrap';
  const table = document.createElement('table');
  table.className = 'prediction-task-sheet-table';
  table.setAttribute('aria-label', `${group.symbol} task prediction details for ${issueDateLabel(group.date)}`);
  const head = document.createElement('thead');
  const header = document.createElement('tr');
  for (const label of ['Horizon', 'Timestamp', 'Result', 'Input quality', 'Model type / version', 'Status / details']) {
    const cell = document.createElement('th');
    cell.scope = 'col';
    cell.textContent = label;
    header.append(cell);
  }
  head.append(header);
  const body = document.createElement('tbody');
  for (const taskGroup of group.tasks) {
    const taskHeader = document.createElement('tr');
    taskHeader.className = 'task-sheet-task-heading';
    const title = document.createElement('th');
    title.scope = 'rowgroup';
    title.colSpan = 6;
    title.textContent = taskThai(taskGroup.task);
    taskHeader.append(title);
    body.append(taskHeader);
    renderTaskSheetHorizon(body, taskGroup.intraday, 'intraday', openDetails);
    renderTaskSheetHorizon(body, taskGroup.next_day, 'next_day', openDetails);
  }
  table.append(head, body);
  wrap.append(table);
  section.append(wrap);
  if (group.otherHorizon.length) section.append(renderOtherHorizon(group.otherHorizon, openDetails));
  return section;
}

function renderOtherHorizon(records, openDetails){
  const section = document.createElement('section');
  section.className = 'prediction-unclassified';
  const heading = document.createElement('h5');
  heading.textContent = `Other or unknown horizon · ${records.length} attempts`;
  section.append(heading);
  const list = document.createElement('div');
  list.className = 'matrix-unclassified-list';
  for (const row of records) {
    const item = document.createElement('div');
    item.className = 'matrix-unclassified-attempt';
    const summary = document.createElement('strong');
    summary.textContent = `${taskThai(row.task)} · ${horizonThai(row.prediction_type || row.prediction_horizon)}`;
    item.append(summary, renderMatrixAttempt(row, openDetails));
    list.append(item);
  }
  section.append(list);
  return section;
}

function renderDateSheet(group, openDetails){
  const section = document.createElement('section');
  section.className = 'prediction-sheet-group';
  section.setAttribute('aria-label', `Predictions for ${issueDateLabel(group.date)}`);

  const heading = document.createElement('div');
  heading.className = 'prediction-date-heading';
  const date = document.createElement('h4');
  date.textContent = issueDateLabel(group.date);
  const attempts = document.createElement('span');
  attempts.className = 'prediction-horizon-count';
  attempts.textContent = `${group.attempts} attempts`;
  heading.append(date, attempts);
  section.append(heading);

  const tableWrap = document.createElement('div');
  tableWrap.className = 'prediction-sheet-wrap';
  const table = document.createElement('table');
  table.className = 'prediction-sheet';
  table.style.minWidth = `${290 + group.symbols.length * 370}px`;
  table.setAttribute('aria-label', `Task results by symbol and horizon for ${issueDateLabel(group.date)}`);
  const head = document.createElement('thead');
  const symbolRow = document.createElement('tr');
  const taskHeader = document.createElement('th');
  taskHeader.scope = 'col';
  taskHeader.rowSpan = 2;
  taskHeader.textContent = 'Task';
  const fieldHeader = document.createElement('th');
  fieldHeader.scope = 'col';
  fieldHeader.rowSpan = 2;
  fieldHeader.textContent = 'Field';
  symbolRow.append(taskHeader, fieldHeader);
  for (const symbolGroup of group.symbols) {
    const symbolHeader = document.createElement('th');
    symbolHeader.scope = 'colgroup';
    symbolHeader.colSpan = 2;
    symbolHeader.className = 'prediction-sheet-symbol';
    symbolHeader.append(symbolIdentity(symbolGroup.symbol));
    symbolRow.append(symbolHeader);
  }
  const horizonRow = document.createElement('tr');
  for (const symbolGroup of group.symbols) {
    for (const label of ['Intraday', 'Next session']) {
      const header = document.createElement('th');
      header.scope = 'col';
      header.textContent = label;
      horizonRow.append(header);
    }
  }
  head.append(symbolRow, horizonRow);
  const body = document.createElement('tbody');
  const taskNames = [...new Set(group.symbols.flatMap(symbolGroup => symbolGroup.tasks.map(task => task.task)))];
  taskNames.sort((left, right) => (TASK_ORDER[left] || 99) - (TASK_ORDER[right] || 99) || left.localeCompare(right));
  const fields = [
    ['timestamp', 'Timestamp'],
    ['result', 'Result'],
    ['input', 'Input quality'],
    ['model', 'Model type / version'],
    ['status', 'Run status / details'],
  ];
  for (const taskName of taskNames) {
    const taskGroup = document.createElement('th');
    taskGroup.scope = 'rowgroup';
    taskGroup.rowSpan = fields.length;
    taskGroup.className = 'prediction-sheet-task';
    taskGroup.textContent = taskThai(taskName);
    for (let index = 0; index < fields.length; index += 1) {
      const [field, label] = fields[index];
      const row = document.createElement('tr');
      if (index === 0) row.append(taskGroup);
      const fieldName = document.createElement('th');
      fieldName.scope = 'row';
      fieldName.className = 'prediction-sheet-field';
      fieldName.textContent = label;
      row.append(fieldName);
      for (const symbolGroup of group.symbols) {
        const task = symbolGroup.tasks.find(item => item.task === taskName);
        row.append(
          renderSheetFieldCell(task?.intraday || [], field, openDetails),
          renderSheetFieldCell(task?.next_day || [], field, openDetails),
        );
      }
      body.append(row);
    }
  }
  table.append(head, body);
  tableWrap.append(table);
  section.append(tableWrap);
  for (const symbolGroup of group.symbols) {
    if (symbolGroup.otherHorizon.length) section.append(renderOtherHorizon(symbolGroup.otherHorizon, openDetails));
  }
  return section;
}

function renderSheetFieldCell(records, field, openDetails){
  const cell = document.createElement('td');
  cell.className = `prediction-sheet-cell prediction-sheet-${field}`;
  const values = document.createElement('div');
  values.className = 'prediction-sheet-subvalues';
  if (!records.length) {
    const empty = document.createElement('span');
    empty.className = 'matrix-empty';
    empty.textContent = field === 'result' ? 'No attempt in current results' : '—';
    values.append(empty);
  } else {
    for (const row of records) {
      const value = document.createElement('div');
      value.className = 'prediction-sheet-subvalue';
      if (field === 'timestamp') {
        value.textContent = text(row.issued_at, true);
      } else if (field === 'result') {
        const result = document.createElement('strong');
        result.className = `task-sheet-result ${predictionOutcomeClass(row.task, row.prediction_label)}`;
        result.textContent = row.prediction_label ?? (row.prediction_value == null ? 'No output' : `${num(row.prediction_value)} THB`);
        value.append(result);
      } else if (field === 'input') {
        value.textContent = qualityThai(row.input_quality);
      } else if (field === 'model') {
        const kind = document.createElement('span');
        kind.className = `status-pill ${row.display_kind === 'REAL_MODEL' ? 'status-good' : row.display_kind === 'FALLBACK' ? 'status-warn' : 'status-neutral'}`;
        kind.textContent = row.display_kind === 'REAL_MODEL' ? 'Model' : row.display_kind === 'BASELINE' ? 'Baseline' : row.display_kind === 'FALLBACK' ? 'Fallback' : row.display_kind || 'Unknown';
        const version = document.createElement('span');
        version.className = 'prediction-sheet-model-version';
        version.textContent = row.model_version || 'Version unknown';
        value.append(kind, version);
      } else {
        const status = document.createElement('span');
        status.className = `status-pill ${predictionStatusClass(row.status)}`;
        status.textContent = predictionStatusThai(row.status);
        value.append(status, createDisclosure(row, openDetails));
      }
      values.append(value);
    }
  }
  cell.append(values);
  return cell;
}

function showPredictionHistory(data,{page=1,onData=()=>{},view='table'}={}){
  onData(data);
  const node = document.querySelector('#prediction-history-table');
  const records = [...(data.predictions || [])];
  const sort = document.querySelector('#history-sort').value;
  const openDetails = new Set([...node.querySelectorAll('details[data-detail-key][open]')].map(item => item.dataset.detailKey));
  const focusedKey = document.activeElement?.dataset?.focusKey;
  records.sort((left, right) => {
    const delta = Date.parse(left.issued_at || '') - Date.parse(right.issued_at || '');
    return (sort === 'asc' ? delta : -delta) || String(left.prediction_id || '').localeCompare(String(right.prediction_id || ''));
  });
  node.replaceChildren();
  const groups = groupPredictionHistoryBySymbolDate(records, sort);
  if (groups.length) {
    if (view === 'tasks') {
      for (const group of groups) node.append(renderTaskSheetGroup(group, openDetails));
      node.classList.add('is-task-view');
      node.classList.remove('is-table-view');
    } else {
      for (const group of groupPredictionHistoryByDate(records, sort)) node.append(renderDateSheet(group, openDetails));
      node.classList.add('is-table-view');
      node.classList.remove('is-task-view');
    }
  } else {
    node.classList.toggle('is-table-view', view !== 'tasks');
    node.classList.toggle('is-task-view', view === 'tasks');
    const empty = document.createElement('p');
    empty.className = 'history-empty';
    empty.textContent = 'No prediction attempts match these filters.';
    node.append(empty);
  }
  if (focusedKey) node.querySelector(`[data-focus-key="${CSS.escape(focusedKey)}"]`)?.focus();
  const history = data.history || { page, page_size: records.length, has_more: false };
  document.querySelector('#history-state').textContent = `${records.length} saved attempts · ${history.has_more ? 'more available' : 'end of results'}`;
  document.querySelector('#history-page').textContent = `Page ${history.page}`;
  document.querySelector('#history-previous').disabled = history.page <= 1;
  document.querySelector('#history-next').disabled = !history.has_more;
}

export { showPredictionHistory, groupPredictionHistoryBySymbolDate, groupPredictionHistoryByDate, predictionOutcomeClass };
