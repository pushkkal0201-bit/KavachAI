import json
import os
from pathlib import Path
from statistics import median
from time import perf_counter, time

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from decision_delivery import enqueue
from main import app
from storage import artifact_audit
from test_authorization import keyfile


def test_persisted_activity_audit_and_delivery_projections(tmp_path, monkeypatch):
    path, keys, _ = keyfile(tmp_path, "activity-fixture")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(path))
    monkeypatch.setenv("KAVACH_DATABASE_URL", os.getenv(
        "KAVACH_ACTIVITY_TEST_DATABASE", f"sqlite:///{tmp_path / 'activity.db'}",
    ))
    monkeypatch.setenv("KAVACH_OPERATOR_KEY", "fixture-operator")
    monkeypatch.setenv("KAVACH_AUDIT_KEY", "fixture-audit")
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(app) as client:
        developer = keys["developer"]
        auditor = keys["auditor"]
        admin = {**keys["administrator"], "X-Operator-Key": "fixture-operator"}
        records = []
        for value in ("Garden bench", "Library path"):
            records.append(client.post("/v1/decisions", headers=developer, json={"text": value}).raise_for_status().json())
        client.post(f"/v1/reviews/{records[0]['review_id']}/resolve",
                    headers=keys["reviewer"], json={"status": "approved"}).raise_for_status()
        client.post("/v1/models", headers=admin, json={
            "sha256": "a" * 64, "source": "https://example.invalid/model", "revision": "fixture",
            "license": "CC0-1.0", "format": "onnx",
        }).raise_for_status()
        with app.state.storage.engine.begin() as conn:
            enqueue(conn, "https://example.invalid/private-destination", records[0]["id"], records[0]["review_id"], time())
        first = client.get("/v1/activity", headers=developer,
                           params={"modality": "text", "limit": 1, "decision": "REVIEW"}).raise_for_status().json()
        second = client.get("/v1/activity", headers=developer, params={
            "modality": "text", "limit": 1, "before": first["next_cursor"],
        }).raise_for_status().json()
        assert [first["items"][0]["id"], second["items"][0]["id"]] == [record["id"] for record in reversed(records)]
        assert second["next_cursor"] is None and "Garden bench" not in str(second)
        assert client.get("/v1/activity", headers=developer, params={"modality": "image"}).json()["items"] == []
        assert client.get("/v1/activity", headers=developer, params={"before": "nan,abc"}).status_code == 422
        assert client.get("/v1/activity", headers=developer, params={"start": 5, "end": 4}).status_code == 422
        assert client.get("/v1/audit-timeline", headers=developer).status_code == 403
        events = client.get("/v1/audit-timeline", headers=auditor).raise_for_status().json()["items"]
        assert events[0]["kind"] == "artifact" and events[0]["integrity"] == "verified"
        assert events[1]["kind"] == "review" and events[1]["actor"] == "reviewer-fixture"
        with app.state.storage.engine.begin() as conn:
            conn.execute(artifact_audit.update().values(signature="0" * 64))
        result = client.get("/v1/audit-timeline", headers=auditor, params={"kind": "artifact"}).raise_for_status().json()
        assert result["items"][0]["integrity"] == "invalid"
        integration = client.get("/v1/integrations", headers=auditor).raise_for_status().json()
        assert integration["deliveries"][0]["status"] == "queued"
        assert "private-destination" not in str(integration)
        assert client.get("/v1/integrations", headers=developer).json()["deliveries"] == []

        if target := os.getenv("KAVACH_ACTIVITY_BENCHMARK"):
            from platform import python_version

            measures = {}
            for endpoint, headers in [
                ("/v1/activity?modality=text", developer),
                ("/v1/audit-timeline", auditor),
                ("/v1/integrations", auditor),
            ]:
                samples = []
                for _ in range(20):
                    started = perf_counter()
                    client.get(endpoint, headers=headers).raise_for_status()
                    samples.append(round(1000 * (perf_counter() - started), 3))
                measures[endpoint] = {"samples_ms": samples, "median_ms": median(samples)}
            Path(target).write_text(json.dumps({
                "workload": "In-process HTTP test client, two benign passports, two audit records, one delivery",
                "database": app.state.storage.engine.dialect.name, "python": python_version(),
                "measurements": measures,
            }, indent=2) + "\n", encoding="utf-8")
