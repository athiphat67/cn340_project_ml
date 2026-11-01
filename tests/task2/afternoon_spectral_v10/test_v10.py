import unittest
from pathlib import Path
from copy import deepcopy
import tempfile
import joblib
import numpy as np
import pandas as pd
import torch
import yaml
from src.task2.afternoon_spectral_v10.model import RandomBank, fit_models


class Tests(unittest.TestCase):
    def sample(self):
        s = yaml.safe_load(Path('configs/task2_afternoon_spectral_v10.yaml').read_text())
        s['seeds']=[340]; s['random_kernels']=20
        s['readout_C']=[.01]; s['candidate_ids']=['B_m5_control','head_C0','random_C0']
        s['training'].update(max_epochs=2, min_epochs=2, early_tail_minimum=10)
        rng=np.random.default_rng(6)
        d=pd.DataFrame(dict(trade_date=pd.date_range('2021-01-01',periods=80),target_up=[0,1]*40))
        p={'am5':dict(values=rng.normal(size=(80,2,31)).astype('float32'),mask=np.ones((80,31),bool),source_dates=pd.DatetimeIndex(d.trade_date))}
        return s,d,p

    def test_random_bank_determinism_mask_invariance_and_gaps(self):
        torch.set_num_threads(2)
        x=torch.randn(8,7,5,12); x[:,-1]=1; x[:,-1,:,3:5]=0
        b=RandomBank(30,20,[(3,1),(3,2),(5,1)],340)
        a=b.transform(x)
        poisoned=x.clone(); poisoned[:,:-1,:,3:5]=1e8
        np.testing.assert_array_equal(a,b.transform(poisoned))
        np.testing.assert_array_equal(a,RandomBank(30,20,[(3,1),(3,2),(5,1)],340).transform(x))
        x[:,-1]=0
        np.testing.assert_array_equal(b.transform(x),np.zeros_like(a))

    def test_future_poison_all_models_and_label_free_roundtrip(self):
        s,d,p=self.sample();a=fit_models(p,d,np.arange(60),s)
        other=deepcopy(p);other['am5']['values'][60:]=1e6
        changed=d.copy();changed.loc[60:,'target_up']=1
        b=fit_models(other,changed,np.arange(60),s)
        for name in a:
            np.testing.assert_array_equal(a[name].predict(p,d,np.arange(60,65)),b[name].predict(p,d,np.arange(60,65)))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'model.joblib';joblib.dump(a,path);loaded=joblib.load(path)
            for name in a:
                np.testing.assert_array_equal(a[name].predict(p,d,[70]),loaded[name].predict(p,d.drop(columns='target_up'),[70]))

    def test_random_features_are_nonconstant_and_seed_diverse(self):
        torch.set_num_threads(2)
        x=torch.randn(20,7,5,12);x[:,-1]=1
        a=RandomBank(30,20,[(3,1)],340).transform(x)
        b=RandomBank(30,20,[(3,1)],341).transform(x)
        self.assertGreater(a.std(0).max(),0)
        self.assertFalse(np.array_equal(a,b))


if __name__=='__main__':unittest.main()
