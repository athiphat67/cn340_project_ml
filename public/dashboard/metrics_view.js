import { num, sourceThai, predictionSourceThai, taskThai, horizonThai } from './format.js';
import { symbolIdentity } from './symbol_identity.js';
import { chartWidth, xLabelIndexes } from './charts.js';
import { captureDisclosureState, restoreDisclosureState } from './format.js';

const NS = 'http://www.w3.org/2000/svg';
let currentMetricsData = null;
const metricLabels = {
  unknown_canonical: 'Canonical record identity or timing is unknown',
  outputless_attempt: 'Recorded attempt has no prediction output',
  no_on_time_output: 'No output was recorded before the deadline',
  quality_or_provenance: 'Quality, provenance, or inclusion switch excluded the output',
  missing_actual: 'No valid task actual is available',
  invalid_actual_or_prediction: 'Prediction or actual is invalid',
};
const reasonLabels = {
  unknown_execution_mode: 'Execution mode is unknown', missing_audit: 'Audit is missing',
  recovered_audit: 'Audit was recovered after a partial write', manual_or_replay: 'Manual or replay output',
  invalid_quality: 'Input quality is invalid or unknown', contradictory_audit: 'Audit conflicts with output provenance',
  timing_unknown: 'Deadline or feature-cutoff evidence is unknown', identity_mismatch: 'Target date conflicts with schedule',
  invalid_revision: 'Revision ordering is invalid', fallback_disabled: 'Fallback inclusion is off',
  degraded_disabled: 'Degraded-input inclusion is off', scope: 'Outside selected population',
  audit_deadline_invalid: 'Audit does not confirm a timely output', no_on_time_output: 'No on-time output exists',
  outputless_attempt: 'Attempt has no output', missing_actual: 'Valid task actual is missing',
  invalid_actual_or_prediction: 'Prediction or actual is invalid', unknown_canonical: 'Canonical output is unknown',
  malformed_record: 'Record is malformed', missing_or_invalid_identity: 'Slot identity is missing or invalid',
  unsupported_identity: 'Source, task, horizon, or symbol is unsupported', invalid_origin_calendar: 'Origin date is not a supported trading day',
  calendar_unavailable: 'Trading calendar could not validate the slot', target_mismatch: 'Target date conflicts with the schedule',
};

function el(tag, className, value) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (value != null) node.textContent = String(value);
  return node;
}

function appendText(parent, tag, className, value) {
  const node = el(tag, className, value);
  parent.append(node);
  return node;
}

function percent(value) { return value == null ? '—' : `${(value * 100).toFixed(1)}%`; }
function metricBox(label, value, note = '') {
  const box = el('article', 'metrics-kpi');
  appendText(box, 'span', 'metrics-kpi-label', label);
  appendText(box, 'strong', 'metrics-kpi-value', value);
  if (note) appendText(box, 'small', 'muted', note);
  return box;
}

function addLine(svg, x1, y1, x2, y2, color, width = 1, dash = '') {
  const line = document.createElementNS(NS, 'line');
  for (const [name, value] of Object.entries({ x1, y1, x2, y2, stroke: color, 'stroke-width': width })) line.setAttribute(name, value);
  if (dash) line.setAttribute('stroke-dasharray', dash);
  svg.append(line);
  return line;
}

function addSvgText(svg, x, y, value, anchor = 'middle') {
  const text = document.createElementNS(NS, 'text');
  text.setAttribute('x', x); text.setAttribute('y', y); text.setAttribute('fill', 'var(--chart-axis)');
  text.setAttribute('font-size', '11'); text.setAttribute('text-anchor', anchor); text.textContent = String(value);
  svg.append(text);
  return text;
}

function svgFrame(container, label, height = 250) {
  const viewport = window.innerWidth || 1000;
  const width = chartWidth(container.clientWidth, viewport);
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', label);
  const title = document.createElementNS(NS, 'title'); title.textContent = label;
  const description = document.createElementNS(NS, 'desc'); description.textContent = 'Chart values are calculated from the complete scored sample. Exact values are available in the canonical record details.';
  svg.append(title, description);
  svg.dataset.chartWidth = String(width);
  container.append(svg);
  return { svg, width, height, plot: { left: width < 500 ? 50 : 62, right: width - 16, top: 16, bottom: height - 38 } };
}

