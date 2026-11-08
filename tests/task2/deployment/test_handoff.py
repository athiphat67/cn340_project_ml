from pathlib import Path
import shutil
import pandas as pd
import numpy as np
import pytest

pytest.importorskip("torch", reason="Install the deployment package requirements to run inference tests")

from src.task2.deployment.final_afternoon_v37_v40.predict import read_csv,predict
from src.task2.deployment.final_afternoon_v37_v40.features import admit_bars,market_features
from src.task2.deployment.final_afternoon_v37_v40.verify import verify

ROOT=Path('src/task2/deployment/final_afternoon_v37_v40')


def inputs():
    bars=read_csv(ROOT/'examples/bars.csv',['timestamp','bar_end','available_at'])
    markets={s:read_csv(ROOT/f'examples/{s}.csv',['available_at']) for s in ['SP500','NASDAQCOM','VIX']}
    return bars,markets


def test_golden_and_safety_boundaries():assert verify(ROOT)['status']=='PASS'


def test_late_receipt_is_excluded_and_numeric_flags_are_safe():
    bars,_=inputs();cutoff=pd.Timestamp('2025-02-27 12:30',tz='Asia/Bangkok');date=pd.Timestamp('2025-02-27')
    bars['is_complete']=bars.is_complete.astype(int);bars['is_imputed']=bars.is_imputed.astype(int)
    a=admit_bars(bars,date,['ADVANC'],cutoff);assert len(a)==150
    late=bars.copy();i=late.index[late.symbol.eq('ADVANC')][0];late.loc[i,'available_at']=cutoff+pd.Timedelta('1s')
    assert len(admit_bars(late,date,['ADVANC'],cutoff))==149


def test_unavailable_future_market_values_never_affect_context():
    _,markets=inputs();date=pd.Timestamp('2025-02-27');cutoff=date.tz_localize('Asia/Bangkok')+pd.Timedelta('12h30min')
    old,_=market_features(markets,date,'market_close',cutoff,False)
    poisoned={s:f.copy() for s,f in markets.items()}
    for s in ['SP500','NASDAQCOM']:
        extra=pd.DataFrame(dict(observed_date=['2025-02-27'],close=[1e99],available_at=pd.DatetimeIndex(['2025-02-28'],tz='Asia/Bangkok')))
        poisoned[s]=pd.concat([poisoned[s],extra],ignore_index=True)
    new,_=market_features(poisoned,date,'market_close',cutoff,False);np.testing.assert_array_equal(old,new)


def test_calendar_train_date_and_timezone_guards():
    bars,markets=inputs()
    with pytest.raises(ValueError):predict('ADVANC',bars,markets,'2025-02-27','2025-02-27 12:45',['2025-02-27'],ROOT)
    with pytest.raises(ValueError):predict('ADVANC',bars,markets,'2025-02-27','2025-02-27T12:45:00+07:00',['2025-02-28'],ROOT)
    with pytest.raises(ValueError):predict('ADVANC',bars,markets,'2025-02-25','2025-02-25T12:45:00+07:00',['2025-02-25'],ROOT)


def test_windows_crlf_checkout_keeps_model_json_hash_valid(tmp_path):
    from src.task2.deployment.final_afternoon_v37_v40.predict import load_model
    copy=tmp_path/'package';shutil.copytree(ROOT,copy)
    for p in copy.rglob('*'):
        if p.is_file() and p.suffix in ['.json','.csv','.py','.md','.txt']:
            p.write_bytes(p.read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))
    assert load_model('ADVANC',copy)['stage']=='FINAL_REFIT'


@pytest.mark.parametrize("score,expected_up", [(0.499,False),(0.50,True),(0.501,True)])
def test_advanc_user_threshold_boundary(monkeypatch,score,expected_up):
    import importlib
    inference=importlib.import_module("src.task2.deployment.final_afternoon_v37_v40.predict")
    monkeypatch.setattr(inference,"probability",lambda *args: np.array([score]))
    bars,markets=inputs()
    result=inference.predict("ADVANC",bars,markets,"2025-02-27","2025-02-27T12:45:00+07:00",["2025-02-27"],ROOT)
    assert result["threshold"]==0.50
    assert result["score_up"]==score
    assert result["predicted_up"] is expected_up
    assert result["prediction"]==("Up" if expected_up else "NotUp")
