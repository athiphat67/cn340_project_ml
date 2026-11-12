const viewState = { page: 1, pageSize: 50, sort: 'newest' };

function node(tag, className, value) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (value !== undefined && value !== null) item.textContent = String(value);
  return item;
}

function detailGroup(title, entries) {
  const group = node('section', 'candidate-detail-group');
  group.append(node('h4', '', title));
  const list = node('dl', 'candidate-detail-list');
  entries.forEach(([label, value, className]) => {
    const row = node('div', 'candidate-detail-row');
    const content = node('dd', className || '', value == null || value === '' ? '—' : value);
    row.append(node('dt', '', label), content);
    list.append(row);
  });
  group.append(list);
  return group;
}

function formatTradeDate(value) {
  if (!value) return '—';
  const date = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('en-GB', {
    timeZone: 'UTC', day: '2-digit', month: 'short', year: 'numeric',
  }).format(date);
}

function formatInstant(value) {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Bangkok', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  }).format(date)} ICT`;
}

function formatPrice(value) {
  const numeric = Number(value);
  return Number.isFinite(numeric) ? `${numeric.toFixed(2)} THB` : (value ?? '—');
}

function predictionModel(row) {
  const metadata = row.prediction?.model_metadata || {};
  return row.actual_model || metadata.actual_model || metadata.model_name || '—';
}

function inputSummary(row) {
  const input = row.input_path || row.prediction?.input_path || row.prediction?.model_metadata?.input_path;
  if (!input) return '—';
  if (typeof input === 'string') return input;
  const parts = [];
  const equitySources = input.equity?.bars?.sources;
  if (equitySources?.length) parts.push(`Equity: ${equitySources.join(', ')}`);
  if (input.external_daily) parts.push(`External: ${Object.keys(input.external_daily).join(', ')}`);
  if (input.xd?.state) parts.push(`XD: ${input.xd.state}`);
  if (input.s50?.state) parts.push(`S50: ${input.s50.state}`);
  return parts.join(' · ') || Object.keys(input).join(', ') || '—';
}

function predictionLabel(row) {
  const prediction = row.prediction;
  if (row.task === 'task2') return prediction?.label ?? prediction?.prediction ?? prediction ?? '—';
  return prediction?.predicted_close ?? prediction?.value ?? prediction ?? '—';
}

export function candidateActualState(row) {
  if (row.selection_state === 'superseded') return 'not-linked';
  if (row.actual_finality === 'final' || row.actual_status === 'READY') return 'final';
  if (row.actual == null) return 'pending';
  return 'provisional';
}

function actualStateLabel(state) {
  return ({ final: 'Final', provisional: 'Provisional', pending: 'Pending', 'not-linked': 'Not linked' })[state] || 'Pending';
}

function chip(label, className) {
  return node('span', `candidate-chip ${className}`, label);
}

function selectionLabel(row) {
  return row.selection_state === 'superseded' ? 'Superseded' : 'Current';
}

export function resetCandidateHistoryPage() {
  viewState.page = 1;
}

function isReplay(row) {
  return row.mode === 'HISTORICAL_REPLAY';
}

function slotKey(row) {
  return [row.trade_date, row.round, row.symbol, row.task].join('|');
}

function filteredRows(history, filters) {
  return history.filter(row => {
    if (filters.round && row.round !== filters.round) return false;
    if (filters.symbol && row.symbol !== filters.symbol) return false;
    if (filters.task && row.task !== filters.task) return false;
    if (filters.selection && row.selection_state !== filters.selection) return false;
    if (filters.mode === 'replay' && !isReplay(row)) return false;
    if (filters.mode === 'non-replay' && isReplay(row)) return false;
    if (filters.actual && candidateActualState(row) !== filters.actual) return false;
    return true;
  });
}

