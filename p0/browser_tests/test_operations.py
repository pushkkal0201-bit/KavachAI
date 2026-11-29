"""Exercise the operations dashboard against a live, migrated local API."""
import os
import socket
import subprocess
import sys
import time
from uuid import uuid4

import httpx
import pytest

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
        page.get_by_label("Job ID").fill(job_id)
        page.get_by_role("button", name="Look up").click()
        playwright.expect(page.locator("#job-status")).to_have_text("succeeded · 1 attempts · decision REVIEW")
        assert not errors
        if screenshot := os.environ.get("KAVACH_BROWSER_SCREENSHOT"):
            page.screenshot(path=screenshot, full_page=True)
        browser.close()
