function node(tag, className, value) {
  const item = document.createElement(tag);
  if (className) item.className = className;
  if (value !== undefined) item.textContent = value;
  return item;
}

function renderBatchEReplay(payload) {
  const mount = document.querySelector('#batch-e-replay');
  mount.replaceChildren();
  if (!payload || payload.execution_mode !== 'REPLAY_EVENT_TIME_ONLY') {
    mount.append(node('p', 'note', payload?.reason || 'No local retrospective replay report is available.'));
    return;
  }
  const window = payload.window || {};
  const counts = payload.slot_counts || {};
  mount.append(node('p', 'note', `Retrospective event-time replay · ${window.start || '—'} to ${window.end || '—'} · ${counts.predicted || 0}/${counts.expected || 0} slots predicted · ${counts.blocked || 0} blocked`));
  mount.append(node('p', 'note', 'Diagnostic only. Imported data is filtered by event time; historical receipt-before-cutoff was not established. These results are excluded from LIVE metrics and the prediction ledger.'));
  if (payload.source_evidence?.target2_external_source_parity) mount.append(node('p', 'note', payload.source_evidence.target2_external_source_parity));
  const metrics = node('div', 'replay-metrics');
  for (const group of payload.metrics || []) {
    const method = group.task === 'task3' && group.model_used ? ` · ${group.model_used}${group.fallback ? ' fallback' : ''}` : '';
    const title = `${group.task} · ${group.round} · ${group.symbol}${method}`;
    const summary = group.task === 'task2'
      ? `N ${group.n} · Accuracy ${percent(group.accuracy)} · F1 Up ${percent(group.f1_up)}`
      : `N ${group.n} · MAE ${number(group.mae)} THB · RMSE ${number(group.rmse)} THB · MAPE ${percent(group.mape == null ? null : group.mape / 100)}`;
    const card = node('article', 'metrics-group');
    card.append(node('h4', '', title), node('p', '', summary));
    metrics.append(card);
  }
  mount.append(metrics);
  const details = node('details', 'replay-slots');
  details.append(node('summary', '', `Replay slot evidence (${(payload.slots || []).length})`));
  const table = node('table', 'round-slot-table');
  const head = node('thead'), header = node('tr');
  for (const label of ['Date', 'Task', 'Round', 'Symbol', 'Release', 'Status', 'Prediction', 'Actual', 'Target compatible']) header.append(node('th', '', label));
  head.append(header); table.append(head);
  const body = node('tbody');
  for (const row of payload.slots || []) {
    const tr = node('tr');
    for (const value of [row.trade_date, row.task, row.round, row.symbol, row.release_id || row.model_used || '—', row.status, row.prediction ?? '—', row.actual ?? '—', row.target_compatible == null ? '—' : String(row.target_compatible)]) tr.append(node('td', '', String(value ?? '—')));
    body.append(tr);
  }
  table.append(body); details.append(table); mount.append(details);
}

function percent(value) { return value == null ? '—' : `${(Number(value) * 100).toFixed(1)}%`; }
function number(value) { return value == null ? '—' : Number(value).toFixed(4); }

export { renderBatchEReplay };
