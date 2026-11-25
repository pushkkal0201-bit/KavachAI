from intelligence import policy_decision

def test_uncalibrated():
    assert policy_decision({"risk":0},{"risk":.5})=="REVIEW"
