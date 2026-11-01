import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
import numpy as np
import pandas as pd
from src.task2.evening_submission.package import freeze,metrics
from src.task2.evening_submission.io import load_signal_input,text_sha256
from src.task2.afternoon.predict import check_completion_time


class Tests(unittest.TestCase):
    def test_text_hash_survives_windows_checkout(self):
        with TemporaryDirectory() as tmp:
            a,b=Path(tmp)/'a.py',Path(tmp)/'b.py'
            a.write_bytes(b'x=1\ny=2\n');b.write_bytes(b'x=1\r\ny=2\r\n')
            self.assertEqual(text_sha256(a),text_sha256(b))

    def test_freeze_preserves_requested_estimator_and_original_threshold(self):
        model=SimpleNamespace(weights=[1,2,3]);choice={'id':'requested','threshold':1.01}
        source={'models':{'requested':model,'other':None},'settings':{'candidate_ids':['other','requested']},
                'selection':{'selected':{'id':'other'},'selected_policy':'other','candidates':[choice]}}
        result=freeze(source,'requested')
        self.assertIs(result['models']['requested'],model);self.assertEqual(result['selection']['selected']['threshold'],1.01)
        self.assertEqual(source['selection']['selected']['id'],'other');self.assertEqual(len(source['models']),2)
        self.assertEqual(result['submission_selection'],'USER_FROZEN_AFTER_DEVELOPMENT_COMPARISON')

    def test_accuracy_count_and_protected_dates(self):
        dates=pd.date_range('2023-09-01',periods=363);truth=np.r_[np.zeros(250,int),np.ones(113,int)];pred=np.zeros(363,int);pred[-2:]=1;pred[0]=1
        frame=pd.DataFrame({'trade_date':dates,'target_up':truth,'predicted_up':pred})
        result=metrics(frame);self.assertEqual(result['correct'],251);self.assertEqual(result['up_true'],2);self.assertEqual(result['up_false'],1)
        frame.loc[0,'trade_date']=pd.Timestamp('2025-02-26')
        with self.assertRaisesRegex(ValueError,'Protected'):metrics(frame)

    def test_interchange_rejects_labels_and_bad_shapes(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/'row.json';q=root/'signals.npz'
            p.write_text(json.dumps({'symbol':'ADVANC','trade_date':'2025-02-25','target_up':0}))
            with self.assertRaisesRegex(ValueError,'label-free'):load_signal_input(p,q)
            p.write_text(json.dumps({'symbol':'ADVANC','trade_date':'2025-02-25'}))
            np.savez(q,am5__source_dates=np.array(['2025-02-25'],dtype='datetime64[ns]'),am5__values=np.zeros((1,2,31)),am5__mask=np.ones((1,30),bool))
            with self.assertRaisesRegex(ValueError,'dimensions'):load_signal_input(p,q)

    def test_inference_completion_at_deadline_is_rejected(self):
        record={'created_at':'2026-11-02T12:59:00+07:00','trade_date':'2026-11-02'}
        check_completion_time(record,'2026-11-02T12:59:54+07:00','13:00:00',5.)
        with self.assertRaises(ValueError):check_completion_time(record,'2026-11-02T12:59:55+07:00','13:00:00',5.)


if __name__=='__main__':unittest.main()
