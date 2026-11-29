"""Synchronous client for the KavachAI HTTP API."""
from types import TracebackType
from typing import Any, Self

import httpx


class KavachClient:
    def __init__(
        self, base_url: str, api_key: str | None = None, *, timeout: float = 10,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        headers = {"X-API-Key": api_key} if api_key else {}
        self._client = httpx.Client(
            base_url=base_url, headers=headers, timeout=timeout, transport=transport,
            follow_redirects=False,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._client.close()

    def _request(self, method: str, path: str, **options: Any) -> Any:
        response = self._client.request(method, path, **options)
        response.raise_for_status()
        return response.json() if response.content else None

    def readiness(self) -> dict:
        return self._request("GET", "/ready")

    def moderate(self, text: str) -> dict:
        return self._request("POST", "/v1/moderate", json={"text": text})

    def submit_job(self, text: str) -> str:
        return self._request("POST", "/v1/jobs", json={"text": text})["id"]

    def job_status(self, ident: str) -> dict:
        return self._request("GET", self._job_path(ident))

    def cancel_job(self, ident: str) -> None:
        self._request("POST", self._job_path(ident) + "/cancel")

    def retry_job(self, ident: str) -> None:
        self._request("POST", self._job_path(ident) + "/retry")

    @staticmethod
    def _job_path(ident: str) -> str:
        if len(ident) != 32 or any(character not in "0123456789abcdef" for character in ident):
            raise ValueError("Expected a 32-character job identifier")
        return f"/v1/jobs/{ident}"
