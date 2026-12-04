import io
import wave


def normalize_pcm_wav_bytes(data: bytes) -> bytes:
    """Replace streaming WAV length placeholders with the actual PCM length."""
    with wave.open(io.BytesIO(data), "rb") as source:
        params = source.getparams()
        frames = source.readframes(params.nframes)
    frame_size = params.nchannels * params.sampwidth
    if len(frames) % frame_size:
        raise ValueError("WAVの音声データがフレームの途中で切れています")
    output = io.BytesIO()
    with wave.open(output, "wb") as destination:
        destination.setparams(params._replace(nframes=len(frames) // frame_size))
        destination.writeframes(frames)
    return output.getvalue()


def actual_wav_duration_sec(path) -> float:
    with wave.open(str(path), "rb") as source:
        frame_size = source.getnchannels() * source.getsampwidth()
        frames = source.readframes(source.getnframes())
        return len(frames) / (frame_size * source.getframerate())
