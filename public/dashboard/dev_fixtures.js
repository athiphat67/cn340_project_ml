const FIXTURE_LABEL = 'DEVELOPMENT FIXTURE · Synthetic data for local visual review only';
function usMarketFixture(symbol) {
  const base = symbol === 'MSFT' ? 523 : 270;
  const checkedAt = Date.now();
  const bars = Array.from({ length: 60 }, (_, index) => {
    const close = Number((base + index * 0.035 + Math.sin(index / 4) * 0.65).toFixed(2));
    const open = Number((close - Math.sin(index / 3) * 0.28).toFixed(2));
    const timestamp = new Date(checkedAt - (60 - index) * 60_000).toISOString();
    return {
      timestamp, open, high: Number((Math.max(open, close) + 0.18).toFixed(2)),
      low: Number((Math.min(open, close) - 0.18).toFixed(2)), close,
      volume: 1200 + index * 37, source: 'development_fixture',
    };
  });
  return {
    status: 'available', provider: 'development_fixture', feed: 'fixture',
    source: 'development_fixture', market: 'US', currency: 'USD',
    timezone: 'America/New_York', session: 'unknown', symbol, bars,
    checked_at: new Date(checkedAt).toISOString(), age_seconds: 60,
    reason: null, development_fixture: true,
  };
}

function metricGroup(task) {
  const dates = ['2026-10-02', '2026-10-09', '2026-10-16', '2026-10-23', '2026-10-30'];
  if (task === 'task3') {
    const samples = Array.from({ length: 20 }, (_, index) => {
      const target_trade_date = `2026-10-${String(index + 1).padStart(2, '0')}`;
      const actual = Number((336 + (index % 7) * 1.1).toFixed(2));
      const error = [-2.224, -0.216, 0.216, 2.224][index % 4];
      const prediction = Number((actual + error).toFixed(3));
      return { target_trade_date, actual, prediction, error: prediction - actual };
    });
    return {
      group_id: 'fixture-task3-advanc-intraday', symbol: 'ADVANC', task,
      horizon: 'intraday', model_version: 'fixture-task3-demo-v1',
      prediction_method: 'Development fixture', input_source: 'Synthetic', n: samples.length,
      rmse: 1.58, mae: 1.22, oosr2: 0.72, oosr2_reason: null,
      series: dates.map((target_trade_date, index) => ({
        target_trade_date, n: (index + 1) * 4, rmse: [1.8, 1.7, 1.65, 1.6, 1.58][index],
        mae: [1.4, 1.35, 1.3, 1.24, 1.22][index],
      })),
      scored_samples: samples, regression_sample_count: samples.length,
      error_histogram: { bins: [
        { from: '-3.0', to: '-1.5', count: 5 }, { from: '-1.5', to: '0', count: 5 },
        { from: '0', to: '1.5', count: 5 }, { from: '1.5', to: '3.0', count: 5 },
      ] },
    };
  }
  const scores = [0.6, 0.65, 0.7, 0.7, 0.75];
  return {
    group_id: `fixture-${task}-advanc-intraday`, symbol: 'ADVANC', task,
    horizon: 'intraday', model_version: `fixture-${task}-demo-v1`,
    prediction_method: 'Development fixture', input_source: 'Synthetic', n: 20,
    accuracy: scores.at(-1), balanced_accuracy: scores.at(-1),
    f1_positive: 0.737, f1_macro: 0.75,
    series: dates.map((target_trade_date, index) => ({
      target_trade_date, n: (index + 1) * 4, accuracy: scores[index],
      balanced_accuracy: scores[index], f1_positive: scores[index] - 0.013,
    })),
    confusion_matrix: { labels: ['Not Up', 'Up'], values: [[8, 2], [3, 7]] },
    support_by_class: { 'Not Up': 10, Up: 10 },
    predicted_distribution: { 'Not Up': 11, Up: 9 },
    recall_by_class: { 'Not Up': 0.8, Up: 0.7 },
    f1_by_class: { 'Not Up': 0.762, Up: 0.737 },
  };
}

