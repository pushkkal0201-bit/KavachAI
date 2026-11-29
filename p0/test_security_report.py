import copy

import pytest

from security_report import summarize


def evidence():
    image = "sha256:" + "a" * 64
    scan = {"SchemaVersion": 2, "Metadata": {"ImageID": image}, "Results": [{
        "Target": "test", "Class": "os-pkgs", "Vulnerabilities": [
            {"VulnerabilityID": "SYNTH-1", "PkgName": "example", "InstalledVersion": "1",
             "Severity": "HIGH", "Status": "fix_deferred"},
            {"VulnerabilityID": "SYNTH-2", "PkgName": "example", "InstalledVersion": "1",
             "Severity": "MEDIUM", "Status": "fixed", "FixedVersion": "2"},
            {"VulnerabilityID": "SYNTH-3", "PkgName": "example", "InstalledVersion": "1",
             "Severity": "LOW", "Status": "affected"},
        ],
    }]}
    sbom = {"bomFormat": "CycloneDX", "specVersion": "1.6",
            "metadata": {"component": {"bom-ref": "image", "properties": [
                {"name": "aquasecurity:trivy:ImageID", "value": image}]}},
            "components": [{"bom-ref": "component"}],
            "dependencies": [{"ref": "image", "dependsOn": ["component"]}]}
    return scan, sbom


def test_release_blockers_preserve_unfixed_and_fix_available():
    scan, sbom = evidence()
    result = summarize(scan, sbom)
    assert result["release_blockers"] == 2
    assert result["fix_available"] == 1
    assert result["no_fix_listed"] == 2
    assert result["approval"] == "not_assessed"
    assert len(result["findings"]) == 3
    assert result["severity_counts"] == {"HIGH": 1, "MEDIUM": 1, "LOW": 1}


def test_mismatched_image_rejected():
    scan, sbom = evidence()
    sbom["metadata"]["component"]["properties"][0]["value"] = "sha256:" + "b" * 64
    with pytest.raises(ValueError, match="identities differ"):
        summarize(scan, sbom)


def test_invalid_sbom_rejected():
    scan, sbom = evidence()
    bad = copy.deepcopy(sbom)
    bad["dependencies"][0]["dependsOn"] = ["absent"]
    with pytest.raises(ValueError, match="Unresolved"):
        summarize(scan, bad)
    bad = copy.deepcopy(sbom)
    bad["components"].append({"bom-ref": "component"})
    with pytest.raises(ValueError, match="duplicate"):
        summarize(scan, bad)


def test_no_findings_does_not_grant_approval():
    scan, sbom = evidence()
    scan["Results"][0].pop("Vulnerabilities")
    assert summarize(scan, sbom)["release_blockers"] == 0
    assert summarize(scan, sbom)["approval"] == "not_assessed"


def test_summary_retains_unconfirmed_layer_attribution():
    scan, sbom = evidence()
    finding = scan["Results"][0]["Vulnerabilities"][0]
    scan["Metadata"]["DiffIDs"] = ["sha256:base", "sha256:install"]
    finding["Layer"] = {"DiffID": "sha256:install", "Digest": "sha256:layer"}
    report = summarize(scan, sbom)
    issue = next(row for row in report["findings"] if row["id"] == finding["VulnerabilityID"])
    assert issue["layer_index"] == 1
    assert issue["layer_digest"] == "sha256:layer"
    assert issue["package_path"] is None
    assert issue["release_blocking"] is True


def test_runtime_attribution_does_not_waive_findings():
    scan, sbom = evidence()
    summary = summarize(scan, sbom, {"os_packages": {"example": "1"}})
    assert all(row["runtime_attribution"] == "confirmed_installed" for row in summary["findings"])
    assert summary["release_blockers"] == 2


def test_eligibility_requires_fresh_evidence_and_independent_review():
    from datetime import datetime, timezone

    from security_report import eligibility

    now = datetime(2026, 11, 29, tzinfo=timezone.utc)
    for stamp, blockers, expected in [
        (None, 0, "evidence_missing_or_stale"),
        ("2026-11-01T00:00:00Z", 0, "evidence_missing_or_stale"),
        ("2026-11-28T00:00:00Z", 1, "blocked"),
        ("2026-11-28T00:00:00Z", 0, "awaiting_independent_review"),
    ]:
        result = eligibility({"scan_created_at": stamp, "release_blockers": blockers}, now)
        assert result["gates"]["security"] == expected
        assert result["production_eligible"] is False
