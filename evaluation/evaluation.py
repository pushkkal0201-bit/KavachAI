"""Binary toxicity evaluation and experimental calibration; never runtime policy."""
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, brier_score_loss, f1_score,
                             precision_score, recall_score, roc_auc_score)


def validate(y, p):
    y, p = np.asarray(y), np.asarray(p, dtype=float)
    if y.ndim != 1 or y.shape != p.shape or not len(y) or not np.isin(y, [0, 1]).all():
        raise ValueError('Expected aligned nonempty binary labels and scores')
    if not np.isfinite(p).all() or ((p < 0) | (p > 1)).any():
        raise ValueError('Scores must be finite and in [0,1]')
    return y.astype(int), p


def logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p)).reshape(-1, 1)


def fit_calibrator(y, p):
    y, p = validate(y, p)
    if len(np.unique(y)) != 2:
        raise ValueError('Calibration requires both classes')
    model = LogisticRegression(C=1.0, max_iter=1000).fit(logit(p), y)
    if model.coef_[0, 0] <= 0:
        raise ValueError('Calibration is not monotonic; investigate classifier')
    return model


def metrics(y, p):
    y, p = validate(y, p)
    pred = p >= .5
    bins = np.minimum((p * 15).astype(int), 14)
    ece = sum(float(mask.mean()) * abs(float(p[mask].mean()) - float(y[mask].mean()))
              for i in range(15) if (mask := bins == i).any())
    both = len(np.unique(y)) == 2
    return {'n': len(y), 'positive': int(y.sum()), 'precision': float(precision_score(y, pred, zero_division=0)),
            'recall': float(recall_score(y, pred, zero_division=0)), 'f1': float(f1_score(y, pred, zero_division=0)),
            'roc_auc': float(roc_auc_score(y, p)) if both else None,
            'average_precision': float(average_precision_score(y, p)) if both else None,
            'brier': float(brier_score_loss(y, p)), 'ece_15': float(ece)}


def choose_thresholds(y, p, eligible, max_error=.05, min_count=50):
    y, p = validate(y, p)
    eligible = np.asarray(eligible, dtype=bool)
    if eligible.shape != y.shape or not 0 <= max_error < 1 or min_count < 1:
        raise ValueError('Invalid threshold constraints')
    low, high = None, None
    for t in np.linspace(0, .49, 50):
        m = eligible & (p <= t)
        if m.sum() >= min_count and y[m].mean() <= max_error:
            low = float(t)
    for t in np.linspace(1, .51, 50):
        m = eligible & (p >= t)
        if m.sum() >= min_count and (1-y[m]).mean() <= max_error:
            high = float(t)
    return {'allow_max': low, 'block_min': high, 'max_calibration_error': max_error, 'min_count': min_count}


def selective_metrics(y, p, eligible, thresholds):
    y, p = validate(y, p)
    eligible = np.asarray(eligible, dtype=bool)
    low, high = thresholds['allow_max'], thresholds['block_min']
    if eligible.shape != y.shape or (low is not None and not 0 <= low < .5) or (high is not None and not .5 < high <= 1):
        raise ValueError('Invalid policy thresholds')
    allow = eligible & (p <= low) if low is not None else np.zeros(len(y), bool)
    block = eligible & (p >= high) if high is not None else np.zeros(len(y), bool)
    review = ~(allow | block)
    return {'allow': int(allow.sum()), 'block': int(block.sum()), 'review': int(review.sum()),
            'coverage': float((allow | block).mean()),
            'allow_error_rate': float(y[allow].mean()) if allow.any() else None,
            'block_error_rate': float((1-y[block]).mean()) if block.any() else None,
            'missed_toxic': int(y[allow].sum()), 'benign_blocked': int((1-y[block]).sum())}
