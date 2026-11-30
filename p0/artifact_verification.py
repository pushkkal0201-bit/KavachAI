"""Operator CLI for verified Cosign checks on digest-bound release artifacts."""

import argparse
from hashlib import file_digest
from json import dumps
from pathlib import Path
import re
import subprocess

COSIGN_VERSION = "v3.1.6"
# Linux amd64 release verified separately using sigstore-python and the upstream bundle.
COSIGN_SHA256 = "318a99ade4156a0c4113aa983b46c0a0830fa7896a096c63121ee47b610a94c6"
SHA256 = re.compile(r"sha256:[a-f0-9]{64}")
IMAGE = re.compile(r"[a-z0-9][a-z0-9.:-]*(?:/[a-z0-9][a-z0-9._-]*)+@(?P<digest>sha256:[a-f0-9]{64})")


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return "sha256:" + file_digest(file, "sha256").hexdigest()


def trusted_flags(key: Path | None, identity: str | None, issuer: str | None) -> list[str]:
    if key is not None and identity is None and issuer is None:
        path = key.resolve(strict=True)
        if not path.is_file():
            raise ValueError("Expected a pinned local public key file")
        return ["--key", str(path)]
    if key is None and identity and issuer and issuer.startswith("https://"):
        return ["--certificate-identity", identity, "--certificate-oidc-issuer", issuer]
    raise ValueError("Choose a local public key or an exact verification identity and HTTPS issuer")


def verify(binary: Path, kind: str, subject: str, *, expected_digest: str | None = None,
           bundle: Path | None = None, key: Path | None = None,
           identity: str | None = None, issuer: str | None = None) -> dict[str, str]:
    binary = binary.resolve(strict=True)
    if sha256(binary) != f"sha256:{COSIGN_SHA256}":
        raise ValueError("Cosign binary digest does not match the independently verified release")
    flags = trusted_flags(key, identity, issuer)
    if kind == "blob":
        path = Path(subject).resolve(strict=True)
        if expected_digest is None or not SHA256.fullmatch(expected_digest) or sha256(path) != expected_digest:
            raise ValueError("Artifact digest mismatch")
        if bundle is None:
            raise ValueError("A local Sigstore bundle is required")
        command = ["verify-blob", "--bundle", str(bundle.resolve(strict=True)), *flags, str(path)]
        digest = expected_digest
    elif kind in {"image", "sbom", "provenance"}:
        match = IMAGE.fullmatch(subject)
        if match is None or expected_digest is not None or bundle is not None:
            raise ValueError("Expected a digest-pinned registry image")
        digest = match["digest"]
        command = ["verify", "--check-claims=true", *flags, subject]
        if kind != "image":
            predicate = "cyclonedx" if kind == "sbom" else "slsaprovenance1"
            command = ["verify-attestation", "--check-claims=true", "--type", predicate, *flags, subject]
    else:
        raise ValueError("Unknown artifact kind")

    result = subprocess.run([str(binary), *command], check=False, timeout=120,
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if result.returncode:
        raise ValueError("Cosign rejected the signature or attestation")
    if kind == "blob" and sha256(path) != digest:
        raise ValueError("Artifact changed during verification")
    return {"kind": kind, "artifact_digest": digest, "status": "verified",
            "cosign_version": COSIGN_VERSION, "cosign_sha256": COSIGN_SHA256}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cosign", type=Path, required=True)
    parser.add_argument("--key", type=Path)
    parser.add_argument("--identity")
    parser.add_argument("--issuer")
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--digest")
    parser.add_argument("kind", choices=("blob", "image", "sbom", "provenance"))
    parser.add_argument("subject")
    args = parser.parse_args()
    try:
        result = verify(args.cosign, args.kind, args.subject, expected_digest=args.digest,
                        bundle=args.bundle, key=args.key, identity=args.identity, issuer=args.issuer)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        print(dumps({"status": "verification_failed"}))
        return 1
    print(dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
