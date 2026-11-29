# Security evidence and release gate

Baseline: [315fc29 CI scan](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46292180209/artifacts/15322846193).
The downloaded Trivy report contains 232 findings (226 OS and six Python).
There are 53 HIGH findings in Debian 13.8, zero CRITICAL findings, and no
listed fix version for any HIGH finding (46 affected, seven fix_deferred).
The Python entries all concern pip 24.0 (five MEDIUM, one LOW); the highest
listed fixed version is 26.2.0. Scanner status "fixed" means a fix is
available, not that the image is already patched. No disputed status was
reported in this artifact. No finding has been waived.

The CycloneDX 1.6 inventory has 141 components; the image identifier matches
the Trivy report, all listed component references are present, and dependency
references resolve. These are structural checks, not a full schema validation,
signature verification or proof of complete software inventory.

The next build upgrades pip and setuptools and refreshes the base image via
--pull. This is a candidate remediation; only a fresh scan can establish
which findings disappeared. Do not remove unresolved packages without testing
compatibility. Review vendor advisories, installed versions and actual runtime
exposure before making any exception. Unfixed does not mean safe.

CI publishes the original scan, SBOM and a machine-readable summary. A normal
engineering build can succeed while security findings remain. To enforce the
image security gate, manually run Foundation tests with enforce_release=true.
The gate rejects HIGH/CRITICAL findings and any finding with a listed fix.
No severity or fix-status filtering is applied to the stored evidence.

The separate Python dependency security workflow audits the base profile and
each optional ML/runtime profile with dependency resolution. Its matrix fails
on known vulnerabilities or scanner errors, with JSON artifacts when available.
The model profile resolves against default PyPI, not the exact CPU-wheel index
used by the container; audit the actually installed CPU/GPU environment before
release. Combined optional profiles also require installed-environment audits.

Passing these checks is necessary evidence but not production approval.
Representative model validation, deployment verification and review of
remaining lower-severity issues are still required.
