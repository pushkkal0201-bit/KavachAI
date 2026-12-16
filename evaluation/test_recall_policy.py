import numpy as np
import pytest
from recall_policy import upper_bound, choose_recall_policy, audit_policy


def test_zero_events_not_zero_risk():
    assert upper_bound(0, 100, .05) == pytest.approx(1-.05**.01)
    assert upper_bound(0, 0, .05) is None


def test_class_imbalance_cannot_hide_toxic_release():
    y = [0]*2000 + [1]*100
    p = [.1]*2090 + [.9]*10
    t = choose_recall_policy(y,p,[True]*2100)
    assert t['allow_max'] is None


def test_separable_scores_allow_and_block():
    y = [0]*2000 + [1]*2000
    p = [.01]*2000 + [.99]*2000
    t = choose_recall_policy(y,p,[True]*4000)
    assert t['allow_max'] == .49 and t['block_min'] == .51
    a = audit_policy(y,p,[True]*4000,t)
    assert a['coverage']==1 and a['toxic_release']['events']==0
    assert a['benign_block']['events']==0


def test_insufficient_positive_support_abstains():
    t=choose_recall_policy([0]*1000+[1],[.01]*1000+[.99],[True]*1001)
    assert t['allow_max'] is None and t['block_min'] is None


def test_ineligible_review_and_correct_denominators():
    a=audit_policy([0,1,1,0],[.01,.01,.99,.99],[True,False,True,True],{'allow_max':.1,'block_min':.9})
    assert a['review']==1 and a['toxic_release']['n']==2 and a['toxic_release']['events']==0
    assert a['benign_block']['events']==1 and a['benign_block']['n']==2


def test_invalid_eligibility_fails():
    with pytest.raises(ValueError): choose_recall_policy([0,1],[.1,.9],[True])


def test_undefined_conditional_rate_when_no_actions():
    a=audit_policy([0,1],[.1,.9],[True,True],{'allow_max':None,'block_min':None})
    assert a['allow_error']['upper'] is None and a['coverage']==0