function updateSummary(mount, rows) {
  const current = rows.filter(row => row.selection_state !== 'superseded');
  const superseded = rows.length - current.length;
  const slots = new Set(current.map(slotKey)).size;
  const states = { pending: 0, provisional: 0, final: 0 };
  current.forEach(row => { states[candidateActualState(row)] += 1; });
  const replay = current.filter(isReplay).length;
  const items = [
    ['Selected slots', slots],
    ['Revisions', `${current.length} current · ${superseded} superseded`],
    ['Actuals', `${states.pending} pending · ${states.provisional} provisional · ${states.final} final`],
    ['Replay', replay],
  ];
  const strip = node('div', 'candidate-summary-strip');
  items.forEach(([title, value]) => {
    const item = node('div', 'candidate-summary-item');
    item.append(node('span', 'candidate-summary-label', title), node('strong', 'candidate-summary-value', value));
    strip.append(item);
  });
  mount.replaceChildren(strip);
}

function csvCell(value) {
  const text = value == null ? '' : String(value);
  return `"${text.replaceAll('"', '""')}"`;
}

function exportCsv(rows) {
  const columns = [
    ['Date', row => row.trade_date], ['Round', row => row.round], ['Symbol', row => row.symbol],
    ['Task', row => row.task], ['Prediction', predictionLabel],
    ['Probability Up', row => row.prediction?.probability_up],
    ['Actual', row => row.selection_state === 'superseded' ? null : row.actual],
    ['Actual state', row => actualStateLabel(candidateActualState(row))], ['Prediction status', row => row.status],
    ['Selection', selectionLabel], ['Run mode', row => row.mode], ['Candidate output time', row => row.candidate_at],
    ['Candidate time source', row => row.candidate_time_source], ['Recorded at', row => row.recorded_at],
    ['Revision', row => row.revision_no], ['Model', row => row.actual_model], ['Release ID', row => row.release_id],
    ['Input path', row => row.input_path], ['Attempt ID', row => row.attempt_id],
    ['Snapshot ID', row => row.snapshot_id], ['Selection event ID', row => row.selection_event_id],
    ['Actual source', row => row.actual_source], ['Actual received at', row => row.actual_received_at],
  ];
  const content = [columns.map(([label]) => csvCell(label)).join(','), ...rows.map(row => columns.map(([, get]) => csvCell(get(row))).join(','))].join('\r\n');
  const blob = new Blob([`\ufeff${content}`], { type: 'text/csv;charset=utf-8' });
  const url = URL.createObjectURL(blob), link = node('a');
  link.href = url;
  link.download = 'candidate-history.csv';
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

function detailRow(row, columnCount) {
  const detail = node('tr', 'candidate-expanded-row');
  const cell = node('td');
  cell.colSpan = columnCount;
  const grid = node('div', 'candidate-detail-grid');
  const prediction = predictionLabel(row);
  grid.append(
    detailGroup('Model & input', [
      ['Prediction model', predictionModel(row)], ['Release ID', row.release_id],
      ['Run mode', isReplay(row) ? 'Replay' : (row.mode || '—')],
      ['Input summary', inputSummary(row), 'candidate-detail-long'],
    ]),
    detailGroup('Selection & timing', [
      ['Output time', formatInstant(row.candidate_at)], ['Time source', row.candidate_time_source],
      ['Recorded at', formatInstant(row.recorded_at)], ['Prediction status', row.status],
      ['Revision / selection', `${row.revision_no ?? '—'} · ${selectionLabel(row)}`],
      ['Attempt ID', row.attempt_id, 'candidate-detail-id'],
      ['Snapshot ID', row.snapshot_id, 'candidate-detail-id'],
      ['Selection event ID', row.selection_event_id, 'candidate-detail-id'],
    ]),
    detailGroup('Actual evidence', [
      ['Actual', row.selection_state === 'superseded' ? 'Not linked to this revision' : (row.task === 'task3' && row.actual != null ? formatPrice(row.actual) : row.actual)],
      ['Actual state', actualStateLabel(candidateActualState(row))], ['Record status', row.actual_status],
      ['Source', row.selection_state === 'superseded' ? '—' : row.actual_source],
      ['Received at', row.selection_state === 'superseded' ? '—' : formatInstant(row.actual_received_at)],
    ]),
  );
  cell.append(grid);
  detail.append(cell);
  return detail;
}

function tableFor(rows, mount) {
  const headers = ['Date / round', 'Symbol / task', 'Prediction', 'Actual', 'Revision'];
  const wrap = node('div', 'candidate-table-wrap'), table = node('table', 'candidate-table');
  table.setAttribute('aria-label', 'Selected Candidate history');
  table.append(document.createElement('colgroup'));
  [17, 15, 24, 27, 17].forEach(width => {
    const col = document.createElement('col'); col.style.width = `${width}%`; table.querySelector('colgroup').append(col);
  });
  const thead = node('thead'), head = node('tr');
  headers.forEach(label => { const th = node('th', '', label); th.scope = 'col'; head.append(th); });
  thead.append(head); table.append(thead);
  const tbody = node('tbody');
  const prediction = (row) => {
    if (row.task === 'task2') {
      const label = predictionLabel(row);
      const className = label === 'Up' ? 'candidate-outcome-up' : label === 'Not Up' ? 'candidate-outcome-down' : 'candidate-chip-neutral';
      return chip(label, className);
    }
    return node('span', 'candidate-price', formatPrice(predictionLabel(row)));
  };
  rows.forEach((row, index) => {
    const tr = node('tr', `candidate-row${row.selection_state === 'superseded' ? ' is-superseded' : ''}`);
    const detailId = `candidate-detail-${index}`;
    const dateCell = node('td', 'candidate-date-cell');
    const toggle = node('button', 'candidate-expand-toggle', '›');
    toggle.type = 'button';
    toggle.setAttribute('aria-expanded', 'false');
    toggle.setAttribute('aria-controls', detailId);
    toggle.setAttribute('aria-label', `Show details for ${row.symbol} ${row.task} ${row.trade_date}`);
    toggle.addEventListener('click', () => {
      const expanded = toggle.getAttribute('aria-expanded') === 'true';
      toggle.setAttribute('aria-expanded', String(!expanded));
      if (expanded) tr.nextElementSibling?.remove();
      else {
        const details = detailRow(row, headers.length);
        details.id = detailId;
        tr.after(details);
      }
    });
    const dateText = node('span', 'candidate-primary-text', formatTradeDate(row.trade_date));
    const roundText = node('span', 'candidate-secondary-text', row.round === 'morning' ? 'Morning' : 'Afternoon');
    dateCell.append(toggle, node('span', 'candidate-date-stack')); dateCell.lastChild.append(dateText, roundText);
    const symbolCell = node('td');
    const symbolStack = node('div', 'candidate-cell-stack');
    symbolStack.append(node('span', 'candidate-primary-text', row.symbol), node('span', 'candidate-secondary-text', row.task === 'task2' ? 'Task 2' : 'Task 3'));
    symbolCell.append(symbolStack);
    const predictionCell = node('td', 'candidate-prediction-cell');
    const predictionStack = node('div', 'candidate-value-stack');
    predictionStack.append(prediction(row));
    if (row.task === 'task2' && row.prediction?.probability_up != null) predictionStack.append(node('span', 'candidate-secondary-text', `P(Up) ${Number(row.prediction.probability_up).toFixed(3)}`));
    predictionCell.append(predictionStack);
    const actualCell = node('td', 'candidate-value-cell');
    const actualStack = node('div', 'candidate-value-stack');
    const actualValue = row.selection_state === 'superseded' ? '—' : row.task === 'task3' && row.actual != null ? formatPrice(row.actual) : row.actual ?? '—';
    if (row.task === 'task2' && row.selection_state !== 'superseded' && ['Up', 'Not Up'].includes(row.actual)) {
      actualStack.append(chip(row.actual, row.actual === 'Up' ? 'candidate-outcome-up' : 'candidate-outcome-down'));
    } else {
      actualStack.append(node('span', row.task === 'task3' && row.actual != null ? 'candidate-price' : 'candidate-primary-text', actualValue));
    }
    actualCell.append(actualStack);
    const revisionCell = node('td', 'candidate-revision-cell');
    const revisionStack = node('div', 'candidate-cell-stack');
    revisionStack.append(chip(selectionLabel(row), row.selection_state === 'superseded' ? 'candidate-chip-neutral' : 'candidate-chip-current'), node('span', 'candidate-secondary-text', `Revision ${row.revision_no ?? '—'}`));
    revisionCell.append(revisionStack);
    tr.append(dateCell, symbolCell, predictionCell, actualCell, revisionCell);
    tbody.append(tr);
  });
  table.append(tbody); wrap.append(table); mount.append(wrap);
}

export function renderCandidateHistory(mount, summaryMount, payload, filters = {}) {
  const rows = filteredRows(payload.history || [], filters);
  rows.sort((a, b) => {
    const order = String(a.trade_date || '').localeCompare(String(b.trade_date || ''))
      || String(a.round || '').localeCompare(String(b.round || ''))
      || String(a.symbol || '').localeCompare(String(b.symbol || ''))
      || String(a.task || '').localeCompare(String(b.task || ''))
      || Number(a.revision_no || 0) - Number(b.revision_no || 0);
    return viewState.sort === 'oldest' ? order : -order;
  });
  updateSummary(summaryMount, rows);
  mount.replaceChildren();

  const toolbar = node('div', 'candidate-table-toolbar');
  const count = node('p', 'candidate-row-count', `Showing ${rows.length ? (viewState.page - 1) * viewState.pageSize + 1 : 0}–${Math.min(viewState.page * viewState.pageSize, rows.length)} of ${rows.length} revisions`);
  const actions = node('div', 'candidate-table-actions');
  const sortLabel = node('label', 'candidate-sort-label', 'Sort');
  const sort = document.createElement('select');
  sort.setAttribute('aria-label', 'Sort Candidate history');
  [['newest', 'Date (newest first)'], ['oldest', 'Date (oldest first)']].forEach(([value, label]) => {
    const option = node('option', '', label); option.value = value; sort.append(option);
  });
  sort.value = viewState.sort;
  sort.addEventListener('change', () => { viewState.sort = sort.value; viewState.page = 1; renderCandidateHistory(mount, summaryMount, payload, filters); });
  sortLabel.append(sort);
  const exportButton = node('button', 'candidate-export-button', 'Export CSV');
  exportButton.type = 'button';
  exportButton.disabled = !rows.length;
  exportButton.addEventListener('click', () => exportCsv(rows));
  actions.append(sortLabel, exportButton);
  toolbar.append(count, actions);
  mount.append(toolbar);

  const pageCount = Math.ceil(rows.length / viewState.pageSize);
  if (pageCount) viewState.page = Math.min(viewState.page, pageCount);
  if (!rows.length) mount.append(node('p', 'candidate-empty-state', 'No selected Candidate records match these filters.'));
  else tableFor(rows.slice((viewState.page - 1) * viewState.pageSize, viewState.page * viewState.pageSize), mount);

  const footer = node('div', 'candidate-pagination');
  const sizeLabel = node('label', '', 'Rows');
  const size = document.createElement('select');
  size.setAttribute('aria-label', 'Rows per page');
  [25, 50, 100].forEach(value => { const option = node('option', '', value); option.value = value; size.append(option); });
  size.value = String(viewState.pageSize);
  size.addEventListener('change', () => { viewState.pageSize = Number(size.value); viewState.page = 1; renderCandidateHistory(mount, summaryMount, payload, filters); });
  sizeLabel.append(size);
  const pageStatus = node('span', 'candidate-page-status', `Page ${pageCount ? viewState.page : 0} of ${pageCount}`);
  const previous = node('button', 'candidate-page-button', 'Previous');
  const next = node('button', 'candidate-page-button', 'Next');
  previous.type = next.type = 'button';
  previous.disabled = viewState.page <= 1;
  next.disabled = viewState.page >= pageCount;
  previous.addEventListener('click', () => { viewState.page -= 1; renderCandidateHistory(mount, summaryMount, payload, filters); });
  next.addEventListener('click', () => { viewState.page += 1; renderCandidateHistory(mount, summaryMount, payload, filters); });
  footer.append(sizeLabel, pageStatus, previous, next);
  mount.append(footer);
}
