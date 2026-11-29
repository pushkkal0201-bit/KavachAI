"""Exercise the operations dashboard against a live, migrated local API."""
import io
import os
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx
import pytest
from PIL import Image

playwright = pytest.importorskip("playwright.sync_api")
API_KEY = "local-browser-test-key"


@pytest.fixture
def api(tmp_path):
    env = {key: value for key, value in os.environ.items() if not key.startswith("KAVACH_")}
    env.update(
        KAVACH_DATABASE_URL=f"sqlite:///{(tmp_path / 'dashboard.db').as_posix()}",
        API_KEY=API_KEY,
        KAVACH_JOB_WORKER="true",
    )
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
        env=env,
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"X-API-Key": API_KEY}) as client:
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
        page.get_by_role("button", name="Refresh").click()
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
        page.get_by_role("button", name="Delete stored summary").click()
        playwright.expect(page.locator("#privacy-status")).to_have_text("Stored report deleted.")

        page.get_by_role("link", name="Guardrails studio").click()
        page.get_by_label("Stage").select_option("output")
        page.get_by_label("Text to check").fill("Contact person@example.test.")
        page.get_by_role("button", name="Check guardrails").click()
        playwright.expect(page.locator("#guard-result")).to_contain_text('"email": 1')

        page.get_by_role("link", name="Decision explorer").click()
        page.get_by_label("Text to include").fill("The garden is open today.")
        page.get_by_role("button", name="Create decision").click()
        playwright.expect(page.locator("#decision-status")).to_have_text("Decision saved and routed to review.")
        record = api.get("/v1/decisions").raise_for_status().json()[0]
        page.get_by_role("link", name=record["id"]).click()
        playwright.expect(page.get_by_role("heading", name="Decision provenance")).to_be_visible()
        playwright.expect(page.locator("#passport-result")).to_contain_text(record["review_id"])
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
