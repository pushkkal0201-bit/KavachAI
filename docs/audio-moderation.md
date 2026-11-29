# Local audio moderation

Install `p0/requirements-audio.txt` in the service environment and migrate
the database with `alembic upgrade head` from `p0`. The audio intake endpoint
works without the speech dependency. Speech jobs require a configured local
checkpoint on the API and worker processes.

The smoke-tested [Systran faster-whisper Tiny snapshot](https://huggingface.co/Systran/faster-whisper-tiny/tree/d90ca5fe260221311c53c58e660288d3deb8d356)
is published under MIT and converts OpenAI Whisper Tiny to CTranslate2.
Download the four files listed in `p0/models/whisper-tiny.json` at that exact
revision into a dedicated model directory outside the repository. Configure
`KAVACH_AUDIO_MODEL_PATH` to that directory and
`KAVACH_AUDIO_MODEL_MANIFEST=models/whisper-tiny.json` when running from `p0`.
For another compatible lightweight checkpoint, use its own immutable revision
and SHA-256 manifest. Keep the manifest and model directory operator-controlled
and read-only during service operation.

Submit a base64-encoded PCM WAV using `POST /v1/media/audio/jobs` with a
`data` field. Poll `GET /v1/media/audio/jobs/{id}` and use
`POST /v1/media/audio/jobs/{id}/cancel` or `/retry` as needed. The API
accepts up to 4 MiB and 60 seconds of PCM with the format limits of the
existing WAV intake. It strips container metadata and stores the PCM in the
database for job recovery. Speech recognition runs in a single-use CPU child
with INT8 inference, two CPU threads by default and a 60-second job deadline.
Cancellation invalidates the lease and terminates the active speech child on its
next cancellation check. The timeout and CPU threads are configurable via
`KAVACH_AUDIO_TIMEOUT` and `KAVACH_AUDIO_CPU_THREADS`. Audio submissions
share the queue limit and have a separate retained-payload cap of eight by
default via `KAVACH_AUDIO_JOB_CAPACITY`.

Results include estimated time ranges, recognized language, model provenance
and an advisory text moderation finding per segment. Text scoring uses the
configured model for the speech language where available. Without that route,
findings include heuristic signals and explicitly report heuristic coverage.
Silence, missing classifiers and incomplete coverage cannot generate ALLOW.
Transcripts and results remain in the job database until the configured job
retention expires. Restrict access to that database and its backups.

Run `python audio_smoke.py` from `p0` against the pinned snapshot. The smoke
uses FFmpeg with libflite to generate synthetic speech and a disposable SQLite
database. The service does its own WAV and speech processing without a system
FFmpeg executable. On Linux x86-64 with an AMD EPYC 9V74, two logical CPUs of
container quota and Python 3.12, the 4.28-second clip completed in 2.757 seconds
from submission to observed completion. The speech process peaked at 322,464
KiB RSS and loaded a 75.5 MB weights file. This single cold-run measurement
excludes the API process memory. English transcription and timestamps were
verified on one synthetic example. Background noise, diverse speakers,
multilingual performance, language confidence calibration and moderation
accuracy require representative validation before release.
