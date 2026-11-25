from core import TextClassifier

def test_uncalibrated_model():
    assert TextClassifier(lambda text:[{"label":"safe","score":.99}]).classify("hello")["decision"]=="REVIEW"
