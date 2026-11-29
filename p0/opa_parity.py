"""Compare local trusted Rego with the native advisory review policy."""

import argparse
import hashlib
import hmac
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from policies import AssessmentRequest, PolicySpec, PolicyVersion, evaluate_risk
from structured_output import parse_json

MAX_POLICY_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 512 * 1024
BUILTINS = {"assign", "eq", "equal", "gte", "object.get", "sum", "internal.member_2", "internal.member_3"}
QUERY = "data.kavach.priority.result"


def run_json(command: list[str], data: bytes | None = None) -> dict:
    process = subprocess.run(
        command, input=data, capture_output=True, timeout=5, check=True,
    )
    if len(process.stdout) > MAX_RESPONSE_BYTES:
        raise ValueError("OPA output exceeds limit")
    result = parse_json(process.stdout)
    if not isinstance(result, dict):
        raise ValueError("OPA output must be a JSON object")
    return result


def compare_policy(
    executable: Path, policy: Path, expected_digest: str, spec: PolicySpec, request: AssessmentRequest,
) -> dict:
    if not policy.is_file() or policy.is_symlink() or policy.suffix != ".rego":
        raise ValueError("Expected a trusted local Rego document")
    with policy.open("rb") as source:
        content = source.read(MAX_POLICY_BYTES + 1)
    digest = hashlib.sha256(content).hexdigest()
    if len(content) > MAX_POLICY_BYTES or not hmac.compare_digest(digest, expected_digest):
        raise ValueError("Policy digest mismatch or input limit exceeded")
    executable_path = str(executable.resolve(strict=True))
    capabilities = run_json([executable_path, "capabilities", "--current"])
    capabilities["builtins"] = [item for item in capabilities["builtins"] if item["name"] in BUILTINS]
    capabilities["allow_net"] = []
    native = evaluate_risk(
        request.signals, PolicyVersion(id="0" * 32, created_at=0, **spec.model_dump()),
    ).model_dump(exclude={"policy_id"})
    payload = {**spec.model_dump(), "signals": sorted(set(request.signals))}
    with TemporaryDirectory(prefix="kavach-opa-") as temp:
        directory = Path(temp)
        rego = directory / "priority.rego"
        rego.write_bytes(content)
        restricted = directory / "capabilities.json"
        restricted.write_text(json.dumps(capabilities), encoding="utf-8")
        result = run_json([
            executable_path, "eval", "--format", "json", "--strict-builtin-errors",
            "--data", str(rego), "--capabilities", str(restricted), "--stdin-input", QUERY,
        ], json.dumps(payload).encode())
    values = result.get("result") or []
    expressions = values[0]["expressions"] if len(values) == 1 else []
    candidate = expressions[0].get("value") if len(expressions) == 1 else None
    # Return only the native result and the parity flag. Rego output is never a verdict.
    matches = isinstance(candidate, dict) and json.dumps(candidate, sort_keys=True) == json.dumps(native, sort_keys=True)
    return {"policy_sha256": digest, "status": "matched" if matches else "mismatch", "native": native}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("opa", type=Path)
    parser.add_argument("policy", type=Path)
    parser.add_argument("sha256")
    parser.add_argument("simulation", type=Path)
    args = parser.parse_args()
    try:
        with args.simulation.open("rb") as source:
            raw = source.read(16385)
        if len(raw) > 16384:
            raise ValueError("Simulation exceeds limit")
        simulation = parse_json(raw)
        if not isinstance(simulation, dict):
            raise ValueError("Simulation must be a JSON object")
        spec = PolicySpec.model_validate(simulation["policy"])
        request = AssessmentRequest.model_validate({"signals": simulation["signals"]})
        result = compare_policy(args.opa, args.policy, args.sha256, spec, request)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        parser.exit(2, "OPA or simulation unavailable. No parity decision made.\n")
    print(json.dumps(result, allow_nan=False))
    if result["status"] != "matched":
        parser.exit(1)


if __name__ == "__main__":
    main()
