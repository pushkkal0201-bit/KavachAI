import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from main import app
from test_authorization import keyfile
from test_security_report import evidence


def write_bundle(directory, started_at=None):
    scan, sbom = evidence()
    image = scan["Metadata"]["ImageID"]
    layers = ["sha256:" + "b" * 64]
    scan["Metadata"]["DiffIDs"] = layers
    scan["CreatedAt"] = (started_at or datetime.now(timezone.utc)).isoformat()
    documents = {
        "container-scan.json": scan,
        "container-sbom.cdx.json": sbom,
        "image-runtime.json": {"id": image, "bytes": 9000, "user": "10001", "layers": layers},
        "runtime-package-inventory.json": {"os_packages": {"example": "1"}, "installed": []},
    }
    for name, document in documents.items():
        (directory / name).write_text(json.dumps(document), encoding="utf-8")
    return image


def test_release_evidence_fails_closed_and_checks_named_audit_roles(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config

    path, keys, _ = keyfile(tmp_path, "release-fixture")
    image = write_bundle(tmp_path)
    monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'release.db'}")
    monkeypatch.setenv("KAVACH_ROLE_KEYFILE", str(path))
    monkeypatch.setenv("KAVACH_JOB_WORKER", "false")
    monkeypatch.setenv("KAVACH_RELEASE_EVIDENCE_DIRECTORY", str(tmp_path))
    monkeypatch.setenv("KAVACH_RELEASE_IMAGE_ID", image)
    command.upgrade(Config("alembic.ini"), "head")
    url = "/v1/release-evidence"
    with TestClient(app) as api:
        assert api.get(url, headers=keys["developer"]).status_code == 403
        report = api.get(url, headers=keys["auditor"]).raise_for_status().json()
        assert report["image_id"] == image
        assert report["blocker_count"] == 2 and report["fix_count"] == 1
        assert report["gates"]["security"] == "blocked" and report["production_eligible"] is False
        assert report["findings"][0]["runtime_attribution"] == "confirmed_installed"
        write_bundle(tmp_path, datetime.now(timezone.utc) - timedelta(days=14))
        assert api.get(url, headers=keys["auditor"]).status_code == 503
        write_bundle(tmp_path)
        runtime = tmp_path / "image-runtime.json"
        document = json.loads(runtime.read_text())
        document["id"] = "sha256:" + "c" * 64
        runtime.write_text(json.dumps(document))
        assert api.get(url, headers=keys["auditor"]).status_code == 503


def test_cosign_verifier_rejects_unpinned_binary(tmp_path):
    import pytest

    from artifact_verification import verify

    executable = tmp_path / "untrusted"
    executable.write_bytes(b"not the digest-pinned verifier")
    with pytest.raises(ValueError, match="binary digest"):
        verify(executable, "image", "example.invalid/project/image@sha256:" + "a" * 64)
