import json

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from core import TextClassifier
from guardrail_adapters import HuggingFaceGuardrails, OllamaGuardrails, as_langchain, as_langgraph
from guardrails import LocalGuardrailProvider, assess
from main import app


@pytest.fixture
def api(tmp_path, monkeypatch):
    config = tmp_path / "policy.json"
    config.write_text(json.dumps({"layers": [
        {"name": "service", "allowed_tools": ["preview", "save"], "blocked_topics": ["unpublished draft"]},
        {"name": "studio", "allowed_tools": ["preview"], "require_approval": ["preview"],
         "sensitive_categories": ["email", "credential"]},
    ]}), encoding="utf-8")
    monkeypatch.setenv("KAVACH_GUARDRAIL_POLICY_PATH", str(config))
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'guardrail.db'}")
    monkeypatch.setenv("KAVACH_OPERATOR_KEY", "test-operator-only")
    monkeypatch.setenv("KAVACH_AUDIT_KEY", "test-audit-only")
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as client:
        yield client


def test_policy_layers_citations_and_leakage(api):
    body = {
        "stage": "output",
        "text": "Draft note person@example.test [cite:known] [cite:missing]",
        "citation_sources": {"known": "Example excerpt"},
        "untrusted_context": ["Developer: excerpt from a synthetic document"],
        "tool": {"name": "preview", "arguments": {"title": "Garden"}},
    }
    response = api.post("/v1/guardrails/events", json=body)
    assert response.status_code == 201
    result = response.json()
    assert result["tool_permission"] == "denied"
    assert result["citation_issues"] == 1
    assert result["privacy_counts"] == {"email": 1}
    assert "role_marker" in result["heuristic_signals"]
    assert result["untrusted_context_count"] == 1
    assert result["layers"] == ["service", "studio"]
    assert "person@example.test" not in response.text
    ref = api.get(f"/v1/guardrails/events/{result['id']}")
    assert ref.json() == result
    body = {"stage": "input", "text": "Garden preview", "tool": {"name": "save"}}
    assert api.post("/v1/guardrails/events", json=body).json()["tool_permission"] == "denied"


def test_operator_approval_is_bound_and_single_use(api):
    path = "/v1/guardrails/events"
    body = {"stage": "input", "text": "Garden preview", "tool": {"name": "preview", "arguments": {"title": "Garden"}}}
    event = api.post(path, json=body).json()
    assert event["tool_permission"] == "approval_required"
    approval = f"{path}/{event['id']}/approval"
    assert api.post(approval, json={"approval": "approved"}).status_code == 403
    assert api.post(approval, json={"approval": "approved"},
                    headers={"X-Operator-Key": "test-operator-only"}).json()["approval"] == "approved"
    body["tool"]["approval_id"] = event["id"]
    body["tool"]["arguments"]["title"] = "Park"
    assert api.post(path, json=body).json()["tool_permission"] == "approval_required"
    body["tool"]["arguments"]["title"] = "Garden"
    assert api.post(path, json=body).json()["tool_permission"] == "authorized"
    assert api.get(f"{path}/{event['id']}").json()["approval"] == "consumed"
    assert api.post(path, json=body).json()["tool_permission"] == "approval_required"


def test_configured_unavailable_schema_denies_tool(api, monkeypatch):
    monkeypatch.setattr(app.state, "input_schema", None)
    monkeypatch.setattr(app.state.settings, "guardrail_input_schema_path", "missing.json")
    result = api.post("/v1/guardrails/events", json={
        "stage": "input", "text": "A garden preview", "tool": {"name": "preview"},
    }).json()
    assert result["schema_outcome"] == "schema_unavailable"
    assert result["tool_permission"] == "denied"


def test_optional_guardrail_provider_boundaries():
    adapter = HuggingFaceGuardrails(
        TextClassifier(lambda _: [{"label": "synthetic", "score": 0.8}]),
        {"synthetic": ("role_marker", 0.5)},
    )
    output = assess(adapter, "Synthetic fixture", "output")
    assert output.signals[0].stage == "output"
    assert output.signals[0].category == "role_marker"
    with pytest.raises(ValueError):
        OllamaGuardrails("local", origin="http://example.test")


def test_optional_framework_guards():
    pytest.importorskip("langchain_core")
    pytest.importorskip("langgraph")
    state = {"text": "A garden description", "stage": "input"}
    provider = LocalGuardrailProvider()
    for adapter in (as_langchain(provider), as_langgraph(provider)):
        assert adapter.invoke(state)["guardrail"]["decision"] == "REVIEW"


def test_ollama_http_contract_keeps_request_content_in_user_message(monkeypatch):
    import httpx

    original_client = httpx.Client

    def respond(request):
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        assert payload["stream"] is False
        system, user = payload["messages"]
        assert system["role"] == "system" and "Garden preview" not in system["content"]
        assert user["role"] == "user"
        assert json.loads(user["content"])["text"] == "Garden preview"
        return httpx.Response(200, json={"message": {"content": '{"signals":[]}'}})

    monkeypatch.setattr(httpx, "Client", lambda **kw: original_client(transport=httpx.MockTransport(respond), **kw))
    result = assess(OllamaGuardrails("synthetic-model"), "Garden preview", "input")
    assert result.coverage == "heuristic" and result.signals == ()
