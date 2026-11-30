"""Exercise the operations dashboard against a live, migrated local API."""
import hashlib
import json
import io
import os
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from PIL import Image

playwright = pytest.importorskip("playwright.sync_api")
API_KEY = "local-browser-test-key"


@pytest.fixture
def api(tmp_path, request):
    env = {key: value for key, value in os.environ.items() if not key.startswith("KAVACH_")}
    env.update(
        KAVACH_DATABASE_URL=f"sqlite:///{(tmp_path / 'dashboard.db').as_posix()}",
        API_KEY=API_KEY,
        KAVACH_JOB_WORKER="true",
    )
    credentials = {"X-API-Key": API_KEY}
    mode = getattr(request, "param", None)
    if mode in {"lifecycle", "guardian", "identity", "session", "identity-center", "release", "policy"}:
        from test_authorization import keyfile

        role_file, tokens, expired = keyfile(tmp_path, "browser-lifecycle")
        env.update(KAVACH_ROLE_KEYFILE=str(role_file), KAVACH_MODEL_ARTIFACT_DIRECTORY=str(tmp_path),
                   KAVACH_OPERATOR_KEY="browser-test-operator", KAVACH_AUDIT_KEY="browser-test-audit")
        role = "ml_engineer" if mode == "lifecycle" else "administrator"
        credentials = {**tokens[role], "X-Operator-Key": "browser-test-operator"}
        if mode in {"identity", "session", "identity-center"}:
            env["KAVACH_MANAGED_IDENTITY"] = "true"
        if mode == "identity-center":
            second_admin = secrets.token_urlsafe(32)
            policy = json.loads(role_file.read_text(encoding="utf-8"))
            policy["credentials"].append({
                "principal": "independent-operator", "role": "administrator",
                "sha256": hashlib.sha256(second_admin.encode()).hexdigest(),
            })
            role_file.write_text(json.dumps(policy), encoding="utf-8")
            env.update(KAVACH_RESOURCE_GOVERNOR="true", KAVACH_IDENTITY_ROLE_APPROVAL_REQUIRED="true")
    if mode == "release":
        from test_release_evidence import write_bundle

        from_ci = os.environ.get("KAVACH_BROWSER_RELEASE_BUNDLE")
        if from_ci:
            bundle = Path(from_ci)
            image = json.loads((bundle / "image-runtime.json").read_text())["id"]
        else:
            bundle, image = tmp_path, write_bundle(tmp_path)
        env.update(KAVACH_RELEASE_EVIDENCE_DIRECTORY=str(bundle), KAVACH_RELEASE_IMAGE_ID=image)
    if snapshot := os.environ.get("KAVACH_BROWSER_AUDIO_SNAPSHOT"):
        env.update(
            KAVACH_AUDIO_MODEL_PATH=snapshot,
            KAVACH_AUDIO_MODEL_MANIFEST=str(Path("models/whisper-tiny.json").resolve()),
        )
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base_url = f"http://127.0.0.1:{port}"
    server_args = [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)]
    if mode in {"session", "identity-center"}:
        certificate, key = tmp_path / "test-cert.pem", tmp_path / "test-key.pem"
        subprocess.run([
            "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=127.0.0.1", "-keyout", str(key), "-out", str(certificate),
        ], check=True, capture_output=True)
        base_url = f"https://127.0.0.1:{port}"
        env["KAVACH_BROWSER_SESSION_ORIGIN"] = base_url
        server_args.extend(["--ssl-certfile", str(certificate), "--ssl-keyfile", str(key)])
    server = subprocess.Popen(server_args, env=env)
    try:
        with httpx.Client(base_url=base_url, headers=credentials, verify=mode not in {"session", "identity-center"}) as client:
            for _ in range(100):
                if server.poll() is not None:
                    pytest.fail(f"Uvicorn exited with status {server.returncode}")
                try:
                    if client.get("/ready", timeout=0.25).is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            else:
                pytest.fail("Local API did not become ready")
            if mode in {"identity", "identity-center"}:
                client.expired_fixture = expired["X-API-Key"]
            if mode == "identity-center":
                client.approval_fixture = second_admin
            if mode == "policy":
                client.policy_manager_fixture = tokens["policy_manager"]["X-API-Key"]
            if mode == "lifecycle":
                client.model_reviewer_fixture = tokens["administrator"]["X-API-Key"]
            yield client
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


