from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

def test_review_default():
    assert client.post("/v1/classify",json={"text":"hello"}).json()["decision"]=="REVIEW"

def test_invalid_input():
    assert client.post("/v1/classify",json={"text":""}).status_code==422
