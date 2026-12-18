"""Frozen scores, flexible scheduling and immutable feature admission."""
import importlib
import json
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
torch = pytest.importorskip('torch')
pytest.importorskip('torchvision')
from src.live_fetcher.prediction.batch_e_adapters import BUNDLES
sys.path.insert(0, str(BUNDLES / "task2_cnn_morning/peer_src"))
from task2.build_session_stft import MINUTE
from task2.session_cnn.predict_advanc_resnet50_shadow import predict, PACKAGE
def golden_fixture(golden: dict, case: dict) -> tuple[pd.DataFrame, pd.Series]:
    """Rebuild the synthetic CSV snapshot without depending on market data."""
    fixture = golden["fixture"]
    starts = pd.DatetimeIndex([stamp for start, count in fixture["blocks"]
                              for stamp in pd.date_range(start, periods=count, freq=MINUTE)])
    i = np.arange(len(starts), dtype=float)
    opening = 100.0 + i * 0.013 + 0.08 * np.sin(i / 4.0)
    close = opening + 0.02 * np.cos(i / 3.0)
    bars = pd.DataFrame({
        "symbol": "ADVANC", "timestamp": starts.map(lambda stamp: stamp.isoformat()),
        "bar_end": (starts + MINUTE).map(lambda stamp: stamp.isoformat()),
        "available_at": (starts + MINUTE).map(lambda stamp: stamp.isoformat()),
        "open": opening, "high": np.maximum(opening, close) + 0.02,
        "low": np.minimum(opening, close) - 0.02, "close": close,
        "is_complete": True, "is_imputed": False,
    })
    if "late_bar_end" in case:
        bars.loc[bars["bar_end"].eq(case["late_bar_end"]), "available_at"] = case["as_of"]
    return bars, pd.Series(fixture["calendar"], name="trade_date")

@pytest.mark.parametrize("index", [0, 2])
def test_original_feature_and_score_parity(index):
    golden=json.loads((PACKAGE/'golden_cases.json').read_text())
    case=golden['cases'][index]
    bars, calendar=golden_fixture(golden,case)
    cutoff=case['date']+('T09:29:00+07:00' if case['session']=='morning' else 'T12:59:00+07:00')
    torch.set_num_threads(1)
    out=predict(bars,calendar,date=case['date'],session=case['session'],as_of=case['as_of'],event_cutoff=cutoff,availability_cutoff=cutoff)
    assert out['status']==case['expected']['status']
    assert out['decision']==case['expected']['decision']
    if out['status']=='forecast':
        assert out['score_up']==pytest.approx(case['expected']['score_up'],abs=golden['score_absolute_tolerance'])


def test_morning_runs_early_late_without_using_same_day_prices():
    golden=json.loads((PACKAGE/'golden_cases.json').read_text()); case=golden['cases'][0]
    bars,calendar=golden_fixture(golden,case)
    torch.set_num_threads(1)
    args=dict(date=case['date'],session='morning')
    early=predict(bars,calendar,as_of=case['date']+'T06:00:00+07:00',**args)
    bars.loc[bars.timestamp.str.startswith(case['date']),['open','high','low','close']]=999
    late=predict(bars,calendar,as_of=case['date']+'T15:00:00+07:00',**args)
    assert early['status']==late['status']=='forecast'
    assert early['score_up']==late['score_up']


def test_central_adapter_returns_real_model_and_explicit_fallback(monkeypatch):
    from types import SimpleNamespace
    from src.live_fetcher.prediction.batch_e_adapters import Task2MorningResNetAdapter, Task2MorningAdapter
    from src.live_fetcher.prediction.model_adapters import Task2Result
    golden=json.loads((PACKAGE/'golden_cases.json').read_text()); case=golden['cases'][0]
    bars,calendar=golden_fixture(golden,case)
    prepared={'bars':bars,'calendar':calendar,'day':case['date'],
              'event_cutoff':case['as_of'],'receipt_cutoff':case['as_of']}
    adapter=Task2MorningResNetAdapter()
    out=adapter.predict(prepared,SimpleNamespace())
    assert out.model_metadata['actual_model']=='ADVANC_resnet50_close_to_close_ticket04'
    assert out.probability_up==pytest.approx(case['expected']['score_up'],abs=.001)
    prepared['bars']=bars.iloc[:0]
    monkeypatch.setattr(Task2MorningAdapter,'predict',lambda *args:Task2Result('Up',.6))
    out=adapter.predict(prepared,SimpleNamespace())
    assert out.label=='Up' and out.probability_up==.6
    assert out.model_metadata['actual_model']=='task2-signed-stft-shadow-v1'
    assert 'insufficient_observed_history' in out.input_warning


def test_tomorrow_task3_primary_is_registered_without_s50():
    from datetime import date
    from src.live_fetcher.prediction.batch_e_adapters import build_batch_e_registry, _load_task3_modules
    from src.live_fetcher.prediction.prediction_schedule import round_slots_for_date, load_round_policy
    policy=load_round_policy(); registry=build_batch_e_registry(policy)
    for slot in round_slots_for_date(date(2026,11,12),policy=policy):
        if slot.task=='task3' and slot.round=='morning':
            ready=registry.resolve(slot,policy)
            assert ready.state.value=='READY'
            assert ready.release.release_id=='task3-v9.2-morning-huber-lite-2026-11-11'
            assert all('S50' not in symbol for req in ready.release.inputs for symbol in req.symbols)
    _, model, _ = _load_task3_modules(BUNDLES/'task3_v9')
    assert model.PRIMARY['morning']=='huber_lite'


def test_tomorrow_resnet_is_admitted_by_actual_source_policy():
    from datetime import date
    from src.live_fetcher.prediction.batch_e_adapters import build_batch_e_registry
    from src.live_fetcher.prediction.source_policy import configure_registry, load_source_policy
    from src.live_fetcher.prediction.prediction_schedule import load_round_policy, round_slots_for_date
    policy=load_round_policy(); day=date(2026,11,12)
    registry=configure_registry(build_batch_e_registry(policy),policy,load_source_policy(),trade_date=day)
    slot=next(s for s in round_slots_for_date(day,policy=policy)
              if s.task=='task2' and s.round=='morning' and s.symbol=='ADVANC')
    ready=registry.resolve(slot,policy)
    assert ready.state.value=='READY'
    assert ready.release.release_id=='task2-advanc-resnet50-central-v1'
    assert ready.release.inputs[0].source=='yahoo_with_mt5_history'