function metricsFixture(url) {
  const query = new URL(url, window.location.href).searchParams;
  const selectedTask = query.get('task');
  const taskList = ['task2', 'task3'].includes(selectedTask)
    ? [selectedTask] : ['task2', 'task3'];
  const groups = taskList.map(metricGroup), group = groups[0];
  const pageSize = 5, totalRows = groups.length * 20;
  const page = Math.min(Math.max(1, Number(query.get('page')) || 1), totalRows / pageSize);
  const rows = Array.from({ length: totalRows }, (_, index) => {
    const rowGroup = groups[Math.floor(index / 20)], rowIndex = index % 20;
    const sample = rowGroup.task === 'task3' ? rowGroup.scored_samples[rowIndex] : null;
    const targetTradeDate = sample?.target_trade_date || ['2026-10-02', '2026-10-09', '2026-10-16', '2026-10-23', '2026-10-30'][rowIndex % 5];
    const actual = sample?.actual ?? rowIndex % 2;
    const prediction = sample?.prediction ?? (rowIndex + 1) % 2;
    return {
      eligible: true, reason: null, symbol: rowGroup.symbol, task: rowGroup.task,
      horizon: rowGroup.horizon, target_trade_date: targetTradeDate,
      prediction_id: `fixture-prediction-${index + 1}`, model_version: rowGroup.model_version,
      prediction_source: 'Development fixture', prediction_value: prediction, actual_value: actual,
      prediction_evidence: {
        issued_at: `${targetTradeDate}T08:45:00.000Z`, created_at: `${targetTradeDate}T08:45:02.000Z`,
        feature_cutoff_at: `${targetTradeDate}T08:44:00.000Z`, deadline_at: `${targetTradeDate}T09:00:00.000Z`,
        execution_mode: 'development_fixture', input_quality: 'healthy', audit_status: 'fixture only',
      },
    };
  });
  return {
    status: 'available', reason: null, complete: true,
    preview_label: FIXTURE_LABEL,
    window: { from: '2026-10-02', to: '2026-11-01' },
    actual_source: 'Development fixture', eligible_prediction_rule: 'Development fixture only',
    population_label: 'Development fixture · synthetic sample', scope: 'model',
    scored_counts: { peer_healthy: totalRows, peer_degraded: 0, fallback_healthy: 0, fallback_degraded: 0, baseline: totalRows },
    excluded: {}, diagnostic_cells: { peer_healthy: totalRows, peer_degraded: 0, fallback_healthy: 0, fallback_degraded: 0, baseline: totalRows },
    diagnostic_marginals: { fallback: 0, degraded: 0, fallback_and_degraded_overlap: 0 },
    outside_scope: 0, closed_recorded_slots: totalRows, actual_closed_slots: totalRows,
    actual_coverage: 1, evaluation_coverage: 1, scored_slots: totalRows, matched_slots: totalRows,
    groups, comparisons: [], detail_scored_total: totalRows, detail_ledger_total: totalRows,
    detail_pagination: { page, page_size: pageSize, total: totalRows, pages: totalRows / pageSize,
      has_more: page < totalRows / pageSize, rows: rows.slice((page - 1) * pageSize, page * pageSize) },
    read_counts: { prediction_rows: totalRows, outcome_rows: totalRows }, unresolved_record_count: 0,
    unresolved_reasons: {}, unresolved_record_scope: 'development_fixture',
    coverage_identity_complete: true, coverage_identity_scope: 'development_fixture',
    coverage_identity_limitation: null, persistence_evidence: 'development_fixture', delivery_verified: false,
    filter_options: { tasks: ['task2', 'task3'], symbols: ['ADVANC'],
      horizons: ['intraday'], scopes: ['model'], models: groups.map(item => item.model_version),
      sources: [...new Set(groups.map(item => item.input_source))] },
  };
}

function getDevelopmentFixture(url) {
  const parsed = new URL(url, window.location.href);
  if (parsed.pathname === '/api/metrics') return metricsFixture(parsed.href);
  if (parsed.pathname === '/api/us_market') {
    return usMarketFixture((parsed.searchParams.get('symbol') || 'AAPL').toUpperCase());
  }
  return null;
}

export { getDevelopmentFixture };
