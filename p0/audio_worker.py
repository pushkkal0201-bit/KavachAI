"""Single-use, CPU-only speech worker. The parent owns its lifetime."""

import io
import json
import sys
from pathlib import Path

from audio_model import AudioModelManifest, MAX_SEGMENTS, MAX_SEGMENT_TEXT
from media import MAX_BYTES


def main() -> None:
    from faster_whisper import WhisperModel

    directory = Path(sys.argv[1])
    manifest = AudioModelManifest.load(Path(sys.argv[2]))
    manifest.verify(directory)
    audio = sys.stdin.buffer.read(MAX_BYTES + 1)
    if not audio or len(audio) > MAX_BYTES:
        raise ValueError("Audio size exceeded")
    model = WhisperModel(
        str(directory), device="cpu", compute_type="int8", cpu_threads=int(sys.argv[3]),
        num_workers=1, local_files_only=True,
    )
    segments, info = model.transcribe(
        io.BytesIO(audio), beam_size=1, vad_filter=True, condition_on_previous_text=False,
        max_new_tokens=128,
    )
    output: list[dict[str, str | float]] = []
    for segment in segments:
        text = segment.text.strip()
        if not text:
            continue
        if len(output) >= MAX_SEGMENTS or len(text) > MAX_SEGMENT_TEXT:
            raise ValueError("Transcript limit exceeded")
        output.append({"start": segment.start, "end": segment.end, "text": text})
    print(json.dumps({
        "revision": manifest.revision,
        "manifest_digest": manifest.digest,
        "language": info.language if output else None,
        "language_confidence": info.language_probability if output else None,
        "segments": output,
    }, allow_nan=False, ensure_ascii=True))


if __name__ == "__main__":
    main()