function renderTrend(group, mount) {
  const series = group.series || [];
  if (!series.length) return;
  appendText(mount, 'h4', 'metrics-chart-title', 'Cumulative performance by target date');
  const chart = el('div', 'metrics-chart');
  mount.append(chart);
  const { svg, width, height, plot } = svgFrame(chart, `${taskThai(group.task)} cumulative metrics`, 235);
  const classification = group.task !== 'task3';
  const lines = classification
    ? [['Accuracy', 'accuracy', 'var(--chart-up)'], ['Balanced accuracy', 'balanced_accuracy', 'var(--chart-down)'],
      [group.task === 'task1' ? 'F1 Odd' : 'F1 Up', 'f1_positive', 'var(--accent)']]
    : [['RMSE', 'rmse', 'var(--chart-down)'], ['MAE', 'mae', 'var(--chart-up)']];
  const values = series.flatMap(point => lines.map(([, key]) => point[key]).filter(Number.isFinite));
  if (!values.length) return;
  const min = classification ? 0 : Math.min(0, ...values), max = classification ? 1 : Math.max(...values) || 1;
  const span = max - min || 1, x = index => plot.left + (series.length <= 1 ? 0 : index * (plot.right - plot.left) / (series.length - 1));
  const y = value => plot.bottom - (value - min) * (plot.bottom - plot.top) / span;
  for (let tick = 0; tick <= 4; tick++) {
    const ratio = tick / 4, value = max - ratio * span, yy = plot.top + ratio * (plot.bottom - plot.top);
    addLine(svg, plot.left, yy, plot.right, yy, 'var(--chart-grid)', 1, '3 5');
    addSvgText(svg, plot.left - 8, yy + 4, classification ? `${Math.round(value * 100)}%` : num(value), 'end');
  }
  addLine(svg, plot.left, plot.top, plot.left, plot.bottom, 'var(--chart-axis)');
  addLine(svg, plot.left, plot.bottom, plot.right, plot.bottom, 'var(--chart-axis)');
  for (const [label, key, color] of lines) {
    const points = series.map((point, index) => point[key] == null ? null : [x(index), y(point[key]), point]);
    let segment = [];
    const flush = () => {
      if (!segment.length) return;
      if (segment.length > 1) {
        const polyline = document.createElementNS(NS, 'polyline');
        polyline.setAttribute('points', segment.map(([px, py]) => `${px},${py}`).join(' '));
        polyline.setAttribute('fill', 'none'); polyline.setAttribute('stroke', color); polyline.setAttribute('stroke-width', '2'); svg.append(polyline);
      }
      for (const [px, py, point] of segment) {
        const circle = document.createElementNS(NS, 'circle'); circle.setAttribute('cx', px); circle.setAttribute('cy', py); circle.setAttribute('r', '3'); circle.setAttribute('fill', color);
        const tip = document.createElementNS(NS, 'title'); tip.textContent = `${point.target_trade_date} · ${label}: ${classification ? percent(point[key]) : num(point[key])} · cumulative n=${point.n}`; circle.append(tip); svg.append(circle);
      }
      segment = [];
    };
    for (const item of points) { if (item) segment.push(item); else flush(); }
    flush();
  }
  const labelIndexes = new Set(xLabelIndexes(series.length, plot.right - plot.left, 64));
  series.forEach((point, index) => { if (labelIndexes.has(index)) addSvgText(svg, x(index), height - 10, point.target_trade_date.slice(5)); });
  const legend = el('ul', 'metrics-legend');
  for (const [label, , color] of lines) {
    const item = el('li'); const mark = el('span', 'metrics-legend-mark'); mark.style.backgroundColor = color;
    item.append(mark, document.createTextNode(label)); legend.append(item);
  }
  chart.append(legend);
}

