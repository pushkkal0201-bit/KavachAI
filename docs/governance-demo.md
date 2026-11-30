# Reproduce the governance demonstration

Run from the repository root in an isolated Python environment.

```bash
python -m pip install -r p0/requirements.txt -r p0/requirements-signing.txt ./sdk
python p0/demo_governance.py
```

The runner starts a loopback API with two separately bound SQLite databases
and ephemeral Ed25519 signing keys. It creates a scoped service credential,
verifies a denied request and rotation, saturates a tenant job budget,
and submits benign text and an in-memory PNG through moderation, privacy
and guardrails. It then verifies the Decision Passport, loads its Safety
Graph, resolves its review, replays the assessment and checks direct
cross-tenant denial. It exercises policy simulation and approval,
independent role approval, and attributed audit history.

To include the TypeScript live identity contract, install its dependencies
and pass `--typescript`.

```bash
npm --prefix sdk-typescript ci
python p0/demo_governance.py --typescript
```

To inspect an actual release, download and extract a trusted Foundation
container evidence bundle and add `--release-bundle /path/to/extracted`.
The observed run against the Trixie bundle from Foundation run
46368024350 showed 53 blockers and `production_eligible: false`. The
bundle must include the original scan, SBOM and runtime data. The
report rejects stale evidence. See the [Trust Center guide](release-trust-center.md).

For the separate CPU model deployment exercise, install ONNX Runtime
and ONNX and add `--onnx`. That exercise uses locally generated
constant-logit graphs to verify shadow inference, advisory canary stages,
pausing, rollback and signed deployment history. It prints measured
observations when the fixture produces evidence. In the observed
Linux run, CPython 3.12.14 and ONNX Runtime 1.32.0 reported one scored
shadow sample, one scored canary sample, and an 8.85 ms rollback HTTP
operation. These are single observations from the synthetic workload.

```bash
python -m pip install -r p0/requirements-onnx.txt onnx
python p0/demo_governance.py --typescript --onnx
```

The loopback process and temporary databases are removed on exit. If the
gateway fails to start, verify the virtual environment, ensure Alembic,
Uvicorn, the Python SDK and signing dependencies are installed, and check
that the system permits a loopback listener. If the TypeScript contract
fails to build, install Node.js 20+ and run `npm ci` in `sdk-typescript`.
Screenshots from live desktop/mobile browser runs are attached to the
Foundation workflow artifacts. Representative validation and production
promotion remain outside this synthetic demonstration.