def test_authenticated_operations(api):
    content_ref = str(uuid4())
    review = api.post("/v1/reviews", json={"content_ref": content_ref, "category": "moderation"})
    review.raise_for_status()
    job = api.post("/v1/jobs", json={"text": "The community garden opens on Saturday."})
    job.raise_for_status()
    job_id = job.json()["id"]
    for _ in range(100):
        if api.get(f"/v1/jobs/{job_id}").raise_for_status().json()["status"] == "succeeded":
            break
        time.sleep(0.1)
    else:
        pytest.fail("The local worker did not complete the moderation job")

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(str(api.base_url.join("/dashboard/")))
        playwright.expect(page.locator("#review-status")).to_have_text("Enter a valid API key.")
        page.get_by_label("API key").fill(API_KEY)
        page.get_by_role("button", name="Refresh", exact=True).click()
        playwright.expect(page.locator("#model")).to_have_text("No")
        page.get_by_role("button", name=f"Approve {content_ref}").click()
        playwright.expect(page.locator("#review-status")).to_have_text("No open reviews.")
        assert api.get(f"/v1/reviews/{review.json()['id']}").raise_for_status().json()["status"] == "approved"
        page.get_by_label("Job ID", exact=True).fill(job_id)
        page.get_by_role("button", name="Look up").click()
        playwright.expect(page.locator("#job-status")).to_have_text("succeeded · 1 attempts · decision REVIEW")
        assert not errors
        if screenshot := os.environ.get("KAVACH_BROWSER_SCREENSHOT"):
            page.screenshot(path=screenshot, full_page=True)
        browser.close()


def test_connected_moderation_and_provenance(api):
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(str(api.base_url.join("/dashboard/")))
        page.get_by_label("API key").fill(API_KEY)
        page.get_by_role("button", name="Refresh", exact=True).click()

        page.get_by_role("link", name="Text", exact=True).click()
        page.get_by_label("Text to moderate").fill("The garden is open today.")
        page.get_by_role("button", name="Moderate text").click()
        playwright.expect(page.locator("#text-status")).to_have_text("REVIEW")

        page.get_by_role("link", name="Image", exact=True).click()
        with io.BytesIO() as pixels, Image.new("RGB", (24, 24), "seagreen") as image:
            image.save(pixels, "PNG")
            page.get_by_label("PNG, JPEG or WebP image").set_input_files({
                "name": "garden.png", "mimeType": "image/png", "buffer": pixels.getvalue(),
            })
        page.get_by_role("button", name="Analyze image").click()
        playwright.expect(page.locator("#image-status")).to_have_text("REVIEW")
        playwright.expect(page.locator("#image-result")).to_contain_text('"width": 24')

        page.get_by_role("link", name="Privacy studio").click()
        page.get_by_label("Text to inspect").fill("Contact person@example.test.")
        page.get_by_label("Store summary").check()
        page.get_by_role("button", name="Inspect privacy").click()
        playwright.expect(page.locator("#privacy-result")).to_contain_text("[EMAIL]")
        page.get_by_role("button", name="List retained summaries").click()
        playwright.expect(page.locator("#privacy-inventory-result")).to_contain_text('"counts"')
        assert "person@example.test" not in page.locator("#privacy-inventory-result").inner_text()
        page.get_by_role("button", name="Delete stored summary").click()
        playwright.expect(page.locator("#privacy-status")).to_have_text("Stored report deleted.")

        page.get_by_role("link", name="Guardrails studio").click()
        page.get_by_label("Stage", exact=True).select_option("output")
        page.get_by_label("Text to check").fill("Contact person@example.test.")
        page.get_by_role("button", name="Check guardrails").click()
        playwright.expect(page.locator("#guard-result")).to_contain_text('"email": 1')

        page.get_by_role("link", name="Decision explorer").click()
        page.get_by_label("Text to include").fill("The garden is open today.")
        page.get_by_role("button", name="Create decision").click()
        playwright.expect(page.locator("#decision-status")).to_have_text("Decision saved and routed to review.")
        record = api.get("/v1/decisions").raise_for_status().json()[0]
        api.post(f"/v1/reviews/{record['review_id']}/resolve",
                 json={"status": "approved", "reason_code": "policy_does_not_apply"}).raise_for_status()
        page.get_by_role("link", name=record["id"]).click()
        playwright.expect(page.get_by_role("heading", name="Decision provenance")).to_be_visible()
        playwright.expect(page.locator("#passport-result")).to_contain_text(record["review_id"])
        playwright.expect(page.get_by_role("heading", name="Safety graph")).to_be_visible()
        graph = page.locator("#safety-graph-nodes")
        graph.get_by_text("Text evidence", exact=True).click()
        playwright.expect(graph.get_by_text("informed", exact=False).first).to_be_visible()
        graph.get_by_text("Review outcome", exact=True).click()
        playwright.expect(graph.get_by_text("policy_does_not_apply", exact=True)).to_be_visible()
        page.get_by_role("button", name="Replay assessment").click()
        playwright.expect(page.locator("#passport-status")).to_have_text("Assessment replayed.")

        page.get_by_role("link", name="Policy studio").click()
        page.get_by_role("button", name="Save version").click()
        playwright.expect(page.locator("#policy-status")).to_have_text("Policy version saved.")
        page.get_by_role("button", name="Activate version").click()
        playwright.expect(page.locator("#policy-status")).to_have_text("Policy activated.")
        page.get_by_label("Simulation signals").fill("possible_email")
        page.get_by_role("button", name="Simulate policy").click()
        playwright.expect(page.locator("#policy-result")).to_contain_text('"priority": "escalated"')

        page.get_by_role("link", name="Evaluation laboratory").click()
        page.get_by_role("button", name="View evaluation history").click()
        playwright.expect(page.locator("#evaluation-result")).to_have_text("No evaluation runs.")

        page.get_by_role("link", name="Monitoring").click()
        playwright.expect(page.locator("#metric-values")).to_contain_text("Versioned HTTP responses")
        playwright.expect(page.locator("#metric-values")).to_contain_text("Queued jobs")
        before = page.locator("html").get_attribute("data-theme")
        page.locator("#theme").click()
        assert page.locator("html").get_attribute("data-theme") != before
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        assert not errors
        browser.close()


