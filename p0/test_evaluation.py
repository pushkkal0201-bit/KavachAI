import json

import pytest

from core import TextClassifier
from evaluation import evaluate_dataset, load_dataset


def fixture():
    return {
        "schema_version": 1, "version": "fixture-1", "source": "Synthetic test examples",
        "license": "CC0-1.0", "kind": "synthetic", "categories": ["risk"],
        "samples": [
            {"text": "Purple notebook", "split": "validation", "labels": {"risk": True}},
            {"text": "Green notebook", "split": "validation", "labels": {"risk": False}},
            {"text": "Purple pencil", "split": "test", "labels": {"risk": False}},
            {"text": "Green pencil", "split": "test", "labels": {"risk": True}},
        ],
    }


def test_report_uses_held_out_split_for_metrics_only(tmp_path):
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps(fixture()), encoding="utf-8")
    dataset, digest = load_dataset(path)
    classifier = TextClassifier(
        lambda text: [{"label": "risk", "score": 0.9 if text.startswith("Purple") else 0.1}]
    )
    report = evaluate_dataset(dataset, digest, classifier, "deterministic-fixture")
    assert report == evaluate_dataset(dataset, digest, classifier, "deterministic-fixture")
    risk = report["categories"]["risk"]
    assert risk["candidate_thresholds"] == {"review": 0.89, "block": 0.9}
    assert risk["held_out_metrics"]["block"]["fp"] == 1
    assert risk["held_out_metrics"]["block"]["fn"] == 1
    assert report["production_approved"] is False
    assert "Purple pencil" not in json.dumps(report)
    empty = evaluate_dataset(dataset, digest, TextClassifier(), "missing-model")
    assert empty["categories"]["risk"]["candidate_thresholds"] is None


def test_rejects_validation_test_overlap_without_echo(tmp_path):
    path = tmp_path / "fixture.json"
    data = fixture()
    data["samples"][2]["text"] = "  PURPLE  notebook  "
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="Dataset schema or split validation failed") as error:
        load_dataset(path)
    assert "notebook" not in str(error.value)


def test_ranking_metrics_handle_ties():
    from evaluation import ranking_metrics

    report = ranking_metrics([(0.8, True), (0.8, False), (0.1, False), (0.9, True)])
    assert report["auroc"] == 0.875
    assert report["auprc_average_precision"] == pytest.approx(5 / 6)
    assert report["brier_score"] == pytest.approx(0.175)
    assert [bin["count"] for bin in report["calibration"]] == [1, 2, 1]


def test_evaluation_api_persists_summary(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from fastapi.testclient import TestClient

    import main

    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'evaluation.db'}")
    monkeypatch.setenv("KAVACH_MODEL_VERSION", "fixture-v1")
    monkeypatch.setattr(main, "load_classifier", lambda _: TextClassifier(
        lambda text: [{"label": "risk", "score": 0.9 if text.startswith("Purple") else 0.1}],
    ))
    command.upgrade(Config("alembic.ini"), "head")
    with TestClient(main.app) as client:
        response = client.post("/v1/evaluations", json=fixture())
        assert response.status_code == 201
        data = response.json()
        assert data["sample_count"] == 4
        assert data["elapsed_seconds"] > 0
        assert data["report"]["model_revision"] == "fixture-v1"
        assert data["report"]["categories"]["risk"]["held_out_ranking"]["auroc"] == 0
        assert "Purple pencil" not in response.text
    with TestClient(main.app) as client:
        assert client.get(f"/v1/evaluations/{data['id']}").json() == data
        assert client.get("/v1/evaluations").json() == [data]
        comparison = client.get(f"/v1/evaluations/{data['id']}/compare/{data['id']}")
        assert comparison.status_code == 200
        assert comparison.json()["regressions"] == 0
        assert comparison.json()["production_approved"] is False
        for extension in ("json", "csv", "md", "html"):
            exported = client.get(f"/v1/evaluations/{data['id']}/export/{extension}")
            assert exported.status_code == 200
            assert "attachment" in exported.headers["Content-Disposition"]
            assert "risk" in exported.text
            assert "Purple pencil" not in exported.text


def test_synthetic_dataset_registration_and_bound_execution(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config
    from fastapi.testclient import TestClient

    import main
    from storage import evaluation_datasets
    from test_authorization import keyfile

    path, keys, _ = keyfile(tmp_path, "dataset-registry")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(path))
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'registry.db'}")
    monkeypatch.setenv("KAVACH_MODEL_VERSION", "fixture-v1")
    monkeypatch.setattr(main, "load_classifier", lambda _: TextClassifier(
        lambda text: [{"label": "risk", "score": 0.9 if text.startswith("Purple") else 0.1}],
    ))
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0026_policy_attribution")
    command.upgrade(cfg, "head")
    dataset = fixture()
    dataset["source"] = "https://example.invalid/data"
    body = {"dataset": dataset, "revision": "fixture-1",
            "license_url": "https://example.invalid/license", "review_reference": "synthetic-review"}
    root = "/v1/evaluations"
    engineer, auditor = keys["ml_engineer"], keys["auditor"]
    with TestClient(main.app) as client:
        assert client.post(root + "/datasets", headers=auditor, json=body).status_code == 403
        assert client.get(root + "/datasets", headers=keys["developer"]).status_code == 403
        record = client.post(root + "/datasets", headers=engineer, json=body).raise_for_status().json()
        digest = record["provenance"]["dataset_sha256"]
        assert record["split_counts"] == {"validation": 2, "test": 2}
        assert record["production_approved"] is False
        assert client.post(root + "/datasets", headers=engineer, json=body).json() == record
        assert client.post(root + "/datasets", headers=engineer,
                           json={**body, "revision": "changed"}).status_code == 409
        assert client.post(root + "/datasets", headers=engineer,
                           json={**body, "license_url": "http://example.invalid"}).status_code == 422
        assert client.post(root + "/datasets", headers=engineer,
                           json={**body, "dataset": {**dataset, "kind": "representative"}}).status_code == 422
        assert client.post(root, headers=engineer, params={"registered_digest": digest},
                           json={**dataset, "version": "changed"}).status_code == 409
        run = client.post(root, headers=engineer, params={"registered_digest": digest},
                          json=dataset).raise_for_status().json()
        assert run["report"]["registered_dataset"] == record
        assert run["report"]["dataset_sha256"] == digest
        second = {**body, "dataset": {**dataset, "version": "fixture-2"}}
        client.post(root + "/datasets", headers=engineer, json=second).raise_for_status()
        page = client.get(root + "/datasets", headers=auditor, params={"limit": 1}).raise_for_status().json()
        rest = client.get(root + "/datasets", headers=auditor,
                          params={"cursor": page["next_cursor"]}).raise_for_status().json()
        assert len(page["items"]) == len(rest["items"]) == 1
        assert rest["next_cursor"] is None
        with main.app.state.storage.engine.connect() as conn:
            stored = str(conn.execute(evaluation_datasets.select()).all())
        assert "Purple notebook" not in stored