function renderConfusion(group, mount) {
  if (!group.confusion_matrix?.labels?.length) return;
  const section = el('details', 'metrics-disclosure');
  section.dataset.disclosureKey = `class-support:${group.group_id}`;
  const summary = appendText(section, 'summary', '', 'Class support, distributions, and confusion counts');
  summary.dataset.focusKey = section.dataset.disclosureKey;
  const distribution = el('div', 'metrics-distributions');
  for (const label of group.confusion_matrix.labels) {
    const row = el('div', 'metrics-distribution-row');
    appendText(row, 'strong', '', label);
    appendText(row, 'span', '', `Support ${group.support_by_class?.[label] ?? 0} · Predicted ${group.predicted_distribution?.[label] ?? 0} · Recall ${percent(group.recall_by_class?.[label])} · F1 ${percent(group.f1_by_class?.[label])}`);
    distribution.append(row);
  }
  section.append(distribution);
  const table = el('table', 'metrics-confusion');
  const caption = el('caption', '', 'Rows are actual labels; columns are predicted labels'); table.append(caption);
  const head = el('thead'), header = el('tr'), corner = el('th', '', 'Actual / Predicted'); corner.scope = 'col'; header.append(corner);
  group.confusion_matrix.labels.forEach(label => { const th = el('th', '', label); th.scope = 'col'; header.append(th); }); head.append(header); table.append(head);
  const body = el('tbody');
  group.confusion_matrix.labels.forEach((label, index) => {
    const row = el('tr'), th = el('th', '', label); th.scope = 'row'; row.append(th);
    (group.confusion_matrix.values[index] || []).forEach(value => row.append(el('td', '', value)));
    body.append(row);
  });
  table.append(body); section.append(table); mount.append(section);
}

function renderActualPrediction(group, mount) {
  const samples = group.scored_samples || [];
  if (!samples.length) return;
  appendText(mount, 'h4', 'metrics-chart-title', 'Actual versus predicted · all scored targets');
  const chart = el('div', 'metrics-chart');
  mount.append(chart);
  const { svg, width, height, plot } = svgFrame(chart, `${group.symbol} actual versus predicted prices`, 250);
  const values = samples.flatMap(row => [Number(row.actual), Number(row.prediction)]).filter(Number.isFinite);
  const low = Math.min(...values), high = Math.max(...values), pad = (high - low) * .08 || Math.max(Math.abs(high) * .01, .01);
  const min = low - pad, max = high + pad, span = max - min || 1;
  const x = value => plot.left + (value - min) * (plot.right - plot.left) / span;
  const y = value => plot.bottom - (value - min) * (plot.bottom - plot.top) / span;
  addLine(svg, x(min), y(min), x(max), y(max), 'var(--chart-axis)', 1, '4 4');
  for (let tick = 0; tick <= 4; tick++) {
    const value = min + span * tick / 4;
    addLine(svg, plot.left, y(value), plot.right, y(value), 'var(--chart-grid)', 1, '3 5');
    addSvgText(svg, plot.left - 8, y(value) + 4, num(value), 'end');
    addSvgText(svg, x(value), height - 10, num(value));
  }
  for (const sample of samples) {
    const circle = document.createElementNS(NS, 'circle'); circle.setAttribute('cx', x(Number(sample.actual))); circle.setAttribute('cy', y(Number(sample.prediction)));
    circle.setAttribute('r', '4'); circle.setAttribute('fill', 'var(--chart-up)');
    const title = document.createElementNS(NS, 'title'); title.textContent = `${sample.target_trade_date} · Actual ${num(sample.actual)} · Predicted ${num(sample.prediction)} · Error ${num(sample.error)}`;
    circle.append(title); svg.append(circle);
  }
  addSvgText(svg, (plot.left + plot.right) / 2, height - 1, 'Actual (THB)');
  const axis = document.createElementNS(NS, 'text'); axis.setAttribute('x', 13); axis.setAttribute('y', (plot.top + plot.bottom) / 2);
  axis.setAttribute('fill', 'var(--chart-axis)'); axis.setAttribute('font-size', '11'); axis.setAttribute('transform', `rotate(-90 13 ${(plot.top + plot.bottom) / 2})`); axis.textContent = 'Predicted (THB)'; svg.append(axis);
  chart.setAttribute('data-sample-count', String(samples.length));
}

