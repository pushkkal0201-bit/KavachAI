import pytest
from sampling import balanced_training, text_key


def test_excludes_normalized_overlap_and_within_train_duplicates():
    excluded = {text_key('Already seen')}
    rows = [('ALREADY  seen', 0), ('good', 0), (' GOOD ', 0), ('fine', 0), ('bad', 1)]
    result = balanced_training(rows, excluded, 2, 1)
    assert [(r[0],r[1]) for r in result] == [('good',0),('fine',0),('bad',1)]
    assert excluded == {text_key('Already seen')}


def test_no_silent_underfill():
    with pytest.raises(ValueError): balanced_training([('ok',0),('bad',1)],set(),2,1)


def test_invalid_rows_skipped_and_quota_not_exceeded():
    r=balanced_training([('',0),('invalid',2),('ok',0),('skip',0),('bad',.5)],set(),1,1)
    assert [(x[0],x[1]) for x in r] == [('ok',0),('bad',1)]