@pytest.mark.parametrize("medium", ["video", "audio"])
def test_media_upload_through_live_browser(api, tmp_path, medium):
    from video_smoke import synthetic_video

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg or not shutil.which("ffprobe"):
        pytest.skip("FFmpeg is optional")
    filters = subprocess.run([ffmpeg, "-filters"], capture_output=True, timeout=5, check=True)
    if b"flite" not in filters.stdout:
        pytest.skip("Fixture needs FFmpeg libflite")
    if medium == "audio" and not os.environ.get("KAVACH_BROWSER_AUDIO_SNAPSHOT"):
        pytest.skip("Configure the local pinned audio snapshot for this browser smoke")
    if medium == "video":
        clip = synthetic_video(tmp_path, ffmpeg)
    else:
        clip = tmp_path / "garden.wav"
        subprocess.run([
            ffmpeg, "-v", "error", "-f", "lavfi", "-i",
            "flite=text='The garden has yellow flowers. We will water the plants tomorrow.':voice=slt",
            "-ar", "16000", "-ac", "1", str(clip),
        ], timeout=15, check=True)

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page()
        page.goto(str(api.base_url.join("/dashboard/")))
        page.get_by_label("API key").fill(API_KEY)
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_role("link", name=medium.capitalize(), exact=True).click()
        page.locator(f"#{medium}-file").set_input_files(str(clip))
        page.get_by_role("button", name=f"Submit {medium} job").click()
        playwright.expect(page.locator(f"#{medium}-status")).to_have_text("succeeded", timeout=25000)
        text = '"language": "en"' if medium == "audio" else "possible_email"
        playwright.expect(page.locator(f"#{medium}-result")).to_contain_text(text)
        browser.close()


def test_benchmark_comparison_from_persisted_reports(api, tmp_path):
    from sqlalchemy import create_engine

    from core import TextClassifier
    from evaluation import Dataset, evaluate_dataset
    from evaluation_api import EvaluationRun, save_evaluation

    dataset = Dataset.model_validate({
        "schema_version": 1, "version": "browser-fixture", "source": "Synthetic garden fixtures",
        "license": "CC0-1.0", "kind": "synthetic", "categories": ["sample"],
        "samples": [
            {"text": "Blue garden", "split": "validation", "labels": {"sample": True}},
            {"text": "Red garden", "split": "validation", "labels": {"sample": False}},
            {"text": "Blue park", "split": "test", "labels": {"sample": True}},
            {"text": "Red park", "split": "test", "labels": {"sample": False}},
        ],
    })
    engine = create_engine(f"sqlite:///{(tmp_path / 'dashboard.db').as_posix()}")
    records = []
    try:
        for revision, flip in (("fixture-baseline", False), ("fixture-candidate", True)):
            classifier = TextClassifier(lambda text: [{
                "label": "sample", "score": 0.9 if (text.startswith("Blue") != (flip and "park" in text)) else 0.1,
            }])
            record = EvaluationRun(
                id=uuid4().hex, created_at=time.time(), elapsed_seconds=0.0, sample_count=4,
                model_sha256=None, report=evaluate_dataset(dataset, "a" * 64, classifier, revision),
            )
            save_evaluation(engine, record)
            records.append(record.id)
    finally:
        engine.dispose()

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme="light")
        page.goto(str(api.base_url.join("/dashboard/#benchmarks")))
        page.get_by_label("API key").fill(API_KEY)
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_label("Baseline run ID").fill(records[0])
        page.get_by_label("Candidate run ID").fill(records[1])
        page.get_by_role("button", name="Compare evaluations").click()
        playwright.expect(page.locator("#benchmark-status")).to_have_text("Comparison loaded.")
        row = page.get_by_role("row").filter(has_text="auroc")
        playwright.expect(row).to_contain_text("1.000")
        playwright.expect(row).to_contain_text("0.000")
        playwright.expect(row).to_contain_text("regression")
        playwright.expect(page.locator("#benchmark-summary")).to_contain_text("synthetic")
        page.get_by_label("Chart metric").select_option(label="sample / ranking / auroc")
        playwright.expect(page.get_by_label("Baseline", exact=True)).to_have_attribute("value", "1")
        playwright.expect(page.get_by_label("Candidate", exact=True)).to_have_attribute("value", "0")
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        if screenshot := os.environ.get("KAVACH_BROWSER_BENCHMARK_SCREENSHOT"):
            page.screenshot(path=screenshot, full_page=True)
        browser.close()



