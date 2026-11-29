"""Exercise the local service and worker with a benign sample."""
import argparse
import json
import os
from time import monotonic, sleep

import httpx

from kavachai import KavachClient


def exercise(client: KavachClient, deadline_seconds: float = 10) -> dict:
    readiness = client.readiness()
    decision = client.moderate("Please bring the purple notebook.")["decision"]
    job = client.submit_job("We will discuss a garden design at lunch.")
    deadline = monotonic() + deadline_seconds
    while monotonic() < deadline:
        status = client.job_status(job)
        if status["status"] == "succeeded":
            return {"checks": readiness["checks"], "moderation": decision, "job": status["status"]}
        if status["status"] in {"failed", "cancelled"}:
            raise RuntimeError("Smoke job did not complete")
        sleep(0.1)
    raise RuntimeError("Smoke job deadline exceeded")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    try:
        with KavachClient(args.url, os.environ.get("KAVACH_CLIENT_API_KEY")) as client:
            result = exercise(client)
    except (httpx.HTTPError, RuntimeError, KeyError):
        parser.exit(1, "KavachAI integration smoke check failed.\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
