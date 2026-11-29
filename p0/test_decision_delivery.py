import hashlib
import hmac
import json
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from main import app
from storage import decisions, reviews, webhook_deliveries

SECRET = b"synthetic-webhook-test-secret-32-bytes"


def test_idempotency_and_signed_webhook_retry(tmp_path, monkeypatch):
    received = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            data = self.rfile.read(int(self.headers["Content-Length"]))
            received.append((self.headers, data))
            self.send_response(503 if len(received) == 1 else 204)
            self.end_headers()

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Receiver) as receiver:
        thread = Thread(target=receiver.serve_forever, daemon=True)
        thread.start()
        try:
            monkeypatch.setenv("KAVACH_DATABASE_URL", f"sqlite:///{tmp_path / 'delivery.db'}")
            monkeypatch.setenv("KAVACH_DECISION_IDEMPOTENCY_KEY", "synthetic-idempotency-key-32-bytes")
            monkeypatch.setenv("KAVACH_DECISION_WEBHOOK_SECRET", SECRET.decode())
            monkeypatch.setenv("KAVACH_DECISION_WEBHOOK_URL", f"http://127.0.0.1:{receiver.server_port}/decision")
            command.upgrade(Config("alembic.ini"), "head")
            path = "/v1/decisions"
            headers = {"Idempotency-Key": "synthetic-request-1"}
            body = {"text": "The garden opens today."}
            with TestClient(app) as client, ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(lambda _: client.post(path, json=body, headers=headers), range(2)))
                assert all(response.status_code == 201 for response in responses)
                first, second = [response.json() for response in responses]
                assert first == second
                assert client.post(path, json={"text": "Different garden."}, headers=headers).status_code == 409
                assert len(client.get(path).json()) == 1
                with app.state.storage.engine.connect() as conn:
                    assert len(conn.execute(decisions.select()).all()) == 1
                    assert len(conn.execute(reviews.select()).all()) == 1
                status = None
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    with app.state.storage.engine.connect() as conn:
                        status = conn.execute(webhook_deliveries.select()).one()
                    if status.status == "sent":
                        break
                    time.sleep(0.05)
                assert status is not None and status.status == "sent" and status.attempts == 2
            assert len(received) == 2
            event_ids = set()
            for request_headers, data in received:
                document = json.loads(data)
                event = request_headers["X-Kavach-Event"]
                timestamp = request_headers["X-Kavach-Timestamp"]
                signature = hmac.new(SECRET, f"{timestamp}.{event}.".encode() + data, hashlib.sha256)
                assert request_headers["X-Kavach-Signature"] == "sha256=" + signature.hexdigest()
                assert document["decision_id"] == first["id"] and document["event_id"] == event
                assert body["text"] not in data.decode()
                event_ids.add(event)
            assert len(event_ids) == 1
        finally:
            receiver.shutdown()
            thread.join(timeout=5)