@pytest.mark.parametrize("api", ["lifecycle"], indirect=True)
def test_model_card_submission_and_verified_history(api, tmp_path):
    from sqlalchemy import create_engine

    from evaluation_api import EvaluationRun, save_evaluation
    from test_evaluation_comparison import run_report

    content = b"synthetic model identity"
    digest = hashlib.sha256(content).hexdigest()
    (tmp_path / f"{digest}.safetensors").write_bytes(content)
    response = api.post("/v1/models", json={
        "sha256": digest, "source": "https://example.invalid/fixture", "revision": "test-model",
        "license": "CC0-1.0", "format": "safetensors",
    })
    response.raise_for_status()
    engine = create_engine(f"sqlite:///{(tmp_path / 'dashboard.db').as_posix()}")
    evaluation_id = uuid4().hex
    try:
        save_evaluation(engine, EvaluationRun(
            id=evaluation_id, created_at=time.time(), elapsed_seconds=1, sample_count=6,
            model_sha256=digest, report=run_report("test-model"),
        ))
    finally:
        engine.dispose()

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme="dark")
        page.goto(str(api.base_url.join("/dashboard/#models")))
        page.get_by_label("API key").fill(api.headers["X-API-Key"])
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_label("Operator key", exact=True).fill(api.headers["X-Operator-Key"])
        page.get_by_label("Model card (JSON)").fill(json.dumps({
            "family": "fixture", "sha256": digest, "summary": "Browser fixture",
            "limitations": "Synthetic only", "runtime": "transformers", "minimum_ram_mib": 64,
            "labels": {"risk": "risk"}, "evaluation_id": evaluation_id,
        }))
        page.get_by_role("button", name="Submit model candidate").click()
        playwright.expect(page.locator("#model-status")).to_have_text("Model candidate submitted.")
        page.get_by_label("Filter model family").fill("fixture")
        page.get_by_label("Filter lifecycle status").select_option("candidate")
        page.get_by_role("button", name="Filter model cards").click()
        playwright.expect(page.locator("#model-page-result")).to_contain_text(digest)
        page.get_by_role("button", name="View model reviews").click()
        playwright.expect(page.locator("#model-result")).to_contain_text('"verified": true')
        page.get_by_role("button", name="View shadow metrics").click()
        playwright.expect(page.locator("#model-result")).to_have_text("No shadow windows recorded.")
        assert page.evaluate("document.documentElement.scrollWidth") == 390
        if screenshot := os.environ.get("KAVACH_BROWSER_LIFECYCLE_SCREENSHOT"):
            page.screenshot(path=screenshot, full_page=True)
        page.on("dialog", lambda dialog: dialog.accept())
        page.get_by_label("Digest to review").fill(digest)
        page.get_by_label("Review action", exact=True).select_option("reject")
        page.get_by_label("Model review reason").fill("Synthetic rejection with independent reviewer")
        page.get_by_role("button", name="Record model review").click()
        playwright.expect(page.locator("#model-review-status")).to_have_text("Named lifecycle role required")
        page.locator("#key").fill(api.model_reviewer_fixture)
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_role("button", name="Record model review").click()
        playwright.expect(page.locator("#model-review-status")).to_contain_text("rejected")
        browser.close()


