"""Label-free research inference with the inherited deadline and M5 date guard."""
import pandas as pd
from src.task2.afternoon_spectrogram_v4.predict import predict_bundle as base_predict


def predict_bundle(bundle, packs, data, index, created_at):
    name = bundle['selection']['selected']['id']
    if name not in bundle['settings']['candidate_ids']: raise ValueError('Unknown candidate')
    if 'am5' in bundle['models'][name].prep.spec['views']:
        source = pd.Timestamp(packs['am5']['source_dates'][index])
        if pd.isna(source) or source != pd.Timestamp(data.trade_date.iloc[index]):
            raise ValueError('M5 source must equal target date')
    record = base_predict(bundle, packs, data, index, created_at)
    record.update(candidate=bundle['selection']['selected_policy'], diagnostic_candidate=name)
    return record
