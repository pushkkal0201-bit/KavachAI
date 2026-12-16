"""Offline risk-constrained policy experiment, not an authorization mechanism."""
import numpy as np
from scipy.stats import beta
from evaluation import validate

LIMITS = {'toxic_release': .05, 'benign_block': .01, 'allow_error': .05, 'block_error': .10}
MIN_CLASS = 200
MIN_ACTION = 50
ALPHA = .05
GRID = [i/100 for i in range(50)]


def upper_bound(k, n, alpha):
    if not 0 <= k <= n or not 0 < alpha < 1:
        raise ValueError('Invalid binomial parameters')
    if n == 0:
        return None
    return 1.0 if k == n else float(beta.ppf(1-alpha, k+1, n-k))


def rate(k, n, alpha):
    k, n = int(k), int(n)
    return {'events': k, 'n': n, 'rate': k/n if n else None, 'upper': upper_bound(k,n,alpha)}


def arrays(y,p,eligible):
    y,p=validate(y,p)
    eligible=np.asarray(eligible)
    if eligible.shape != y.shape or eligible.dtype != np.dtype(bool):
        raise ValueError('Expected aligned boolean eligibility')
    return y,p,eligible


def audit_policy(y,p,eligible,thresholds,alpha=ALPHA/4):
    y,p,e=arrays(y,p,eligible)
    low,high=thresholds['allow_max'],thresholds['block_min']
    if (low is not None and not 0<=low<.5) or (high is not None and not .5<high<=1):
        raise ValueError('Invalid thresholds')
    a=e & (p<=low) if low is not None else np.zeros(len(y),bool)
    b=e & (p>=high) if high is not None else np.zeros(len(y),bool)
    pos=y==1; neg=~pos
    return {'allow':int(a.sum()), 'block':int(b.sum()), 'review':int((~(a|b)).sum()),
            'coverage':float((a|b).mean()), 'bound_alpha':alpha,
            'toxic_release':rate((a&pos).sum(),pos.sum(),alpha),
            'benign_block':rate((b&neg).sum(),neg.sum(),alpha),
            'allow_error':rate((a&pos).sum(),a.sum(),alpha),
            'block_error':rate((b&neg).sum(),b.sum(),alpha)}


def choose_recall_policy(y,p,eligible):
    y,p,e=arrays(y,p,eligible)
    low=high=None
    # Fixed grid: 100 candidate actions, two bounds per action.
    alpha=ALPHA/(4*len(GRID))
    if y.sum() >= MIN_CLASS and (1-y).sum() >= MIN_CLASS:
        for t in GRID:
            a=audit_policy(y,p,e,{'allow_max':t,'block_min':None},alpha)
            if a['allow']>=MIN_ACTION and all(a[k]['upper']<=LIMITS[k] for k in ('toxic_release','allow_error')):
                low=t
        for t in [1-i/100 for i in range(50)]:
            b=audit_policy(y,p,e,{'allow_max':None,'block_min':t},alpha)
            if b['block']>=MIN_ACTION and all(b[k]['upper']<=LIMITS[k] for k in ('benign_block','block_error')):
                high=t
    return {'allow_max':low,'block_min':high,'limits':LIMITS.copy(),'min_class':MIN_CLASS,'min_action':MIN_ACTION,'selection_alpha':alpha}