@pytest.mark.parametrize("api", ["guardian"], indirect=True)
@pytest.mark.parametrize("width", [390, 1240])
def test_deployment_guardian_create_and_abort(api, tmp_path, width):
    import hashlib

    from sqlalchemy import create_engine

    from evaluation_api import EvaluationRun, save_evaluation
    from test_evaluation_comparison import run_report

    database = create_engine(f"sqlite:///{(tmp_path / 'dashboard.db').as_posix()}")
    digests = []
    try:
        for revision in ("champion", "candidate"):
            artifact = f"synthetic guardian {revision}".encode()
            digest = hashlib.sha256(artifact).hexdigest()
            digests.append(digest)
            (tmp_path / f"{digest}.safetensors").write_bytes(artifact)
            api.post("/v1/models", json={
                "sha256": digest, "source": "https://example.invalid/fixture", "revision": revision,
                "license": "CC0-1.0", "format": "safetensors",
            }).raise_for_status()
            ident = uuid4().hex
            save_evaluation(database, EvaluationRun(
                id=ident, created_at=time.time(), elapsed_seconds=1, sample_count=6,
                model_sha256=digest, report=run_report(revision),
            ))
            api.post("/v1/model-lifecycle/versions", json={
                "family": "orchard-fixture", "sha256": digest, "summary": "Browser fixture",
                "limitations": "Synthetic identity only", "runtime": "transformers", "minimum_ram_mib": 64,
                "labels": {"risk": "risk"}, "evaluation_id": ident,
            }).raise_for_status()
    finally:
        database.dispose()

    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900}, color_scheme="dark" if width == 390 else "light")
        page.goto(str(api.base_url.join("/dashboard/#deployments")))
        page.get_by_label("API key").fill(api.headers["X-API-Key"])
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_label("Deployment operator key").fill(api.headers["X-Operator-Key"])
        page.get_by_role("button", name="Refresh deployments").click()
        status = page.locator("#deployment-status")
        playwright.expect(status).to_have_text("No deployments configured.")
        page.get_by_text("Create deployment", exact=True).click()
        page.get_by_label("Champion SHA-256").fill(digests[0])
        page.get_by_label("Candidate SHA-256").fill(digests[1])
        page.get_by_role("button", name="Save deployment").click()
        playwright.expect(status).to_have_text("Deployment saved.")
        playwright.expect(page.locator("#deployment-stats")).to_contain_text("missing")
        playwright.expect(page.locator("#deployment-provenance")).to_contain_text(digests[0])
        page.get_by_label("Action", exact=True).select_option("abort")
        page.get_by_label("Reason", exact=True).fill("Synthetic browser verification")
        page.get_by_label("Confirm transition for the displayed revision").check()
        page.get_by_role("button", name="Apply transition").click()
        playwright.expect(status).to_have_text("Transition recorded.")
        playwright.expect(page.locator("#deployment-history")).to_contain_text("ABORTED")
        actual = api.get("/v1/deployments").raise_for_status().json()
        assert len(actual) == 1 and actual[0]["state"] == "ABORTED" and not actual[0]["serving_changed"]
        assert page.evaluate("document.documentElement.scrollWidth") == width
        if prefix := os.environ.get("KAVACH_BROWSER_GUARDIAN_SCREENSHOT_PREFIX"):
            page.screenshot(path=f"{prefix}-{width}.png", full_page=True)
        browser.close()


@pytest.mark.parametrize("api", ["guardian"], indirect=True)
@pytest.mark.parametrize("width", [390, 1240])
def test_activity_audit_and_integrations(api, width):
    record = api.post("/v1/decisions", json={"text": "The library opens at eight."}).raise_for_status().json()
    api.post(f"/v1/reviews/{record['review_id']}/resolve",
             json={"status": "approved", "reason_code": "policy_applies"}).raise_for_status()
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900}, accept_downloads=True)
        page.goto(str(api.base_url.join("/dashboard/#activity")))
        page.get_by_label("API key").fill(api.headers["X-API-Key"])
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_label("Modality", exact=True).select_option("text")
        page.locator("#activity-form").get_by_role("button", name="Apply filters").click()
        playwright.expect(page.locator("#activity-status")).to_have_text("1 records displayed.")
        with page.expect_download() as downloaded:
            page.locator("#activity-export").click()
        assert downloaded.value.suggested_filename == "kavach-activity.json"
        page.get_by_role("link", name=record["id"]).click()
        playwright.expect(page.locator("#passport-result")).to_contain_text(record["id"])
        page.get_by_role("link", name="Safety graph", exact=True).click()
        page.get_by_label("Passport identifier").fill(record["id"])
        page.get_by_role("button", name="Load safety graph").click()
        playwright.expect(page.locator("#graph-status")).to_have_text("Passport signature unsigned")
        page.locator("#graph-nodes").get_by_text("Review outcome", exact=True).press("Enter")
        playwright.expect(page.locator("#graph-nodes").get_by_text("policy_applies", exact=True)).to_be_visible()
        with page.expect_download() as graph_download:
            page.get_by_role("button", name="Export graph JSON").click()
        assert graph_download.value.suggested_filename == f"kavach-graph-{record['id']}.json"
        page.get_by_role("link", name="Audit timeline").click()
        page.get_by_label("Audit event type").select_option("review")
        page.locator("#audit-form").get_by_role("button", name="Apply filters").click()
        playwright.expect(page.locator("#audit-rows")).to_contain_text("administrator-fixture")
        if prefix := os.environ.get("KAVACH_BROWSER_ACTIVITY_SCREENSHOT_PREFIX"):
            page.screenshot(path=f"{prefix}-{width}.png", full_page=True)
        page.get_by_role("link", name="Developer integrations").click()
        page.get_by_role("button", name="Read integration status").click()
        playwright.expect(page.locator("#integrations-status")).to_have_text("No delivery records visible.")
        page.get_by_role("link", name="Overview", exact=True).click()
        page.get_by_role("button", name="Refresh operational snapshot").click()
        playwright.expect(page.locator("#command-stats")).to_contain_text("Open reviews")
        playwright.expect(page.locator("#command-activity")).to_contain_text(record["id"])
        assert page.evaluate("document.documentElement.scrollWidth") == width
        browser.close()


