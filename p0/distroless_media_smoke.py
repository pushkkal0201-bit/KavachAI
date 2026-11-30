"""Synthetic native audio decoding exercise; not pretrained ASR validation."""
from io import BytesIO
import wave


def main():
    import av
    import ctranslate2
    from faster_whisper import WhisperModel

    # Use generated silence, not downloaded or user-provided audio.
    buffer = BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 1600)
    buffer.seek(0)
    with av.open(buffer, format="wav") as container:
        samples = sum(frame.samples for frame in container.decode(audio=0))
    if samples != 1600:
        raise RuntimeError("Unexpected decoded audio length")
    if not ctranslate2.get_supported_compute_types("cpu") or not callable(WhisperModel):
        raise RuntimeError("CPU speech runtime is unavailable")
    print("PyAV decoded 1600 generated samples; CTranslate2 CPU and Whisper imports verified.")


if __name__ == "__main__":
    main()
