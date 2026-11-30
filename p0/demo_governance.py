"""Run the CPU-local KavachAI governance workflow with two disposable tenants."""

import argparse
import base64
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep

import httpx
from PIL import Image
from pydantic import SecretStr

ROOT = Path(__file__).resolve().parent
ROLE_ENTRIES = (("operator", "administrator"), ("approver", "administrator"),
                ("reviewer", "reviewer"), ("author", "policy_manager"))


def private_file(path: Path, data: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(data)


def tenant(directory: Path, ident: str, environment: dict[str, str]) -> tuple[dict, dict[str, str]]:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

    tokens = {name: secrets.token_urlsafe(32) for name, _ in ROLE_ENTRIES}
    role_file = directory / f"{ident}.json"
    private_file(role_file, json.dumps({
        "tenant": ident,
        "credentials": [
            {"principal": name, "role": role, "sha256": sha256(tokens[name].encode()).hexdigest()}
            for name, role in ROLE_ENTRIES
        ],
    }).encode())
    signing_file = directory / f"{ident}.pem"
    private_file(signing_file, Ed25519PrivateKey.generate().private_bytes(
        Encoding.PEM, PrivateFormat.PKCS8, NoEncryption(),
    ))
    database = f"sqlite:///{(directory / f'{ident}.db').as_posix()}"
    tenant_env = dict(environment, KAVACH_DATABASE_URL=database, KAVACH_ROLE_KEYFILE=str(role_file))
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=ROOT, env=tenant_env, check=True)
    from authorization import load_auth_policy
    from config import Settings
    from storage import Storage

    settings = Settings(database_url=SecretStr(database), role_keyfile=str(role_file))
    storage = Storage(settings)
    try:
        load_auth_policy(settings, storage.engine)
    finally:
        storage.close()
    config = {
        "database_url": database, "role_keyfile": str(role_file),
        "managed_identity": True, "identity_role_approval_required": True,
        "resource_governor": True, "job_worker": False, "policy_approval_required": True,
        "decision_signing_key_path": str(signing_file),
        "operator_key": secrets.token_urlsafe(32), "audit_key": secrets.token_urlsafe(32),
    }
    return config, tokens


@contextmanager
def serve(directory: Path, configurations: list[dict], first_key: str, environment: dict[str, str]):
    settings_file = directory / "gateway.json"
    private_file(settings_file, json.dumps(configurations).encode())
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    env = dict(environment, KAVACH_SHARED_SETTINGS_FILE=str(settings_file))
    with (directory / "gateway.log").open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "shared_tenants:create_app", "--factory",
             "--host", "127.0.0.1", "--port", str(port)], cwd=ROOT, env=env, stdout=log, stderr=log,
        )
        try:
            with httpx.Client(base_url=url, headers={"X-API-Key": first_key}) as client:
                deadline = monotonic() + 15
                while monotonic() < deadline and process.poll() is None:
                    try:
                        if client.get("/v1/status", timeout=0.25).is_success:
                            break
                    except httpx.TransportError:
                        pass
                    sleep(0.1)
                else:
                    raise RuntimeError("The disposable gateway did not start")
            yield url
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def require(condition: bool, step: str) -> None:
    if not condition:
        raise RuntimeError(f"Demo check failed: {step}")


