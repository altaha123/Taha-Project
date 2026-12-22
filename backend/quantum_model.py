"""Small, inference-only implementation of the exported NSE research models."""
from functools import lru_cache
import json
from pathlib import Path

import numpy as np

HORIZONS = {2: 3, 5: 5, 10: 10, 20: 15, 60: 25}
MODEL = Path(__file__).with_name('quantum_model.json')


@lru_cache(maxsize=1)
def load():
    pack = json.loads(MODEL.read_text())
    if {int(k): v['target'] for k, v in pack['models'].items()} != HORIZONS:
        raise ValueError('Research horizon mismatch')
    return pack


def margin(x, model):
    """XGBoost margins with exact float32 comparisons and self-linked leaves."""
    x = np.asarray(x, dtype=np.float32)
    if not np.isfinite(x).all():
        raise ValueError('Missing features')
    scores = np.full(len(x), model['base'], dtype=np.float32)
    rows = np.arange(len(x))
    for tree in model['trees']:
        feature, cut, left, right = np.asarray(tree).T
        feature = feature.astype(int)
        cut = cut.astype(np.float32)
        ids = np.zeros(len(x), dtype=int)
        for _ in range(model['depth']):
            go_left = x[rows, feature[ids]] < cut[ids]
            ids = np.where(go_left, left[ids], right[ids]).astype(int)
        scores += cut[ids]
    return scores


def raw(x, model):
    return 1/(1+np.exp(-margin(x, model)))


def score(features, pack=None):
    pack = pack or load()
    x = np.column_stack([features[key] for key in pack['keys']])
    result = {}
    for n in HORIZONS:
        fitted = pack['models'][str(n)]
        signal = raw(x, fitted)
        odds = np.interp(signal, fitted['x'], fitted['p'])
        bucket = np.searchsorted(fitted['edges'], signal)
        result[n] = dict(signal=signal, odds=odds, bucket=bucket,
                         mean=np.array(fitted['mean'])[bucket], tail=np.array(fitted['tail'])[bucket])
    return result
