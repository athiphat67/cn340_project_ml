"""Prepare, verify, inspect or predict using explicitly frozen coursework bundles."""
import argparse
import json
from pathlib import Path
import joblib
import pandas as pd
from .io import read_json,load_signal_input
from .package import prepare,verify


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('prepare');p.add_argument('--config',default='configs/task2_evening_submission.yaml');p.add_argument('--archive-root',required=True);p.add_argument('--output',required=True)
    p=sub.add_parser('verify');p.add_argument('--package',required=True)
    p=sub.add_parser('results');p.add_argument('--package',required=True)
    p=sub.add_parser('predict');p.add_argument('--package',required=True);p.add_argument('--symbol',choices=['ADVANC','KBANK'],required=True);p.add_argument('--metadata',required=True);p.add_argument('--signals',required=True)
    args=parser.parse_args();root=Path(__file__).resolve().parents[3]
    if args.command=='prepare':result=prepare(args.config,args.archive_root,args.output)
    elif args.command=='verify':result=verify(args.package,root)
    elif args.command=='results':
        verify(args.package,root);m=read_json(Path(args.package)/'manifest.json');result={'status':m['status'],'models':m['models'],'independent_test':False}
    else:
        verify(args.package,root);folder=Path(args.package);manifest=read_json(folder/'manifest.json')
        item=next(m for m in manifest['models'] if m['symbol']==args.symbol);bundle=joblib.load(folder/item['bundle_file'])
        data,packs=load_signal_input(args.metadata,args.signals)
        if args.symbol=='ADVANC':from src.task2.afternoon_spectral_v10.predict import predict_bundle
        else:from src.task2.afternoon_calibration_v16.predict import predict_bundle
        # The wall clock is authoritative; no option to backdate a real prediction.
        from src.task2.afternoon.predict import check_completion_time
        now=pd.Timestamp.now(tz=bundle['timezone']);result=predict_bundle(bundle,packs,data,0,now)
        end=pd.Timestamp.now(tz=bundle['timezone']);check_completion_time(result,end,bundle['prediction_deadline_exclusive'],5.)
        result.update(created_at=end.isoformat(),selection_method='USER_FROZEN_AFTER_DEVELOPMENT_COMPARISON')
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
