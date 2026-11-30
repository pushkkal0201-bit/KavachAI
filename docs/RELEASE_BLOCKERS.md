# Release blockers

Production remains blocked. Engineering CI, container security,
representative validation and independent authorization are separate gates.
The [baseline scan](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46304712159/artifacts/15327388216)
recorded 56 blocking entries, 54 HIGH. The scanner reported 226 findings
without a listed fix. The [staged-image scan](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46306018100/artifacts/15328200966)
reports 53 blockers, all HIGH, and zero findings with a listed fix.
The downloadable artifact store returned HTTP 403 in this environment.
The comparison uses the CI-generated summaries.

| ID | Subsystem and severity | Status | Cause and dependencies | Required remediation and verification |
| --- | --- | --- | --- | --- |
| SEC-001 | Debian runtime, HIGH | OPEN | The baseline uses Debian Trixie and its distribution security feed. | Match every remaining blocking package to the installed dpkg version and vendor advisory. Apply compatible vendor updates or verify a slimmer runtime. Rescan without exclusions. |
| SEC-002 | Python packaging, HIGH | REMEDIATED | Trivy reported setuptools 70.3.0 without a package path. The final runtime previously reported 84.2.1. | Scan the pinned staged image, compare installed metadata, bundled wheels and layer identities. Preserve unresolved findings until confirmed. |
| SEC-003 | Dependency and image clearance, HIGH | OPEN | Baseline profile audits passed, while the container gate remained blocked. | Verify the actual assembled runtime and optional profiles separately. Review fresh matched scan and SBOM evidence before clearance. |
| TEN-001 | Shared-process tenancy, HIGH | IN_PROGRESS | Shared API supports separately bound SQLite and PostgreSQL databases and distinct Redis servers. | Isolate tenant runtime, data, credentials, workers, cache and webhooks. Verify cross-tenant requests and historical data preservation on both databases. |
| IAM-001 | Enterprise identity, HIGH | IN_PROGRESS | Managed scopes, role changes and independent role approval are implemented; keyfile administrators retain recovery authority. | Independently review the full IAM surface and verify advanced administrative approval policies. |
| TEN-002 | Resource governance, HIGH | IN_PROGRESS | The opt-in governor bounds requests, job queues, inference, evaluation samples, media intake and runtime, candidate sampling, retention and webhook attempts. | Verify new transactional webhook admission and retained-row limits; verify distributed fairness and sustained load, broad storage accounting, and extend failure recovery coverage. |
| EVAL-001 | Representative validation, HIGH | EXTERNALLY_BLOCKED | Independently reviewed, appropriately licensed representative datasets and model evidence are unavailable. | Evaluate digest-pinned models with separate validation and held-out splits and record independent review. |
| AUTH-001 | Production authorization, HIGH | EXTERNALLY_BLOCKED | Independent authorization depends on security, representative evidence and validated deployment controls. | An independent authorized reviewer must approve the specific release and record evidence. |
| PROD-001 | Product completion, MEDIUM | OPEN | The dashboard matrix and development plan retain incomplete workflows and integrations. | Verify each remaining deliverable and the complete reproducible demonstration. |

Foundation publishes `release-eligibility.json` with the matching image
identity and security gate status. The scanner evidence check has a
seven-day freshness window. Production eligibility stays false while
independent evidence and authorization are outstanding.

The pinned Bookworm candidate passed base runtime compatibility checks
and returned 97 blocks, including two CRITICAL findings. Trixie remains
the default with 53 HIGH blockers and no scanner-listed fixes.
See the [runtime comparison](security-release.md#pinned-debian-runtime-comparison).


Foundation run [46366527329](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46366527329)
built and scanned Trixie image
`sha256:b16c313d5d8b7dfd56160315d850cbdda38efebbd5db152ee551501da75a696a`.
It was 85,114,248 bytes with a 1,055 ms readiness probe and still had 53
HIGH blockers with no scanner-listed fixes. The artifact store returned
HTTP 403 to direct downloads. CI now emits the Trixie blocking findings'
identifiers and package attribution in the comparison job log alongside
the downloadable scan evidence.

The [individual Trixie blocker review](trixie-blocker-review.md) maps all
53 affected binary-package entries to 13 Debian advisories. The 30
November tracker snapshot confirms no published Trixie fix across that
set. All entries remain open.

The [Release Trust Center](release-trust-center.md) verifies the identity
of the selected scan and SBOM and displays each blocking finding.

The [distroless experiment](distroless-runtime-candidate.md) found 35
HIGH blockers in a different pinned Debian 13 runtime. It passed the
non-root read-only SQLite smoke test. The candidate remains blocked
and keeps separate experimental evidence.

The experimental distroless compatibility workflow adds separate base,
ONNX, media and opt-in CPU PyTorch checks and scans. It does not replace
the Trixie release image or resolve any blocker until actual matched
compatibility and security evidence is reviewed.

Foundation [46373091692](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46373091692)
passed all ten jobs at 46e30d1, including the transactional outbox
regressions. Experimental [46373091768](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46373091768)
passed all three compatibility profiles; each reported 35 blockers and
zero scanner-listed fixes. Broader media and optional CPU PyTorch tests
remain open. The security gate is unchanged.