function renderErrorHistogram(group, mount) {
  const bins = group.error_histogram?.bins || [];
  if (!bins.length) return;
  appendText(mount, 'h4', 'metrics-chart-title', 'Error distribution · prediction minus actual');
  const chart = el('div', 'metrics-chart');
  mount.append(chart);
  const { svg, width, height, plot } = svgFrame(chart, `${group.symbol} prediction error distribution`, 210);
  const maxCount = Math.max(1, ...bins.map(bin => bin.count)), slot = (plot.right - plot.left) / bins.length;
  bins.forEach((bin, index) => {
    const bar = document.createElementNS(NS, 'rect'), barHeight = bin.count / maxCount * (plot.bottom - plot.top);
    bar.setAttribute('x', plot.left + index * slot + slot * .12); bar.setAttribute('y', plot.bottom - barHeight);
    bar.setAttribute('width', Math.max(1, slot * .76)); bar.setAttribute('height', barHeight); bar.setAttribute('fill', 'var(--accent)'); bar.setAttribute('rx', '2');
    const title = document.createElementNS(NS, 'title'); title.textContent = `Error ${bin.from} to ${bin.to} THB · ${bin.count} targets`; bar.append(title); svg.append(bar);
  });
  addSvgText(svg, plot.left, height - 8, bins[0].from, 'start'); addSvgText(svg, plot.right, height - 8, bins.at(-1).to, 'end');
  chart.setAttribute('data-sample-count', String(group.regression_sample_count));
}

function renderGroup(group, mount) {
  const card = el('article', 'metrics-group');
  const head = el('header', 'metrics-group-head'), title = el('h3');
  title.append(symbolIdentity(group.symbol));
  appendText(title, 'span', 'metrics-group-task', taskThai(group.task));
  appendText(title, 'span', 'metrics-group-meta', `${horizonThai(group.horizon)} · ${group.model_version} · ${predictionSourceThai(group.prediction_method)} · ${sourceThai(group.input_source)}`);
  head.append(title); const count = appendText(head, 'span', 'status-pill status-neutral metrics-group-count', `N ${group.n}`); count.setAttribute('aria-label', `${group.n} scored targets`); card.append(head);
  const kpis = el('div', 'metrics-kpis');
  if (group.task !== 'task3') {
    kpis.append(metricBox('Accuracy', percent(group.accuracy)), metricBox('Balanced accuracy', percent(group.balanced_accuracy)),
      metricBox(group.task === 'task1' ? 'F1 Odd' : 'F1 Up', percent(group.f1_positive)), metricBox('Macro F1', percent(group.f1_macro)));
  } else {
    const oosr2Reason = group.oosr2_reason === 'matching_b0_anchor_unavailable'
      ? 'Matching recorded B0 cutoff anchor is unavailable' : (group.oosr2_reason || '');
    kpis.append(metricBox('RMSE · THB', num(group.rmse)), metricBox('MAE · THB', num(group.mae)),
      metricBox('OOSR2 vs B0', group.oosr2 == null ? 'Unavailable' : num(group.oosr2), oosr2Reason));
  }
  kpis.append(metricBox('Scored targets', group.n)); card.append(kpis);
  mount.append(card);
  return () => {
    renderTrend(group, card);
    if (group.task === 'task3') { renderActualPrediction(group, card); renderErrorHistogram(group, card); }
    else renderConfusion(group, card);
  };
}

function renderComparisons(data) {
  const section = el('section', 'metrics-comparisons'); appendText(section, 'h3', '', 'Matched-date comparisons');
  if (!data.comparisons?.length) { appendText(section, 'p', 'empty-state', 'No comparable method pairs were recorded.'); return section; }
  const groups = new Map((data.groups || []).map(group => [group.group_id, group]));
  const list = el('div', 'metrics-comparison-list');
  for (const pair of data.comparisons) {
    const card = el('article', 'metrics-comparison'); const left = groups.get(pair.group_a), right = groups.get(pair.group_b);
    appendText(card, 'h4', '', `${left ? `${left.symbol} · ${taskThai(left.task)} · ${horizonThai(left.horizon)} · ${left.model_version} / ${predictionSourceThai(left.prediction_method)} / ${sourceThai(left.input_source)}` : 'Method A'} vs ${right ? `${right.model_version} / ${predictionSourceThai(right.prediction_method)} / ${sourceThai(right.input_source)}` : 'Method B'}`);
    if (!pair.matched_n) appendText(card, 'p', 'metrics-comparison-unavailable', 'No common target dates; comparison unavailable.');
    else {
      appendText(card, 'p', 'muted', `${pair.matched_n} matched target date${pair.matched_n === 1 ? '' : 's'} · ${pair.target_dates[0]}${pair.target_dates.length > 1 ? ` – ${pair.target_dates.at(-1)}` : ''}`);
      const stats = el('div', 'metrics-comparison-stats');
      for (const [name, summary] of [['A', pair.metrics_a], ['B', pair.metrics_b]]) {
        const value = left?.task === 'task3' ? `RMSE ${num(summary?.rmse)} · MAE ${num(summary?.mae)}` : `Accuracy ${percent(summary?.accuracy)} · Macro F1 ${percent(summary?.f1_macro)}`;
        appendText(stats, 'span', '', `${name}: ${value}`);
      }
      card.append(stats);
    }
    list.append(card);
  }
  section.append(list); return section;
}

