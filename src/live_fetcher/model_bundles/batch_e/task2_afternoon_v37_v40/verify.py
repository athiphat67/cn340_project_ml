"""Standalone golden-case and boundary verification; no pytest or training required."""
import json,tempfile,shutil
from pathlib import Path
import pandas as pd
if __package__:
    from .predict import predict,read_csv,load_model,digest
else:
    from predict import predict,read_csv,load_model,digest


def verify(package=None):
    root=Path(package or Path(__file__).parent).resolve();g=json.loads((root/'tests/golden_cases.json').read_text(encoding='utf-8'))
    bars=read_csv(root/'examples/bars.csv',['timestamp','bar_end','available_at'])
    markets={s:read_csv(root/f'examples/{s}.csv',['available_at']) for s in ['SP500','NASDAQCOM','VIX']}
    calendar=pd.read_csv(root/'examples/calendar.csv').trade_date;checks=[]
    manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
    for name,value in manifest['file_sha256'].items():
        if digest(root/name)!=value:raise AssertionError('Package file hash mismatch: '+name)
    for case in g['cases']:
        result=predict(case['symbol'],bars,markets,case['date'],case['as_of'],calendar,root);expected=case['expected']
        for k,v in expected.items():
            if k in ['score_up','probability_up']:
                assert abs(result[k]-v)<=g['absolute_probability_tolerance'],(case['id'],k,result[k],v)
            else:assert result[k]==v,(case['id'],k)
        checks.append(case['id'])
        # Removing all post-cutoff poison must leave the same result.
        early=bars.loc[bars.bar_end.dt.tz_convert('Asia/Bangkok').dt.strftime('%H:%M').le('12:30')]
        assert predict(case['symbol'],early,markets,case['date'],case['as_of'],calendar,root)==result
        checks.append(case['id']+'_future_poison_excluded')
    date=g['cases'][0]['date'];asof=g['cases'][0]['as_of']
    assert predict('ADVANC',bars.loc[bars.symbol.ne('ADVANC')],markets,date,asof,calendar,root)['status']=='no_signal';checks.append('missing_target')
    assert predict('ADVANC',bars,markets,date,date+'T13:00:00+07:00',calendar,root)['status']=='no_signal';checks.append('deadline')
    assert predict('ADVANC',bars,markets,date,date+'T12:29:00+07:00',calendar,root)['status']=='no_signal';checks.append('early_decision')
    for label,poisoned in [('future_label',bars.assign(official_close=0)),('duplicate',pd.concat([bars,bars.iloc[:1]],ignore_index=True))]:
        try:predict('ADVANC',poisoned,markets,date,asof,calendar,root)
        except ValueError:checks.append(label)
        else:raise AssertionError('Boundary did not reject: '+label)
    with tempfile.TemporaryDirectory() as t:
        copy=Path(t)/'package';shutil.copytree(root,copy)
        with (copy/'models/ADVANC_afternoon.npz').open('ab') as f:f.write(b'corrupt')
        try:load_model('ADVANC',copy)
        except ValueError:checks.append('tamper')
        else:raise AssertionError('Model hash guard did not reject tamper')
    result=dict(status='PASS',checks=checks,synthetic_golden_cases=len(g['cases']),probability_tolerance=g['absolute_probability_tolerance'])
    print(json.dumps(result));return result


if __name__=='__main__':verify()
