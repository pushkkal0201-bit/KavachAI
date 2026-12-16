import numpy as np
import pytest
from evaluation import fit_calibrator, logit, metrics, choose_thresholds, selective_metrics


def test_perfect_classification():
    r=metrics([0,1],[0,1])
    assert r['f1']==r['roc_auc']==r['average_precision']==1
    assert r['brier']==r['ece_15']==0


def test_calibration_is_monotonic():
    m=fit_calibrator([0,0,1,1],[.1,.2,.8,.9])
    assert np.diff(m.predict_proba(logit([.1,.5,.9]))[:,1]).min()>0


def test_selective_withholds_ineligible_and_tracks_errors():
    r=selective_metrics([0,1,0,1],[.1,.1,.9,.9],[1,0,1,1],{'allow_max':.2,'block_min':.8})
    assert (r['allow'],r['block'],r['review'])==(1,2,1)
    assert r['allow_error_rate']==0 and r['block_error_rate']==.5


def test_unsupported_thresholds_abstain():
    t=choose_thresholds([0,1],[.01,.99],[1,1],min_count=3)
    assert t['allow_max'] is None and t['block_min'] is None
    assert selective_metrics([0,1],[.01,.99],[1,1],t)['review']==2


def test_thresholds_use_only_eligible_examples():
    t=choose_thresholds([0,1,0,1],[.1,.1,.9,.9],[1,0,0,1],min_count=1)
    assert t['allow_max']==.49 and t['block_min']==.51

@pytest.mark.parametrize('p', [[float('nan'),.2],[-1,.3],[.3,2]])
def test_invalid_scores(p):
    with pytest.raises(ValueError): metrics([0,1],p)
