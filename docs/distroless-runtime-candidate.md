# Distroless runtime experiment

A pinned Debian 13 distroless Python 3.13 candidate built and ran as
UID 65532 with a read-only root filesystem, all capabilities dropped,
and a writable temporary volume for SQLite. Alembic reached head. The
HTTP readiness probe and a benign moderation request succeeded. Imports
verified CPython 3.13.5, SQLite 3.46.1, OpenSSL 3.5.9, psycopg's binary
libpq backend, Redis client 6.4.0, FastAPI 0.165.0 and Pillow 13.0.0.
Live PostgreSQL and Redis, ONNX, PyTorch and media tool execution were
verified on other project profiles or remain open for this candidate.

| Measurement | Trixie Foundation image | Distroless candidate |
| --- | ---: | ---: |
| Image bytes | 85,123,750 | 162,471,615 |
| Readiness probe, one observation in each environment | 3,100 ms | 5,897 ms |
| Debian packages detected | 87 | 38 |
| Python packages detected | 52 | 38 |
| CycloneDX components | 140 | 77 |
| Blocking findings | 53 HIGH | 35 HIGH |
| Scanner-listed fixes | 0 | 0 |

The readiness probes ran in separate environments with retry intervals.
They establish that the applications started. A controlled benchmark is
still required to compare startup latency.

Trivy v0.76.2 identified the candidate's Debian 13 inventory. Direct
`dpkg` status metadata and Python package metadata confirmed the candidate
package counts. All 35 blockers matched installed versions. The new
package set includes HIGH findings in Debian's Python 3.13 packages and
`libexpat1`, alongside retained blockers in libraries including OpenSSL
and SQLite. The remaining findings, increased image size and outstanding
compatibility coverage keep the candidate out of the default release.
[Candidate scan, SBOM and inventory](evidence/distroless-runtime-candidate.tar.gz)
· [Trixie comparison artifact](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46368024350/artifacts/15352928113)

The candidate image ID is
`sha256:f16d357d0d0ed2b1f81880d8a87c773f7a47713ecb45dfc895413045e284ae0f`.
The experiment uses pinned Linux amd64 manifests listed in
[`Dockerfile.distroless`](../p0/Dockerfile.distroless). From `p0`:

```bash
docker build --secret id=pip_ca,src=/etc/ssl/certs/ca-certificates.crt \
  -f Dockerfile.distroless -t kavach-candidate-distroless:local .
docker run --rm --read-only --cap-drop=ALL --security-opt=no-new-privileges \
  --tmpfs /data:uid=65532,gid=65532 kavach-candidate-distroless:local \
  -m alembic upgrade head
trivy image --format json --output container-scan.json kavach-candidate-distroless:local
trivy image --format cyclonedx --output container-sbom.cdx.json kavach-candidate-distroless:local
```

Python dependencies resolve when the candidate builds. Use the attached
inventory and image ID for the measured result.


## Automated compatibility continuation

The separate [experimental compatibility workflow](../.github/workflows/distroless-compatibility.yml)
builds base, ONNX and media variants with the same pinned runtime; a manual
dispatch may include the optional larger CPU PyTorch profile. Each built
image receives independent scanner, SBOM, runtime package and eligibility
evidence. The default Trixie release pipeline is unchanged.

The workflow runs hardened SQLite migration, live PostgreSQL migration and
passport persistence, and Redis readiness plus a synthetic read/write
exercise. ONNX uses the generated constant-logit graph and actual local
adapter. The media profile checks PyAV native decoding, CTranslate2 CPU
support and faster-whisper import; it does not claim pretrained ASR or
external FFmpeg/video execution. The optional torch profile uses CPU
wheels and the existing tiny text and image checkpoint tests. No model
download or production promotion is performed.

These checks were authored for CI; their results are pending. Profile
counts must be compared separately, because optional native libraries add
different package sets. An engineering-compatible candidate is still
blocked unless security, representative validation and independent
authorization are satisfied.

The [46e30d1 experimental CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46373091768)
completed successfully across base, ONNX and native audio profiles. This
establishes the scoped compatibility checks described above, not full media
execution or optional PyTorch compatibility. Security clearance remains open.

CI log summaries for run 46373091768 (46e30d1) confirmed independent
image-bound counts: base 35 blockers, ONNX 35 blockers, native media
35 blockers, each with zero scanner-listed fixes. The ONNX adapter
reported one passing test; native media decoded 1600 generated samples.
These results are taken from the CI logs, not a new raw artifact download.
