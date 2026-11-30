"""Read an operator-pinned container evidence bundle without granting release approval."""

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from authorization import Principal
from security_report import eligibility, summarize
from structured_output import parse_json

router = APIRouter(prefix="/v1/release-evidence")
MAX_EVIDENCE_BYTES = 16 * 1024 * 1024


class ReleaseFinding(BaseModel):
    id: str
    severity: str
    package: str
    installed: str
    fixed_version: str
    layer_index: int | None
    remediation_status: str
    runtime_attribution: str


class ReleaseEvidence(BaseModel):
    image_id: str
    scan_created_at: str
    sbom_spec: str
    sbom_components: int
    image_bytes: int
    runtime_user: str
    os_package_count: int
    python_package_count: int
    severity_counts: dict[str, int]
    blocker_count: int
    fix_count: int
    findings: list[ReleaseFinding]
    gates: dict[str, str]
    production_eligible: Literal[False] = False


def load_report(directory: Path, image_id: str) -> ReleaseEvidence:
    def read(filename: str) -> dict:
        with (directory / filename).open("rb") as stream:
            raw = stream.read(MAX_EVIDENCE_BYTES + 1)
        if len(raw) > MAX_EVIDENCE_BYTES:
            raise ValueError("Release document exceeds the size limit")
        document = parse_json(raw)
        if not isinstance(document, dict):
            raise ValueError("Release document must be an object")
        return document

    scan = read("container-scan.json")
    if scan.get("Metadata", {}).get("ImageID") != image_id:
        raise ValueError("Scan does not match pinned image")
    image = read("image-runtime.json")
    if (image.get("id") != image_id or not image.get("layers")
            or image["layers"] != scan["Metadata"].get("DiffIDs")):
        raise ValueError("Runtime metadata does not match pinned image")
    inventory = read("runtime-package-inventory.json")
    if not isinstance(inventory.get("os_packages"), dict) or not isinstance(inventory.get("installed"), list):
        raise ValueError("Runtime inventory is incomplete")
    summary = summarize(scan, read("container-sbom.cdx.json"), inventory)
    gates = eligibility(summary)["gates"]
    if gates["security"] == "evidence_missing_or_stale":
        raise ValueError("Release evidence is stale or invalid")
    gates.update(artifact_signature="not_assessed", dependency_audit="not_assessed",
                 production_serving="not_assessed", provenance="not_assessed")
    return ReleaseEvidence(
        image_id=image_id, scan_created_at=summary["scan_created_at"], sbom_spec=summary["sbom_spec"],
        sbom_components=summary["sbom_components"], severity_counts=summary["severity_counts"],
        image_bytes=image["bytes"], runtime_user=image["user"],
        os_package_count=len(inventory["os_packages"]),
        python_package_count=sum(len(group.get("Packages") or []) for group in scan["Results"]
                                 if group.get("Type") == "python-pkg"),
        blocker_count=summary["release_blockers"], fix_count=summary["fix_available"],
        findings=[ReleaseFinding.model_validate(item) for item in summary["findings"] if item["release_blocking"]],
        gates=gates,
    )


@router.get("")
def read_release_evidence(request: Request) -> ReleaseEvidence:
    principal: Principal | None = getattr(request.state, "principal", None)
    if principal is None or principal.role not in {"administrator", "auditor"}:
        raise HTTPException(403, "Named release audit role required")
    settings = request.app.state.settings
    if not settings.release_evidence_directory or not settings.release_image_id:
        raise HTTPException(404, "Release evidence has not been configured")
    try:
        return load_report(Path(settings.release_evidence_directory), settings.release_image_id)
    except (OSError, ValueError, AttributeError, KeyError, RecursionError, TypeError):
        raise HTTPException(503, "Release evidence is missing, stale or invalid") from None
