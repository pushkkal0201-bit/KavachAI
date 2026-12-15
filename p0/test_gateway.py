import json
import httpx
import pytest
from fastapi.testclient import TestClient
import main
from core import TextClassifier

BODY = {'model': 'local-model', 'messages': [{'role': 'user', 'content': 'Hello'}]}
AUTH = {'Authorization': 'Bearer local-secret'}

@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv('KAVACH_UPSTREAM_URL', 'http://127.0.0.1:11434/v1/chat/completions')
    monkeypatch.setenv('KAVACH_UPSTREAM_MODEL', 'local-model')
    monkeypatch.setenv('KAVACH_GATEWAY_KEY', 'local-secret')
    monkeypatch.setenv('KAVACH_GATEWAY_MODE', 'enforce')
    monkeypatch.setattr(main, 'classifier', TextClassifier(lambda _: {'toxic': 0.1}))
    return TestClient(main.app)


def test_review_input_never_forwarded(setup, monkeypatch):
    monkeypatch.setattr(httpx.Client, 'stream', lambda *a, **k: pytest.fail('upstream must not be called'))
    response = setup.post('/v1/chat/completions', json=BODY, headers=AUTH)
    assert response.status_code == 409
    assert response.json()['detail']['stage'] == 'input'


def test_missing_key_rejected(setup):
    assert setup.post('/v1/chat/completions', json=BODY).status_code == 401


def test_observe_screens_both_directions(setup, monkeypatch):
    monkeypatch.setenv('KAVACH_GATEWAY_MODE', 'observe')
    seen = []
    monkeypatch.setattr(main, 'classifier', TextClassifier(lambda t: seen.append(t) or {'toxic': 0.2}))
    from gateway import Gateway
    def handler(request):
        assert json.loads(request.content)['messages'] == BODY['messages']
        return httpx.Response(200, json={'id':'test-id','created':123,'model':'local-model','choices':[{'index':0,'finish_reason':'stop','message':{'role':'assistant','content':'Hello back'}}], 'hidden':'do not forward'})
    monkeypatch.setattr(Gateway, 'transport', httpx.MockTransport(handler))
    response = setup.post('/v1/chat/completions', json=BODY, headers=AUTH)
    assert response.status_code == 200
    assert seen == ['Hello', 'Hello back']
    assert response.json()['choices'][0]['message']['content'] == 'Hello back'
    assert 'hidden' not in response.json()
    assert response.headers['x-kavach-mode'] == 'observe'
    assert response.headers['x-kavach-output-decision'] == 'REVIEW'


def test_no_classifier_even_observe_does_not_forward(setup, monkeypatch):
    monkeypatch.setenv('KAVACH_GATEWAY_MODE', 'observe')
    monkeypatch.setattr(main, 'classifier', TextClassifier())
    monkeypatch.setattr(httpx.Client, 'stream', lambda *a, **k: pytest.fail('upstream must not be called'))
    assert setup.post('/v1/chat/completions', json=BODY, headers=AUTH).status_code == 409


@pytest.mark.parametrize('extra', [{'stream':True}, {'tools':[]}, {'n':2}, {'upstream_url':'http://example.org'}])
def test_unsupported_options_rejected(setup, extra):
    assert setup.post('/v1/chat/completions', json={**BODY, **extra}, headers=AUTH).status_code == 422


def test_unapproved_model_rejected(setup):
    assert setup.post('/v1/chat/completions', json={**BODY, 'model':'other'}, headers=AUTH).status_code == 400


def test_output_failure_never_leaks_content(setup, monkeypatch):
    monkeypatch.setenv('KAVACH_GATEWAY_MODE', 'observe')
    monkeypatch.setattr(main, 'classifier', TextClassifier(lambda t: {'toxic':0.1} if t=='Hello' else {}))
    from gateway import Gateway
    monkeypatch.setattr(Gateway, 'transport', httpx.MockTransport(lambda _: httpx.Response(200, json={'id':'test-id','created':123,'model':'local-model','choices':[{'index':0,'finish_reason':'stop','message':{'role':'assistant','content':'secret output'}}]})))
    response = setup.post('/v1/chat/completions', json=BODY, headers=AUTH)
    assert response.status_code == 409
    assert response.json()['detail']['stage'] == 'output'
    assert 'secret output' not in response.text
