# Release Trust Center

Use the read-only Trust Center to inspect a specific CI-scanned image.
Retrieve a trusted Foundation container evidence bundle and place the
following files in one operator-controlled directory.

- `container-scan.json`
- `container-sbom.cdx.json`
- `image-runtime.json`
- `runtime-package-inventory.json`

Set `KAVACH_RELEASE_EVIDENCE_DIRECTORY` to that directory and
`KAVACH_RELEASE_IMAGE_ID` to the exact image ID recorded in the bundle.
The API matches the pinned image ID and layer order against the scan,
checks CycloneDX identity and dependency references, and recomputes
the security gate. Evidence older than seven days is rejected. A named
administrator or auditor can read `GET /v1/release-evidence` and open
Release Trust Center in the dashboard. Granular managed auditors require
`release:read`. The API presents the image configuration ID produced by
the container build. Use an OCI manifest digest for registry signature
verification.

The production eligibility field remains false. The panel reports security
evidence independently of engineering, provenance, signatures, dependency
audit, representative validation, serving controls and production
authorization. Gates without artifact-bound evidence display their
unassessed status. The evidence directory must be protected against
unauthorized writes.

## Optional Cosign verifier

Use the independently verified upstream Linux amd64 Cosign v3.1.6 binary.
KavachAI pins its SHA-256 to
`318a99ade4156a0c4113aa983b46c0a0830fa7896a096c63121ee47b610a94c6`
and checks the executable before use. The upstream release bundle
was verified with Sigstore Python using the project signer
`keyless@projectsigstore.iam.gserviceaccount.com` and issuer
`https://accounts.google.com`. Obtain the executable and bundle from the
[upstream release](https://github.com/sigstore/cosign/releases/tag/v3.1.6).

From `p0`, use an independently trusted local public key or specify
the exact approved certificate identity and HTTPS OIDC issuer.

```bash
python artifact_verification.py --cosign /opt/tools/cosign \
  --key /etc/kavach/release.pub --bundle ./artifact.sigstore.json \
  --digest "$ARTIFACT_SHA256" blob ./artifact.bin

python artifact_verification.py --cosign /opt/tools/cosign \
  --identity "$RELEASE_SIGNER" --issuer "$RELEASE_ISSUER" \
  image "$OCI_IMAGE_AT_DIGEST"
```

Use `sbom` for a digest-bound CycloneDX attestation or `provenance` for
a digest-bound SLSA provenance v1 attestation. Keep the executable,
local keys, bundles and artifacts operator-owned. Successful verification
prints the artifact digest and verifier identity. Failure exits nonzero.
Local blob and registry image verification were exercised against upstream
Cosign release artifacts. The same registry digest did not satisfy the
CycloneDX or SLSA attestation checks. KavachAI release attestations,
artifact-bound dependency audit integration and independent production
authorization remain open.