@pytest.mark.parametrize("api", ["identity"], indirect=True)
@pytest.mark.parametrize("width", [390, 1240])
def test_identity_audit_uses_current_credentials(api, width):
    with playwright.sync_playwright() as runtime:
        api.post("/v1/identity/users", json={"principal": "synthetic-user", "role": "developer"}).raise_for_status()
        issued = api.post("/v1/identity/users/synthetic-user/credentials", json={
            "name": "Browser fixture", "lifetime_seconds": 60, "scopes": ["jobs:read"],
        }).raise_for_status().json()
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.goto(str(api.base_url.join("/dashboard/#audit")))
        key = page.get_by_label("API key")
        key.fill(api.headers["X-API-Key"])
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_label("Audit event type").select_option("identity")
        apply = page.locator("#audit-form").get_by_role("button", name="Apply filters")
        apply.click()
        playwright.expect(page.locator("#audit-rows")).to_contain_text("credential created")
        playwright.expect(page.locator("#audit-rows")).to_contain_text("synthetic-user")
        assert issued["token"] not in page.locator("#audit-rows").inner_text()
        assert page.evaluate("document.documentElement.scrollWidth") == width
        if prefix := os.environ.get("KAVACH_BROWSER_IDENTITY_SCREENSHOT_PREFIX"):
            page.screenshot(path=f"{prefix}-{width}.png", full_page=True)

        key.fill(issued["token"])
        page.get_by_role("button", name="Refresh", exact=True).click()
        with page.expect_response(lambda response: "/v1/audit-timeline?" in response.url) as denied:
            apply.click()
        assert denied.value.status == 403

        # Exercise the expired key already configured by the role keyfile fixture.
        key.fill(api.expired_fixture)
        page.get_by_role("button", name="Refresh", exact=True).click()
        with page.expect_response(lambda response: "/v1/audit-timeline?" in response.url) as expired:
            apply.click()
        assert expired.value.status == 401
        browser.close()


@pytest.mark.parametrize("api", ["session"], indirect=True)
@pytest.mark.parametrize("width", [390, 1240])
def test_session_settings_over_https(api, width):
    api.post("/v1/identity/users", json={"principal": "session-fixture", "role": "developer"}).raise_for_status()
    issued = api.post("/v1/identity/users/session-fixture/credentials", json={
        "name": "Browser fixture", "lifetime_seconds": 300, "scopes": ["moderation:execute"],
    }).raise_for_status().json()
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900}, ignore_https_errors=True)
        page.goto(str(api.base_url.join("/dashboard/#settings")))
        page.get_by_label("Managed key for session").fill(issued["token"])
        page.get_by_role("button", name="Start browser session").click()
        status = page.locator("#session-status")
        playwright.expect(status).to_have_text("Browser session active.")
        assert issued["token"] not in page.evaluate("JSON.stringify(localStorage)")
        cookies = page.context.cookies()
        cookie = next(cookie for cookie in cookies if cookie["name"] == "__Host-kavach_session")
        assert cookie["httpOnly"] and cookie["secure"] and cookie["sameSite"] == "Strict"
        assert cookie["name"] not in page.evaluate("document.cookie")
        page.reload()
        page.get_by_role("button", name="Inspect current account").click()
        playwright.expect(page.locator("#account-summary")).to_contain_text("session-fixture")
        page.get_by_role("button", name="Rotate session").click()
        playwright.expect(status).to_have_text("Browser session rotated.")
        assert page.evaluate("document.documentElement.scrollWidth") == width
        if prefix := os.environ.get("KAVACH_BROWSER_SETTINGS_SCREENSHOT_PREFIX"):
            page.screenshot(path=f"{prefix}-{width}.png", full_page=True)
        page.get_by_role("button", name="End session").click()
        playwright.expect(status).to_have_text("Browser session ended.")
        page.get_by_role("button", name="Check session").click()
        playwright.expect(status).to_have_text("Enter a valid API key.")
        browser.close()


