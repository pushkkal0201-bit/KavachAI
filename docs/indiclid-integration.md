# IndicLID candidate integration

The upstream [README](https://github.com/AI4Bharat/IndicLID) declares MIT
for code and models. Exact release redistribution clearance is still pending.
The [v1.0 assets](https://github.com/AI4Bharat/IndicLID/releases/tag/v1.0) do not
provide SHA-256 digests in GitHub release metadata. Do not treat the local
manifest as independent upstream authenticity verification.

This adapter uses the documented native and roman first-stage fastText models,
not the full IndicLID ensemble. It intentionally excludes the upstream BERT
pickle loader and remote tokenizer download. It is CPU-only, local, and
advisory. Official fasttext 0.9.3 is an isolated optional runtime; native
Windows source-build compatibility remains unverified. The default service
works without it on both platforms. The Linux CI uses a generated tiny
synthetic fastText classifier, not pretrained IndicLID weights.

After independent operator review of license, artifact provenance and safety,
supply trusted read-only absolute paths to the two .bin files and their
independently verified digests in a private JSON manifest with keys upstream
(AI4Bharat/IndicLID), release, license_review, native and roman (each with path
and sha256). Set KAVACH_INDICLID_MANIFEST to this manifest and install the
optional requirements in a separate local environment. Only use approved
artifacts; native binary parsing is not a sandbox. Keep files immutable to
avoid races between verification and loading. No weights or external datasets
are bundled or downloaded by this integration.

Candidate script selection abstains on mixed scripts and short input.
A score of 0.8 and top-two gap of 0.2 are conservative candidate parameters,
not validated confidence thresholds. Script suffix and language codes are
preserved by identify(); the existing two-letter serving route selects only
configured classifiers. Unsupported, uncertain or unavailable routes remain
REVIEW. A Hindi language guess is not a Hindi toxicity prediction.
An explicitly configured but invalid manifest disables detection rather than
silently substituting another detector. Remove the environment setting to
restore the original Lingua behavior. No schema migration.

```sh
python -m pytest -q test_indiclid_adapter.py
```

Real upstream checkpoint compatibility, accuracy, Hindi/Hinglish representative
evaluation, Windows native runtime and benchmark remain pending. No production
approval is granted.

The native runtime test derives a tiny classifier from benign phrases and
explicit finite synthetic starting vectors. It reloads the local binary
after SHA-256 verification and exercises actual batch prediction through the
adapter. Tests with digest mismatches or abstention remain separate.
The CI matrix probes the official package on Linux and Windows. Results
for the upstream release weights still require independently verified
artifacts and license review.

The first Windows runtime job reached MSVC but the upstream build omitted
the C++17 switch, so compilation stopped at std::string_view. The CI
profile now sets `CL=/std:c++17 /utf-8` for this source build. In Windows
PowerShell, set `$env:CL = '/std:c++17 /utf-8'` before installing the optional
profile with Microsoft C++ Build Tools available.

The C++17 setting advanced the Windows build to a separate upstream use of
the POSIX `ssize_t` name. The optional installer uses a small, temporary
MSVC compatibility header mapping that name to Python's native signed
size type. It leaves the published fastText source archive unchanged and
checks the actual installed runtime in CI. To keep caches on the development
drive, run the installer with your virtual-environment Python and
`-CacheDirectory D:\DevCache`. Native verification is tracked separately
from verification of the IndicLID release weights.

Both native runtime jobs passed at 70cba61. The Windows check built official
fastText 0.9.3 using the MSVC compatibility installer, then loaded a
digest-checked fixture and exercised real Hindi/English batch prediction.
This establishes the runtime path on Windows, while upstream pretrained
quality remains unverified.
[Linux and Windows runtime CI](https://github.com/pushkkal0201-bit/KavachAI/actions/runs/46297762241)
