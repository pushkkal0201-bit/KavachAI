import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from opa_parity import compare_policy
from policies import AssessmentRequest, PolicySpec


def test_digest_must_be_checked_before_running_opa(tmp_path):
    rego = tmp_path / "fixture.rego"
    rego.write_text("package unused", encoding="utf-8")
    spec = PolicySpec(weights={"possible_email": 10}, escalation_threshold=10)
    with pytest.raises(ValueError, match="digest"):
        compare_policy(tmp_path / "missing-opa", rego, "0" * 64, spec, AssessmentRequest())


def test_real_opa_matches_native_review_and_rejects_unsupported_builtins(tmp_path):
    executable = os.environ.get("KAVACH_TEST_OPA")
    if not executable:
        pytest.skip("Requires verified local OPA binary")
    opa = Path(executable)
    policy = Path(__file__).resolve().parents[1] / "deploy/opa/review-priority.rego"
    digest = hashlib.sha256(policy.read_bytes()).hexdigest()
    spec = PolicySpec(weights={"possible_email": 10}, escalation_threshold=10)
    escalated = compare_policy(opa, policy, digest, spec, AssessmentRequest(signals=["possible_email"]))
    assert escalated["status"] == "matched"
    assert escalated["native"]["priority"] == "escalated"
    standard = compare_policy(opa, policy, digest, spec, AssessmentRequest())
    assert standard["status"] == "matched" and standard["native"]["priority"] == "standard"
    mismatch = tmp_path / "mismatch.rego"
    mismatch.write_text('package kavach.priority\nresult := {"decision": "REVIEW"}\n', encoding="utf-8")
    result = compare_policy(opa, mismatch, hashlib.sha256(mismatch.read_bytes()).hexdigest(),
                            spec, AssessmentRequest(signals=["possible_email"]))
    assert result["status"] == "mismatch" and result["native"]["priority"] == "escalated"
    incompatible = tmp_path / "fixture.rego"
    incompatible.write_text("package kavach.priority\nresult := time.now_ns()\n", encoding="utf-8")
    with pytest.raises(subprocess.CalledProcessError):
        compare_policy(opa, incompatible, hashlib.sha256(incompatible.read_bytes()).hexdigest(),
                       spec, AssessmentRequest())
