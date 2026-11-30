import logging
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KAVACH_", env_ignore_empty=True, hide_input_in_errors=True)

    database_url: SecretStr = SecretStr("sqlite:///./kavach.db")
    redis_url: SecretStr | None = None
    cache_secret: SecretStr | None = None
    operator_key: SecretStr | None = None
    audit_key: SecretStr | None = None
    managed_identity: bool = False
    resource_governor: bool = False
    browser_session_origin: str | None = None
    browser_session_ttl: int = Field(default=1800, ge=60, le=28800)
    identity_role_approval_required: bool = False
    role_keyfile: str | None = None
    decision_signing_key_path: str | None = None
    decision_verification_keys_path: str | None = None
    decision_idempotency_key: SecretStr | None = None
    decision_webhook_url: str | None = None
    decision_webhook_secret: SecretStr | None = None
    release_evidence_directory: str | None = None
    release_image_id: str | None = Field(default=None, pattern=r"^sha256:[a-f0-9]{64}$")
    cache_ttl: int = Field(default=300, ge=1, le=3600)
    model_artifact_directory: str | None = None
    shadow_candidate_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    shadow_tokenizer_directory: str | None = None
    shadow_sampling_key: SecretStr | None = None
    shadow_sample_percent: int = Field(default=1, ge=1, le=100)
    shadow_timeout: float = Field(default=2, gt=0, le=10)
    shadow_disagreement_gap: float = Field(default=0.25, gt=0, le=1)
    model_version: str | None = None
    job_capacity: int = Field(default=100, ge=1, le=10000)
    job_attempts: int = Field(default=3, ge=1, le=10)
    job_retention: int = Field(default=3600, ge=60, le=86400)
    job_worker: bool = True
    language_models_path: str | None = None
    indiclid_manifest: str | None = None
    guardrail_policy_path: str | None = None
    guardrail_input_schema_path: str | None = None
    guardrail_output_schema_path: str | None = None
    model_language: str = Field(default="en", pattern=r"^[a-z]{2}$")
    onnx_graph: str | None = None
    onnx_activation: Literal["sigmoid", "softmax"] = "sigmoid"
    model_path: str | None = None
    audio_model_path: str | None = None
    audio_model_manifest: str | None = None
    audio_job_capacity: int = Field(default=8, ge=1, le=32)
    audio_timeout: float = Field(default=60, ge=1, le=180)
    audio_cpu_threads: int = Field(default=2, ge=1, le=4)
    privacy_pseudonym_key: SecretStr | None = None
    privacy_ner_provider: Literal["spacy", "presidio"] = "spacy"
    privacy_ner_path: str | None = None
    privacy_ner_language: str = Field(default="en", pattern=r"^[a-z]{2}$")
    privacy_retention: int = Field(default=3600, ge=60, le=86400)
    video_timeout: float = Field(default=90, ge=1, le=180)
    video_sample_seconds: int = Field(default=5, ge=1, le=30)
    image_ocr_language: str = Field(default="eng", pattern=r"^[a-z_]{2,12}(?:\+[a-z_]{2,12}){0,2}$")
    image_duplicate_distance: int = Field(default=5, ge=0, le=16)
    image_model_path: str | None = None
    image_model_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    model_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    drift_monitoring: bool = False
    policy_approval_required: bool = False
    policy_path: str | None = None
    model_device: Literal["cpu", "cuda"] = "cpu"
    inference_timeout: float = Field(default=5, gt=0, le=120)
    inference_workers: int = Field(default=1, ge=1, le=8)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    @model_validator(mode="after")
    def validate_connections(self) -> "Settings":
        try:
            driver = make_url(self.database_url.get_secret_value()).drivername
        except ArgumentError:
            raise ValueError("Invalid database URL") from None
        if driver not in {"sqlite", "postgresql+psycopg"}:
            raise ValueError("Expected sqlite or postgresql+psycopg database URL")
        if bool(self.release_evidence_directory) != bool(self.release_image_id):
            raise ValueError("Release evidence requires a directory and exact scanned image ID")
        if self.browser_session_origin:
            origin = urlsplit(self.browser_session_origin)
            if (not self.managed_identity or not self.role_keyfile or origin.scheme != "https"
                    or not origin.hostname or origin.username or origin.password or origin.path
                    or origin.query or origin.fragment
                    or self.browser_session_origin != f"https://{origin.netloc}"):
                raise ValueError("Browser sessions require managed identities and an exact HTTPS origin")
        if self.redis_url and not self.redis_url.get_secret_value().startswith(("redis://", "rediss://")):
            raise ValueError("Expected redis or rediss URL")
        if self.model_sha256 and not self.model_path:
            raise ValueError("Model digest requires a configured model path")
        if self.image_model_sha256 and not self.image_model_path:
            raise ValueError("Image digest requires a configured image model path")
        if bool(self.audio_model_path) != bool(self.audio_model_manifest):
            raise ValueError("Audio model requires a local path and pinned manifest")
        if self.privacy_pseudonym_key and len(self.privacy_pseudonym_key.get_secret_value()) < 32:
            raise ValueError("Privacy pseudonym key must contain at least 32 characters")
        if self.decision_idempotency_key and len(self.decision_idempotency_key.get_secret_value()) < 32:
            raise ValueError("Decision idempotency key must contain at least 32 characters")
        if bool(self.decision_webhook_url) != bool(self.decision_webhook_secret):
            raise ValueError("Decision webhook requires a URL and signing secret")
        if self.decision_webhook_url and self.decision_webhook_secret:
            url = urlsplit(self.decision_webhook_url)
            if (not url.hostname or url.username or url.password or url.query or url.fragment
                    or (url.scheme != "https" and not (
                        url.scheme == "http" and url.hostname in {"127.0.0.1", "::1", "localhost"}
                    ))):
                raise ValueError("Decision webhook requires HTTPS or HTTP loopback")
            if len(self.decision_webhook_secret.get_secret_value()) < 32:
                raise ValueError("Decision webhook secret must contain at least 32 characters")
        return self


def log_event(logger: logging.Logger, level: int, event: str) -> None:
    import json

    logger.log(level, json.dumps({"event": event}))
