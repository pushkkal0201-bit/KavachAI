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

## Observed rescan at 2b4d39a

- [Foundation CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46292829746): all seven jobs passed.
- [Refreshed image evidence](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46292829746/artifacts/15323056238): 229 findings (54 HIGH, 80 MEDIUM, 82 LOW, 13 UNKNOWN; zero CRITICAL). 226 have no listed fix and three have listed fixes. All six original pip findings disappeared; the inventory contains pip 26.3. The inventory has 159 components and passes the automated structural consistency checks.
- Three findings concern setuptools 70.3.0, including one HIGH. Build logs and the SBOM confirm setuptools 84.2.1 is installed at its expected site-packages path. The SBOM also lists the old component without a file path, so attribution and reachability require investigation; no exemption is granted.
- [Dependency profile CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46292829788): base, audio, language, privacy and guardrails passed. Model and ONNX each reported nine advisory entries for Transformers 4.57.6 (including repeated identifiers and entries without fixes). Signing reported seven entries for cryptography 47.0.0 (including repeated identifiers). The audit lists fixes extending to Transformers 5.10.0 and cryptography 50.0.0.

## Candidate optional runtime upgrades

Both Transformers dependency profiles now require at least 5.10.0 within
major version 5; signing requires at least cryptography 50.0.0 within major
version 50. These are candidate security updates, not a claim of clearance.
Run the separate audit matrix again and review any unresolved entries.
The CPU smoke job constructs tiny randomly initialized local text and vision
checkpoints, tests actual adapter execution without downloading model weights,
and checks output labels and score contracts. The ONNX and signature regression
tests continue on Linux and Windows. Re-run the pinned Toxic-BERT and FalconSai
checkpoint evidence before promoting the updated runtime to a validated
deployment. Random model outputs are not evidence of representative accuracy.

## Verified at 283d278

[Engineering CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46293260000) and [all eight dependency profiles](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46293259988) passed. The [image scan and inventory](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46293260000/artifacts/15322338576) still contain 229 findings, including 54 HIGH and 56 release-blocking entries. All three listed fixes concern setuptools 70.3.0. The SBOM contains setuptools 84.2.1 at its installed metadata path and an additional 70.3.0 component without a file path. No attribution exemption is justified yet. CI now also inventories final runtime package metadata and bundled wheels to support investigation. This is evidence gathering, not an automatic waiver or full reachability analysis.

## Takeover baseline at f3de12f

The downloaded image report contains 229 findings, including 54 HIGH and
56 release-blocking entries. The CycloneDX 1.6 report inventories 159
components. Runtime inventory lists pip 26.3, setuptools 84.2.1 and wheel
0.46.3. It found a bundled setuptools 79.0.1 wheel and no installed
setuptools 70.3.0 metadata in its inspected paths. The scanner still reports
70.3.0 without a file path. The discrepancy stays open with no suppression.
[Image scan, SBOM and runtime inventory](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46295961094/artifacts/15324321626)

All 12 optional/base dependency profiles passed at the preceding commit,
including IndicLID, Fairlearn, MLflow and drift. The resolver audit and native
runtime regressions are separate checks. [Dependency security CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46295887033)

## Layer attribution at 744a598

The downloaded baseline artifact reports 56 release-blocking entries,
including 54 HIGH. The three setuptools 70.3.0 entries share uncompressed
layer ID `sha256:e8cc37c191d6ea5c045709616770d9499494832045d31fd8be9e068ee025f189`.
The image history maps that layer to the Python package installation step.
The scanner supplies no package path, and the separate final-runtime
inventory reports setuptools 84.2.1. The generated summary now retains
package path and layer metadata when supplied. The version attribution
remains unconfirmed, and all findings retain their release-gate status.
[Baseline scan and inventory](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46298638187/artifacts/15325056921)

The candidate uses the same explicitly pinned Debian Trixie base as the
baseline. A dependency stage assembles the application virtual environment
before copying it to the runtime. Final image evidence includes the dpkg
inventory and Python packaging metadata. A scanner attribution discrepancy
retains its original release-blocking status. See the
[release blocker register](RELEASE_BLOCKERS.md).

The staged image scan reduced the release-blocking count from 56 to 53.
The remaining 53 findings are HIGH. Unlike the baseline, the staged scan
has no entries with a listed fix. The CI-generated summaries support the
before-and-after comparison. The raw artifact storage endpoint denied
direct download in the development environment, so individual current
vendor dispositions still require independent review.
[Staged scan and runtime evidence](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46306018100/artifacts/15328200966)

## Pinned Debian runtime comparison

Both images passed the same Linux CPU base API, SDK smoke, migration
and hardened runtime checks. The probe measures time from the first
readiness request through curl retries, so it is a single coarse
measurement rather than a startup latency distribution.

| Profile | Image bytes | Debian packages | Probe ms | HIGH | CRITICAL | Blocks | Listed fixes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Trixie | 85,104,225 | 87 | 3087 | 53 | 0 | 53 | 0 |
| Bookworm | 87,188,488 | 105 | 3086 | 95 | 2 | 97 | 0 |

Trixie remains the default. Bookworm is larger and introduces additional
release blockers in the scanned configuration. Trivy evaluates each
distribution against its own vendor advisory coverage. These totals
do not establish individual applicability. Optional native and ML
profiles still need per-image qualification. [Comparison job](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46362248574)
