# Offline OPA policy parity

The optional adapter checks one local Rego document against the existing
native review-priority calculation. It sends only known signal categories,
policy weights and the escalation threshold using a constrained OPA
subprocess. The policy digest must match the operator's trusted version
before OPA runs. Evaluation uses a small builtin allowlist, disabled
network capabilities and a subprocess deadline.

Supply a verified OPA binary and a simulation JSON file with the same
`policy` and `signals` fields used by native review-priority simulation.

```sh
python opa_parity.py /path/to/opa ../deploy/opa/review-priority.rego SHA256 /private/simulation.json
```

A disagreement exits with status 1 and returns the native advisory result.
Invalid inputs or an unavailable engine exit with status 2. The command
runs offline and has no permission to activate a policy or change a review.
Linux tests checked actual OPA 1.10.1, including parity for both review
priorities, mismatch detection and rejection of an unapproved builtin.
Signed bundle distribution and Cosign attestations remain open.
