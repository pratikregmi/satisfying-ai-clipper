from pathlib import Path

from faster_whisper import WhisperModel

from backend.app.core.config import settings


def transcribe_video(
    video_path: Path,
    model_name: str | None = None,
) -> dict:
    model_name = model_name or settings.whisper_model
    if not video_path.exists():
        raise FileNotFoundError(
            f"Video file not found: {video_path}"
        )

    # Loaded per job, not kept, so its memory is free for Ollama afterwards.
    model = WhisperModel(
        model_name,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
    )

    segments, info = model.transcribe(
        str(video_path),
        beam_size=5,
        vad_filter=True,
    )

    transcript_segments = []

    for segment in segments:
        text = segment.text.strip()

        if not text:
            continue

        transcript_segments.append({
            "start_time": round(segment.start, 3),
            "end_time": round(segment.end, 3),
            "text": text,
        })

    return {
        "language": info.language,
        "language_probability": info.language_probability,
        "model_name": model_name,
        "segments": transcript_segments,
        "total_segments": len(transcript_segments),
    }