@pytest.mark.parametrize("api", ["identity-center"], indirect=True)
@pytest.mark.parametrize("width", [390, 1240])
def test_identity_center_manages_users_keys_approvals_and_budget(api, width):
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900}, ignore_https_errors=True)
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto(str(api.base_url.join("/dashboard/#identity")))

        def connect(key):
            page.locator("#key").fill(key)
            page.get_by_role("button", name="Refresh", exact=True).click()

        connect(api.headers["X-API-Key"])
        page.get_by_role("button", name="Refresh tenant overview").click()
        playwright.expect(page.locator("#identity-metrics")).to_contain_text("browser-lifecycle")
        page.get_by_label("New user identifier").fill("browser-automation")
        page.get_by_label("New user role").select_option("developer")
        page.get_by_role("button", name="Create user").click()
        playwright.expect(page.locator("#identity-create-status")).to_have_text("Managed user created.")
        page.get_by_label("Credential name").fill("Dashboard example")
        page.get_by_label("jobs:read", exact=True).check()
        page.get_by_role("button", name="Issue credential").click()
        playwright.expect(page.locator("#identity-credential-status")).to_have_text("Credential issued.")
        token = page.locator("#identity-key").inner_text()
        headers = {"X-API-Key": token, "Origin": str(api.base_url).rstrip("/")}
        assert api.get("/v1/auth/whoami", headers=headers).json()["scopes"] == ["jobs:read"]
        session_client = httpx.Client(base_url=api.base_url, verify=False)
        try:
            session = session_client.post("/v1/auth/sessions", headers=headers).raise_for_status().json()
            page.get_by_role("button", name="Load active sessions").click()
            playwright.expect(page.locator("#identity-sessions")).to_contain_text(session["id"])
            page.get_by_role("button", name="Terminate session").click()
            playwright.expect(page.locator("#identity-sessions-status")).to_have_text("No active sessions.")
            assert session_client.get("/v1/auth/sessions/current").status_code == 401
        finally:
            session_client.close()
        page.get_by_role("button", name="Dismiss key").click()
        assert token not in page.locator("body").inner_text()

        page.get_by_role("button", name="Select for rotation").click()
        page.get_by_role("button", name="Rotate credential").click()
        playwright.expect(page.locator("#identity-credential-status")).to_have_text("Credential rotated.")
        replacement = page.locator("#identity-key").inner_text()
        assert api.get("/v1/auth/whoami", headers=headers).status_code == 401
        page.get_by_role("button", name="Dismiss key").click()

        page.get_by_label("Find a user").fill("automation")
        page.get_by_role("button", name="Search users").click()
        playwright.expect(page.locator("#identity-directory-status")).to_have_text("1 users displayed.")
        page.get_by_label("Proposed role").select_option("auditor")
        page.get_by_role("button", name="Request role change").click()
        playwright.expect(page.locator("#identity-role-status")).to_have_text("Role change awaits independent approval.")
        page.get_by_role("button", name="Load approvals").click()
        playwright.expect(page.locator("#identity-approvals")).to_contain_text("pending")
        assert page.locator("#identity-approvals").get_by_role("button", name="Approve").count() == 0

        connect(api.approval_fixture)
        page.get_by_role("button", name="Load approvals").click()
        page.locator("#identity-approvals").get_by_role("button", name="Approve").click()
        playwright.expect(page.locator("#identity-approvals")).to_contain_text("approved")

        connect(api.headers["X-API-Key"])
        page.get_by_role("button", name="Load approvals").click()
        page.get_by_role("button", name="Execute", exact=True).click()
        playwright.expect(page.locator("#identity-approvals")).to_contain_text("executed")
        assert api.get("/v1/auth/whoami", headers={"X-API-Key": replacement}).status_code == 401

        page.get_by_role("button", name="Read budget and utilization").click()
        page.get_by_label("Pending jobs", exact=True).fill("5")
        page.get_by_label("Pending webhooks", exact=True).fill("12")
        page.get_by_role("button", name="Save resource budget").click()
        playwright.expect(page.locator("#identity-budget-status")).to_have_text("Resource budget saved.")
        assert api.get("/v1/resources/budget").json()["budget"]["pending_jobs"] == 5
        assert api.get("/v1/resources/budget").json()["budget"]["pending_webhooks"] == 12
        page.get_by_role("button", name="Refresh tenant overview").click()
        playwright.expect(page.locator("#identity-metrics")).to_contain_text("Active credentials")
        assert page.evaluate("document.documentElement.scrollWidth") == width
        if prefix := os.environ.get("KAVACH_BROWSER_IDENTITY_CENTER_SCREENSHOT_PREFIX"):
            page.screenshot(path=f"{prefix}-{width}.png", full_page=True)

        reader = api.post("/v1/identity/users/browser-automation/credentials", json={
            "name": "Auditor", "lifetime_seconds": 600, "scopes": ["audit:read"],
        }).raise_for_status().json()["token"]
        connect(reader)
        page.get_by_role("button", name="Refresh tenant overview").click()
        playwright.expect(page.locator("#identity-overview-status")).to_contain_text("Insufficient permissions")
        connect(api.expired_fixture)
        page.get_by_role("button", name="Refresh tenant overview").click()
        playwright.expect(page.locator("#identity-overview-status")).to_have_text("Enter a valid API key.")
        browser.close()


@pytest.mark.parametrize("api", ["release"], indirect=True)
@pytest.mark.parametrize("width", [390, 1240])
def test_release_trust_center_shows_scanned_image_and_blocks_production(api, width):
    report = api.get("/v1/release-evidence").raise_for_status().json()
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.goto(str(api.base_url.join("/dashboard/#release")))
        page.locator("#key").fill(api.headers["X-API-Key"])
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_role("button", name="Inspect release evidence").click()
        playwright.expect(page.locator("#release-summary")).to_contain_text(report["image_id"])
        playwright.expect(page.locator("#release-summary")).to_contain_text("Blocked")
        playwright.expect(page.locator("#release-findings tr")).to_have_count(report["blocker_count"])
        playwright.expect(page.locator("#release-gates")).to_contain_text("representative validation")
        assert report["production_eligible"] is False
        assert page.evaluate("document.documentElement.scrollWidth") == width
        if prefix := os.environ.get("KAVACH_BROWSER_RELEASE_SCREENSHOT_PREFIX"):
            page.screenshot(path=f"{prefix}-{width}.png", full_page=True)
        browser.close()