def demo(url: str, tokens: list[dict[str, str]], operator_key: str, release_enabled: bool) -> dict:
    from kavachai import KavachClient

    first, second = tokens
    with KavachClient(url, first["operator"]) as admin, KavachClient(url, second["operator"]) as outsider:
        name = "demo-automation"
        admin.create_user(name, "developer")
        scopes = ["jobs:create", "jobs:read", "passports:create", "passports:read", "graph:read"]
        issued = admin.issue_credential(name, "Temporary demonstration", 900, scopes)
        with httpx.Client(base_url=url, headers={"X-API-Key": issued["token"]}) as limited:
            require(limited.post("/v1/moderate", json={"text": "A quiet garden."}).status_code == 403,
                    "scope denial")
            replacement = admin.rotate_credential(issued["id"], "Rotated demonstration", 900)
            require(limited.get("/v1/auth/whoami").status_code == 401, "prior credential invalidated")
        admin.set_resource_budget(pending_jobs=1)
        with KavachClient(url, replacement["token"]) as managed:
            job = managed.submit_job("The garden opens at eight.")
            require(managed.job_status(job)["status"] == "queued", "first job admitted")
            with httpx.Client(base_url=url, headers={"X-API-Key": replacement["token"]}) as limited:
                full = limited.post("/v1/jobs", json={"text": "An extra synthetic job."})
                require(full.status_code == 429 and full.json()["quota"] == "job_capacity", "tenant budget")
            with BytesIO() as pixels:
                Image.new("RGB", (16, 16), "teal").save(pixels, format="PNG")
                image = base64.b64encode(pixels.getvalue()).decode()
            passport = managed.create_decision({
                "text": "The library opens at eight.", "image": {"data": image},
                "guardrail": {"stage": "input", "text": "Please summarize the library schedule."},
                "privacy_text": "Contact person@example.test.",
            })
            ident = passport["id"]
            require(managed.verify_decision(ident)["status"] == "verified", "Ed25519 verification")
            require(bool(managed.safety_graph(ident)["nodes"]), "Safety Graph evidence")
        with httpx.Client(base_url=url) as api:
            reviewer = {"X-API-Key": first["reviewer"]}
            api.post(f"/v1/reviews/{passport['review_id']}/resolve", headers=reviewer,
                     json={"status": "approved", "reason_code": "policy_applies"}).raise_for_status()
            require(api.post(f"/v1/decisions/{ident}/replay", headers=reviewer).is_success, "decision replay")
            require(api.get(f"/v1/decisions/{ident}", headers={"X-API-Key": second["operator"]}).status_code == 404,
                    "cross-tenant direct lookup denied")
            author = {"X-API-Key": first["author"]}
            policy = api.post("/v1/policies", headers=author, json={
                "weights": {"possible_email": 8}, "escalation_threshold": 6,
            }).raise_for_status().json()
            simulated = api.post("/v1/risk/assess", headers=author, json={
                "policy_id": policy["id"], "signals": ["possible_email"],
            }).raise_for_status().json()
            require(simulated["priority"] == "escalated", "policy simulation")
            api.post(f"/v1/policies/{policy['id']}/approval", headers={
                "X-API-Key": first["approver"], "X-Operator-Key": operator_key,
            }, json={"status": "approved"}).raise_for_status()
        change = admin.request_role_change(name, "auditor", "least_privilege")
        with KavachClient(url, first["approver"]) as reviewer:
            reviewer.transition_role_change(change["id"], "approve", change["request_digest"])
        result = admin.transition_role_change(change["id"], "execute", change["request_digest"])
        require(result["status"] == "executed", "independent role review")
        require(admin.tenant_overview()["tenant"] != outsider.tenant_overview()["tenant"], "separate identities")
        require(admin.list_evaluations() == [], "initial evaluation inventory")
        require(admin.list_model_versions(operator_key) == [], "initial model registry")
        require(admin.list_deployments(operator_key) == [], "initial deployment inventory")
        audit = admin.audit_timeline(kind="identity")["items"]
        require(any(row["action"] == "role_change_executed" for row in audit), "role audit event")
        release = admin.release_evidence() if release_enabled else None
        if release:
            require(release["production_eligible"] is False, "production release remains blocked")
    return {
        "tenant_isolation": "verified", "scope_and_rotation": "verified", "resource_budget": "verified",
        "passport_signature": "verified", "safety_graph": "verified", "human_review_and_replay": "verified",
        "policy_simulation_and_approval": "verified", "role_approval_and_audit": "verified",
        "release_evidence": ({"image_id": release["image_id"], "blockers": release["blocker_count"],
                              "production_eligible": release["production_eligible"]}
                             if release else "no bundle supplied"),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-bundle", type=Path)
    parser.add_argument("--typescript", action="store_true")
    parser.add_argument("--onnx", action="store_true", help="Run the separate synthetic ONNX deployment exercise")
    args = parser.parse_args()
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith("KAVACH_") and key != "API_KEY"}
    with TemporaryDirectory(prefix="kavach-demo-") as temp:
        directory = Path(temp)
        left, left_keys = tenant(directory, "synthetic-library", environment)
        right, right_keys = tenant(directory, "synthetic-orchard", environment)
        if args.release_bundle:
            release = args.release_bundle.resolve(strict=True)
            runtime = json.loads((release / "image-runtime.json").read_text(encoding="utf-8"))
            left.update(release_evidence_directory=str(release), release_image_id=runtime["id"])
        with serve(directory, [left, right], left_keys["operator"], environment) as url:
            observed = demo(url, [left_keys, right_keys], left["operator_key"], bool(args.release_bundle))
            if args.typescript:
                test_env = dict(environment, KAVACH_SDK_IDENTITY_URL=url, KAVACH_SDK_IDENTITY_KEY=left_keys["operator"])
                subprocess.run(["npm", "test"], cwd=ROOT.parent / "sdk-typescript", env=test_env, check=True)
                observed["typescript_identity_sdk"] = "verified"
        if args.onnx:
            evidence = directory / "onnx-evidence.json"
            onnx_env = dict(environment, KAVACH_GUARDIAN_EVIDENCE=str(evidence),
                            HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
            subprocess.run([sys.executable, "-m", "pytest", "-q", "test_shadow.py"], cwd=ROOT, env=onnx_env, check=True)
            if not evidence.is_file():
                raise RuntimeError("ONNX exercise produced no evidence. Install the ONNX and signing profiles.")
            observed["separate_onnx_exercise"] = json.loads(evidence.read_text(encoding="utf-8"))
        print(json.dumps(observed, indent=2))


if __name__ == "__main__":
    main()
