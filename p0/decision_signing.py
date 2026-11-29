"""Optional Ed25519 signing with retained public verification keys."""

import hashlib
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from config import Settings

VerificationStatus = Literal["unsigned", "verified", "unknown_key", "invalid"]


class Signature(BaseModel):
    model_config = ConfigDict(extra="forbid")
    algorithm: Literal["Ed25519"] = "Ed25519"
    key_id: str = Field(pattern=r"^[a-f0-9]{64}$")
    value: str = Field(pattern=r"^[a-f0-9]{128}$")


def canonical(record: dict) -> bytes:
    return json.dumps(
        {key: value for key, value in record.items() if key != "signature"},
        sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":"),
    ).encode("ascii")


def read_key(path: Path) -> bytes:
    with path.open("rb") as stream:
        content = stream.read(4097)
    if len(content) > 4096:
        raise ValueError("Signing key file exceeds size limit")
    return content


class DecisionSigner:
    def __init__(self, private: str | None, public_directory: str | None) -> None:
        from cryptography.hazmat.primitives.serialization import load_pem_private_key, load_pem_public_key
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

        self.private: Ed25519PrivateKey | None = None
        self.active_id: str | None = None
        self.public: dict[str, Ed25519PublicKey] = {}
        if public_directory:
            directory = Path(public_directory)
            if not directory.is_dir():
                raise ValueError("Invalid verification key directory")
            for index, path in enumerate(directory.glob("*.pem")):
                if index >= 32:
                    raise ValueError("Verification key count exceeded")
                key = load_pem_public_key(read_key(path))
                if not isinstance(key, Ed25519PublicKey):
                    raise ValueError("Expected an Ed25519 public key")
                key_id = hashlib.sha256(key.public_bytes_raw()).hexdigest()
                self.public[key_id] = key
        if private:
            signing_key = load_pem_private_key(read_key(Path(private)), password=None)
            if not isinstance(signing_key, Ed25519PrivateKey):
                raise ValueError("Expected an Ed25519 private key")
            self.private = signing_key
            active_key = signing_key.public_key()
            self.active_id = hashlib.sha256(active_key.public_bytes_raw()).hexdigest()
            self.public[self.active_id] = active_key

    def sign(self, record: dict) -> Signature | None:
        if self.private is None or self.active_id is None:
            return None
        return Signature(key_id=self.active_id, value=self.private.sign(canonical(record)).hex())

    def verify(self, record: dict, signature: Signature) -> VerificationStatus:
        from cryptography.exceptions import InvalidSignature

        public = self.public.get(signature.key_id)
        if public is None:
            return "unknown_key"
        try:
            public.verify(bytes.fromhex(signature.value), canonical(record))
        except (InvalidSignature, ValueError, TypeError):
            return "invalid"
        return "verified"


def load_decision_signer(settings: Settings) -> DecisionSigner | None:
    if settings.decision_signing_key_path is None and settings.decision_verification_keys_path is None:
        return None
    try:
        return DecisionSigner(settings.decision_signing_key_path, settings.decision_verification_keys_path)
    except (ImportError, OSError, ValueError, TypeError):
        raise RuntimeError("Configured decision signing or verification keys could not be loaded") from None