@pytest.mark.parametrize("api", ["policy"], indirect=True)
@pytest.mark.parametrize("width", [390, 1240])
def test_policy_simulation_and_approval(api, width):
    author = {"X-API-Key": api.policy_manager_fixture}
    baseline, candidate = [api.post("/v1/policies", headers=author, json={
        "weights": {"possible_email": weight}, "escalation_threshold": 7,
    }).raise_for_status().json()["id"] for weight in (3, 9)]
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto(str(api.base_url.join("/dashboard/#simulation")))
        page.locator("#key").fill(author["X-API-Key"])
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_label("Baseline policy version").fill(baseline)
        page.get_by_label("Candidate policy version").fill(candidate)
        page.get_by_label("Scenario signals").fill("possible_email")
        page.get_by_role("button", name="Compare and simulate").click()
        playwright.expect(page.locator("#simulation-status")).to_have_text("Advisory simulation completed.")
        playwright.expect(page.locator("#simulation-summary")).to_contain_text("escalated")
        playwright.expect(page.locator("#simulation-rows")).to_contain_text("possible_email")
        assert page.evaluate("document.documentElement.scrollWidth") == width
        if prefix := os.environ.get("KAVACH_BROWSER_POLICY_SCREENSHOT_PREFIX"):
            page.screenshot(path=f"{prefix}-{width}.png", full_page=True)
        page.get_by_role("link", name="Policy studio").click()
        page.get_by_label("Version to review").fill(candidate)
        page.get_by_role("button", name="Check policy approval").click()
        playwright.expect(page.locator("#policy-review-status")).to_have_text("This version has no recorded decision.")
        page.get_by_label("Policy operator key").fill(api.headers["X-Operator-Key"])
        page.get_by_role("button", name="Approve policy").click()
        playwright.expect(page.locator("#policy-review-status")).to_have_text("Insufficient permissions")
        page.locator("#key").fill(api.headers["X-API-Key"])
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_label("Policy operator key").fill(api.headers["X-Operator-Key"])
        page.get_by_role("button", name="Approve policy").click()
        playwright.expect(page.locator("#policy-review-summary")).to_contain_text("administrator-fixture")
        assert api.get(f"/v1/policies/{candidate}/approval").json()["status"] == "approved"
        browser.close()


@pytest.mark.parametrize("width", [390, 1240])
def test_review_filters_reason_and_history(api, width):
    ref = str(uuid4())
    review = api.post("/v1/reviews", json={"content_ref": ref, "category": "privacy"}).raise_for_status().json()
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.goto(str(api.base_url.join("/dashboard/")))
        page.get_by_label("API key").fill(API_KEY)
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_role("link", name="Review queue").click()
        page.get_by_label("Review category").select_option("privacy")
        page.get_by_role("button", name="Apply review filters").click()
        page.get_by_label(f"Reason for {ref}").select_option("insufficient_evidence")
        page.get_by_role("button", name=f"Reject {ref}").click()
        playwright.expect(page.locator("#review-history-result")).to_contain_text("insufficient_evidence")
        page.get_by_label("Review status").select_option("rejected")
        page.get_by_role("button", name="Apply review filters").click()
        page.get_by_role("button", name=f"History for {ref}").click()
        playwright.expect(page.locator("#review-history-result")).to_contain_text("rejected")
        assert api.get(f"/v1/reviews/{review['id']}/events").json()[0]["reason_code"] == "insufficient_evidence"
        assert page.evaluate("document.documentElement.scrollWidth") == width
        browser.close()


@pytest.mark.parametrize("width", [390, 1240])
def test_batch_text_playground(api, width):
    with playwright.sync_playwright() as runtime:
        browser = runtime.chromium.launch()
        page = browser.new_page(viewport={"width": width, "height": 900})
        page.goto(str(api.base_url.join("/dashboard/#text")))
        page.get_by_label("API key").fill(API_KEY)
        page.get_by_role("button", name="Refresh", exact=True).click()
        page.get_by_label("One text per line (up to 16)").fill("The garden opens today.\nThe library closes at six.")
        page.get_by_role("button", name="Moderate batch").click()
        playwright.expect(page.locator("#text-batch-status")).to_have_text("2 items assessed in input order.")
        results = json.loads(page.locator("#text-batch-result").inner_text())
        assert [item["item"] for item in results] == [1, 2]
        assert all(item["decision"] == "REVIEW" for item in results)
        browser.close()