function renderPopulation(data, mount) {
  const section = el('section', 'metrics-population'); appendText(section, 'h3', '', 'Population and coverage');
  appendText(section, 'p', 'muted', `Selected population: ${data.population_label || 'unknown'} · ${data.scope === 'system' ? 'system scope' : 'model scope'}`);
  const grid = el('div', 'metrics-kpis');
  grid.append(metricBox('Closed recorded slots', data.closed_recorded_slots),
    metricBox('Valid task actuals', data.actual_closed_slots),
    metricBox('Actual coverage', percent(data.actual_coverage), `${data.actual_closed_slots ?? '—'} / ${data.closed_recorded_slots ?? '—'} valid closes`),
    metricBox('Evaluation coverage', percent(data.evaluation_coverage), `${data.matched_slots ?? '—'} scored / ${data.actual_closed_slots ?? '—'} with valid actuals`));
  section.append(grid);
  const cells = el('div', 'metrics-cells'); appendText(cells, 'h4', '', 'Selected scored method cells');
  const scored = data.scored_counts || {};
  for (const [key, label] of [['peer_healthy', 'Peer · healthy'], ['peer_degraded', 'Peer · degraded'],
    ['fallback_healthy', 'Fallback · healthy'], ['fallback_degraded', 'Fallback · degraded'], ['baseline', 'System baseline']]) {
    const row = el('div', 'metrics-cell'); appendText(row, 'span', '', label); appendText(row, 'strong', '', scored[key] ?? 0); cells.append(row);
  }
  const diagnostic = data.diagnostic_cells || {};
  appendText(cells, 'p', 'muted', `Pre-switch diagnostics (valid output and actual): peer healthy ${diagnostic.peer_healthy ?? 0} · peer degraded ${diagnostic.peer_degraded ?? 0} · fallback healthy ${diagnostic.fallback_healthy ?? 0} · fallback degraded ${diagnostic.fallback_degraded ?? 0} · baseline ${diagnostic.baseline ?? 0}.`);
  appendText(cells, 'p', 'muted', `Overlapping marginals: fallback ${data.diagnostic_marginals?.fallback ?? 0} · degraded ${data.diagnostic_marginals?.degraded ?? 0} · in both ${data.diagnostic_marginals?.fallback_and_degraded_overlap ?? 0}.`);
  const exclusions = el('details', 'metrics-disclosure'); exclusions.dataset.disclosureKey = 'metrics-exclusions';
  const exclusionSummary = appendText(exclusions, 'summary', '', 'Exclusions and identity diagnostics'); exclusionSummary.dataset.focusKey = exclusions.dataset.disclosureKey;
  const rows = Object.entries(data.excluded || {}).filter(([, count]) => count > 0);
  if (!rows.length) appendText(exclusions, 'p', 'muted', 'No selected closed slots were excluded.');
  else { const list = el('ul'); for (const [key, count] of rows) appendText(list, 'li', '', `${metricLabels[key] || key}: ${count}`); exclusions.append(list); }
  const unresolvedScope = data.unresolved_record_scope === 'all_complete_raw_prediction_history'
    ? 'all recorded prediction history' : 'scope unknown';
  appendText(exclusions, 'p', 'muted', `Unresolved raw identity records: ${data.unresolved_record_count ?? 0} (${unresolvedScope}). These records are outside the closed-slot denominator.`);
  appendText(exclusions, 'p', 'muted', 'On-time status is based on persisted-record timestamps; it does not verify database commit or user delivery. Legacy records with unknown provenance are not verified LIVE.');
  if (data.coverage_identity_limitation) appendText(exclusions, 'p', 'metrics-warning', data.coverage_identity_limitation);
  if (data.unresolved_reasons && Object.keys(data.unresolved_reasons).length) {
    const list = el('ul'); for (const [key, count] of Object.entries(data.unresolved_reasons)) appendText(list, 'li', '', `${reasonLabels[key] || key.replaceAll('_', ' ')}: ${count}`); exclusions.append(list);
  }
  cells.append(exclusions); section.append(cells); mount.append(section);
}

