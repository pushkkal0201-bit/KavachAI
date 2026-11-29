"""Inspect Trivy evidence and distinguish engineering CI from release clearance."""
import argparse
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path


def summarize(scan, sbom, runtime=None):
    if scan.get("SchemaVersion") != 2:
        raise ValueError("Expected Trivy schema version 2")
    image = scan.get("Metadata", {}).get("ImageID")
    results = scan.get("Results")
    if not isinstance(image, str) or not image.startswith("sha256:") or not isinstance(results, list) or not results:
        raise ValueError("Missing scanned image identity or results")
    if sbom.get("bomFormat") != "CycloneDX" or not sbom.get("specVersion"):
        raise ValueError("Expected CycloneDX inventory")
    root = sbom.get("metadata", {}).get("component", {})
    properties = {p["name"]: p["value"] for p in root.get("properties", [])}
    if properties.get("aquasecurity:trivy:ImageID") != image:
        raise ValueError("SBOM and scan image identities differ")
    components = sbom.get("components")
    if not isinstance(components, list) or not components:
        raise ValueError("Missing SBOM inventory")
    refs = [root.get("bom-ref"), *(c.get("bom-ref") for c in components)]
    if not all(isinstance(ref, str) and ref for ref in refs) or len(set(refs)) != len(refs):
        raise ValueError("Missing or duplicate SBOM component reference")
    known_refs = set(refs)
    for dependency in sbom.get("dependencies", []):
        if any(ref not in known_refs for ref in [dependency.get("ref"), *dependency.get("dependsOn", [])]):
            raise ValueError("Unresolved SBOM dependency reference")

    diff_ids = scan.get("Metadata", {}).get("DiffIDs") or []
    layer_positions = {diff_id: index for index, diff_id in enumerate(diff_ids)}
    runtime = runtime or {}
    findings = []
    for target in results:
        for v in target.get("Vulnerabilities") or []:
            severity = v["Severity"].upper()
            status = v.get("Status") or "unknown"
            fixed_version = v.get("FixedVersion") or ""
            layer = v.get("Layer") or {}
            diff_id = layer.get("DiffID")
            name, version = v["PkgName"], v["InstalledVersion"]
            if target.get("Class") == "os-pkgs":
                confirmed = runtime.get("os_packages", {}).get(name) == version
            else:
                confirmed = any(row.get("name") == name and row.get("version") == version
                                for row in runtime.get("installed", []))
            findings.append({
                "ecosystem": target.get("Type"),
                "advisory": v.get("PrimaryURL"),
                "scanner_source": v.get("DataSource"),
                "runtime_attribution": "confirmed_installed" if confirmed else "unconfirmed",
                "runtime_applicability": "requires_review",
                "remediation_status": "fix_listed" if fixed_version else "no_fix_listed",
                "target": target.get("Target", "unknown"),
                "class": target.get("Class", "unknown"),
                "id": v["VulnerabilityID"],
                "package": v["PkgName"],
                "installed": v["InstalledVersion"],
                "severity": severity,
                "scanner_status": status,
                "fix_available": bool(fixed_version),
                "fixed_version": fixed_version,
                "package_path": v.get("PkgPath"),
                "layer_digest": layer.get("Digest"),
                "layer_diff_id": diff_id,
                "layer_index": layer_positions.get(diff_id),
                # A scanner status of 'fixed' describes availability of a fix,
                # not proof that this scanned image has installed it.
                "release_blocking": severity in {"HIGH", "CRITICAL"} or bool(fixed_version),
            })
    findings.sort(key=lambda x: (x["severity"], x["package"], x["id"], x["target"]))
    return {
        "image_id": image,
        "artifact_name": scan.get("ArtifactName"),
        "scanner": scan.get("Trivy", {}),
        "scan_created_at": scan.get("CreatedAt"),
        "sbom_spec": sbom["specVersion"],
        "sbom_components": len(components),
        "severity_counts": dict(Counter(v["severity"] for v in findings)),
        "scanner_status_counts": dict(Counter(v["scanner_status"] for v in findings)),
        "fix_available": sum(v["fix_available"] for v in findings),
        "no_fix_listed": sum(not v["fix_available"] for v in findings),
        "release_blockers": sum(v["release_blocking"] for v in findings),
        "findings": findings,
        "blocking_packages": [
            {"package": package, "version": version, "ecosystem": ecosystem,
             "runtime_attribution": attribution, "count": count}
            for (package, version, ecosystem, attribution), count in sorted(Counter(
                (v["package"], v["installed"], v["ecosystem"] or "unknown", v["runtime_attribution"])
                for v in findings if v["release_blocking"]
            ).items())
        ],
        "approval": "not_assessed",
    }



def eligibility(summary, now=None):
    now = now or datetime.now(timezone.utc)
    try:
        scanned = datetime.fromisoformat(summary["scan_created_at"].replace("Z", "+00:00"))
        fresh = now - timedelta(days=7) <= scanned <= now
    except (AttributeError, KeyError, TypeError, ValueError):
        fresh = False
    security = ("evidence_missing_or_stale" if not fresh else
                "blocked" if summary["release_blockers"] else "awaiting_independent_review")
    return {
        "image_id": summary.get("image_id"), "scan_created_at": summary.get("scan_created_at"),
        "gates": {"engineering": "not_assessed", "security": security,
                  "representative_validation": "not_assessed", "independent_authorization": "not_assessed"},
        "production_eligible": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scan", type=Path)
    parser.add_argument("sbom", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runtime-inventory", type=Path)
    parser.add_argument("--eligibility", type=Path)
    parser.add_argument("--enforce", action="store_true")
    args = parser.parse_args()
    runtime = json.loads(args.runtime_inventory.read_text(encoding="utf-8")) if args.runtime_inventory else None
    result = summarize(json.loads(args.scan.read_text(encoding="utf-8")),
                       json.loads(args.sbom.read_text(encoding="utf-8")), runtime)
    gate = eligibility(result)
    if args.eligibility:
        args.eligibility.write_text(json.dumps(gate, indent=2) + "\n", encoding="utf-8")
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "findings"}, indent=2))
    if args.enforce and gate["gates"]["security"] != "awaiting_independent_review":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
