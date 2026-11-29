# Local video moderation

Install local FFmpeg and FFprobe and run the migrated service. Image and speech
coverage use the optional local checkpoint settings in the
[service guide](../p0/README.md) and [audio guide](audio-moderation.md).
The base CPU container omits FFmpeg. Supply both executables on the API
and worker PATH to enable video jobs.

Submit a base64-encoded MP4 or Matroska/WebM file in the JSON `data` field to
`POST /v1/media/video/jobs`. Poll `GET /v1/media/video/jobs/{id}` and use
`POST /v1/media/video/jobs/{id}/cancel` or `/retry` as needed.

The service accepts up to 4 MiB and probes a maximum of 60 seconds and 16
streams per clip. It samples up to 12 frames, starting at time zero, and
reports sample-grid timestamps. Set `KAVACH_VIDEO_SAMPLE_SECONDS` to
control the interval, which increases automatically to stay within the frame
budget. FFmpeg uses a single decoder and filter thread per command, bounded
dimensions and a restricted input protocol. The worker analyzes the first
audio and subtitle tracks when supported and reports how many tracks exist.
Subtitle coverage supports SubRip, WebVTT and MP4 text subtitles with up to
64 KiB of extracted text and 40 cues. Video commands share the job deadline
(`KAVACH_VIDEO_TIMEOUT`, default 90 seconds). Cancelling a running job kills
its active decoder or speech process. An active in-process classifier can
finish in memory under its existing executor limit. Temporary media is
removed on ordinary completion, cancellation and deadline expiry.

Results expose coverage for each stream type, sampled image scores,
timestamped speech and subtitle findings, and max scores by source and
category. These aggregate scores retain model-label semantics. Every result
routes to REVIEW. Unsupported or missing signals are exposed in coverage.
The database retains job results, including speech transcripts, for the job
retention period. Video and audio share the retained-payload cap configured
by `KAVACH_AUDIO_JOB_CAPACITY`.

Run `python video_smoke.py` with the documented FalconSai and Whisper Tiny
checkpoints. The smoke uses a five-second synthetic MP4 with a colored
landscape, a spoken gardening sentence and a synthetic contact address in
the subtitle. On the same Linux CPU host as the audio smoke, the API job
completed in 4.414 seconds with five real image scores, an English transcript,
and a subtitle finding at 0.5–3.0 seconds. Text moderation used heuristic
coverage in that run. Short events between samples, unselected tracks,
unsupported captions and ASR errors limit recall. Representative validation
and production approval remain pending.