function renderDetail(data, mount) {
  const page = data.detail_pagination;
  if (!page) return;
  const section = el('section', 'metrics-drilldown'); appendText(section, 'h3', '', 'Canonical scored and excluded records');
  appendText(section, 'p', 'muted', `${data.detail_scored_total ?? '—'} scored records in ${data.detail_ledger_total ?? '—'} closed recorded slots. This page does not change aggregate counts.`);
  const list = el('div', 'metrics-detail-list');
  for (const row of page.rows || []) {
    const card = el('article', `metrics-detail-row ${row.eligible ? 'is-scored' : 'is-excluded'}`);
    const title = `${row.symbol} · ${taskThai(row.task)} · ${horizonThai(row.horizon)} · ${row.target_trade_date || 'Unknown target'}`;
    appendText(card, 'h4', '', title);
    appendText(card, 'p', row.eligible ? 'status-good-text' : 'status-warn-text', row.eligible ? 'Scored' : reasonLabels[row.reason] || row.reason || 'Excluded');
    if (row.prediction_id) appendText(card, 'p', 'muted', `Prediction ${row.prediction_id} · ${row.model_version || 'Unknown model'} · ${predictionSourceThai(row.prediction_source)}`);
    if (row.eligible) appendText(card, 'p', 'metrics-detail-values', `Prediction ${row.prediction_value} · Actual ${row.actual_value}`);
    if (row.prediction_evidence) {
      const details = el('details', 'metrics-disclosure'), evidenceKey = `evidence:${row.prediction_id || row.target_trade_date}`;
      details.dataset.disclosureKey = evidenceKey;
      const summary = appendText(details, 'summary', '', 'Recorded timing and quality evidence'); summary.dataset.focusKey = evidenceKey;
      const evidence = row.prediction_evidence;
      const dl = el('dl', 'metrics-evidence');
      for (const [label, value] of [['Issued at', evidence.issued_at], ['Persisted at', evidence.created_at],
        ['Feature cutoff', evidence.feature_cutoff_at], ['Schedule deadline', evidence.deadline_at],
        ['Execution mode', evidence.execution_mode], ['Input quality', evidence.input_quality], ['Audit status', evidence.audit_status]]) {
        appendText(dl, 'dt', '', label); appendText(dl, 'dd', '', value ?? 'Unknown');
      }
      details.append(dl); card.append(details);
    }
    list.append(card);
  }
  if (!(page.rows || []).length) appendText(list, 'p', 'empty-state', 'No closed recorded slots to show on this page.');
  section.append(list);
  if (page.pages > 0) {
    const pager = el('div', 'metrics-pager');
    const previous = el('button', 'button-secondary', 'Previous'); previous.type = 'button'; previous.dataset.metricsPage = String(Math.max(1, page.page - 1)); previous.disabled = page.page <= 1;
    previous.dataset.focusKey = `metrics-page:${page.page}:previous`;
    const label = el('span', 'muted', `Page ${page.page} of ${page.pages}`);
    const next = el('button', 'button-secondary', 'Next'); next.type = 'button'; next.dataset.metricsPage = String(page.page + 1); next.disabled = !page.has_more;
    next.dataset.focusKey = `metrics-page:${page.page}:next`;
    pager.append(previous, label, next); section.append(pager);
  }
  mount.append(section);
}

