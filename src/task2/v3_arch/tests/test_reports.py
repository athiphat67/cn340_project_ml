"""T07 report tests: panels/gates render and the comparison MD builds."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from v3_arch import compare_reports, generate_reports
from v3_arch.config import load_config, get_section
from v3_arch.pipeline import assemble_symbol_dataset
from v3_arch.visualize import plot_data_diagnostics, plot_feature_report


@pytest.fixture(scope="module")
def rep_env(tmp_path_factory):
    from test_run_experiment import _write_test_config

    return _write_test_config(tmp_path_factory.mktemp("v3_reports"), "KBANK")


def test_diagnostics_and_feature_panels_write_files(rep_env):
    cfg = load_config(rep_env)
    sym = "KBANK"
    ds = assemble_symbol_dataset(cfg, sym)
    out = Path(get_section(cfg, "paths")["reports_dir"])
    diag = plot_data_diagnostics(ds, out)
    feat = plot_feature_report(ds, out)
    assert diag["symbol"] == sym
    assert diag["n_rows"] == len(ds["combine"].daily)
    assert "gate_stop" in feat
    for name in ("diagnostics_KBANK_30min.png", "feature_distributions_KBANK.png",
                 "feature_correlation_KBANK.png", "feature_violins_KBANK.png",
                 "flags_KBANK_30min.md", "flags_features_KBANK.md"):
        assert (out / name).exists(), name


def test_generate_all_returns_per_symbol_stop_reasons(rep_env):
    results = generate_reports.generate_all(str(rep_env))
    assert [r["symbol"] for r in results] == ["KBANK"]
    assert isinstance(results[0]["stop_reasons"], list)


def test_target_is_binary_up_down(rep_env):
    cfg = load_config(rep_env)
    ds = assemble_symbol_dataset(cfg, "KBANK")
    assert ds["combine"].target.dropna().nunique() == 2


def test_comparison_report_writes_md(rep_env):
    from v3_arch import run_experiment

    assert run_experiment.main(["--config", str(rep_env), "--symbol", "KBANK", "--model", "mlp", "--seed", "3", "--ensemble-size", "1"]) == 0
    out = compare_reports.build_comparison(str(rep_env))
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert "KBANK" in text
    assert "mlp" in text