function updateMetricsFilterOptions(data) {
  const fill = (selector, values, labeler = value => value) => {
    const control = document.querySelector(selector); if (!control) return;
    const selected = control.value, label = control.options[0]?.textContent || 'All';
    control.replaceChildren(new Option(label, ''), ...values.map(value => new Option(labeler(value), value)));
    if (selected && !values.includes(selected)) control.append(new Option(`${selected} · no longer available`, selected));
    control.value = selected;
  };
  fill('#metrics-model', data.filter_options?.models || []);
  fill('#metrics-source', data.filter_options?.sources || [], sourceThai);
}

function renderMetrics(data) {
  const badge = document.querySelector('#metrics-status-badge'), message = document.querySelector('#metrics-status'), mount = document.querySelector('#metrics-results');
  const disclosureState = captureDisclosureState(mount);
  const status = data.status || 'unavailable', complete = data.complete !== false;
  currentMetricsData = complete && status !== 'error' ? data : null;
  const reasons = {
    verified_set_closes_unavailable: 'No verified SET daily closes are available for this period.',
    no_matched_eligible_predictions: 'No eligible live predictions match the available SET closes.',
    history_read_incomplete: 'History could not be read completely. KPI values and counts are not definitive.',
    database_unavailable: 'Database unavailable. Metrics could not be checked.',
  };
  badge.className = `status-pill ${!complete ? 'status-warn' : status === 'available' ? 'status-good' : status === 'partial' ? 'status-warn' : 'status-error'}`;
  badge.textContent = !complete ? 'Incomplete read' : status === 'available' ? 'Available' : status === 'partial' ? 'Partial' : 'Unavailable';
  const unresolved = Number(data.unresolved_record_count) || 0;
  const unresolvedNotice = unresolved > 0
    ? ` Across all recorded prediction history, ${unresolved} records have unresolved slot identity and are excluded from coverage and metrics.` : '';
  message.textContent = `${reasons[data.reason] || 'Metrics use matched eligible predictions only.'}${data.window ? ` Period ${data.window.from || 'all history'} to ${data.window.to}.` : ''}${unresolvedNotice}`;
  mount.replaceChildren();
  if (!complete || status === 'error') {
    appendText(mount, 'p', 'metrics-state-message', reasons[data.reason] || 'The metrics read is incomplete. Retry when the data source is available.');
    return;
  }
  if (data.preview_label) appendText(mount, 'p', 'metrics-preview-note', data.preview_label);
  const evidence = el('p', 'metrics-delivery-note');
  evidence.textContent = 'Persisted on-time evidence only; user delivery is unverified. Unknown legacy provenance is not LIVE.';
  mount.append(evidence);
  if (!data.groups?.length) appendText(mount, 'p', 'empty-state', 'No evaluated prediction records for the selected period.');
  else {
    const groups = el('div', 'metrics-groups'); mount.append(groups);
    const drawCharts = data.groups.map(group => renderGroup(group, groups));
    drawCharts.forEach(draw => draw());
  }
  mount.append(renderComparisons(data));
  renderPopulation(data, mount);
  renderDetail(data, mount);
  restoreDisclosureState(mount, disclosureState);
  updateMetricsFilterOptions(data);
}

function renderMetricsPending(message = 'Filters changed. Waiting for a complete read of this population.') {
  const badge = document.querySelector('#metrics-status-badge'), status = document.querySelector('#metrics-status'), results = document.querySelector('#metrics-results');
  currentMetricsData = null;
  badge.className = 'status-pill status-neutral'; badge.textContent = 'Updating'; status.textContent = message;
  results.replaceChildren(el('p', 'metrics-state-message', message));
}

function renderMetricsRangeNeeded(message = 'Choose both dates, then apply the range to load metrics.') {
  const badge = document.querySelector('#metrics-status-badge'), status = document.querySelector('#metrics-status'), results = document.querySelector('#metrics-results');
  currentMetricsData = null;
  badge.className = 'status-pill status-neutral'; badge.textContent = 'Range required';
  status.textContent = message;
  results.replaceChildren(el('p', 'metrics-state-message', message));
}

function redrawMetrics() {
  if (currentMetricsData) renderMetrics(currentMetricsData);
}

export { renderMetrics, renderMetricsPending, renderMetricsRangeNeeded, redrawMetrics, updateMetricsFilterOptions, percent };
