"""Stages 1-4: transcript, scenes, thumbnails and scene-transcript matches."""

from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from backend.app.core.config import to_stored_path
from backend.app.models.scene import Scene
from backend.app.models.scene_transcript import SceneTranscriptMatch
from backend.app.models.transcription import Transcription, TranscriptSegment
from backend.app.models.video import Video
from backend.app.services.pipeline.progress import PipelineRun
from backend.app.services.scene_service import detect_scenes, generate_scene_thumbnails
from backend.app.services.scene_transcript_service import match_scenes_with_transcripts
from backend.app.services.transcription_service import transcribe_video
from backend.app.services.video_storage_service import (
    get_video_storage_paths,
    resolve_video_storage_path,
)


def resolve_video_path(video: Video) -> Path:
    """Resolve the original video inside its dedicated video folder."""

    paths = get_video_storage_paths(video.id)
    expected_directory = paths["original"].resolve()

    try:
        path = resolve_video_storage_path(
            video.id,
            video.file_path,
        )
    except ValueError as error:
        raise ValueError(
            f"Invalid original video path for video {video.id}: {error}"
        ) from error

    if not path.is_relative_to(expected_directory):
        raise ValueError(
            f"Video {video.id} original file is outside its original directory: {path}"
        )

    if not path.is_file():
        raise FileNotFoundError(
            f"Video file not found: {path}"
        )

    return path


def _run_transcription(db, video: Video, video_path: Path) -> dict:
    if not video.has_audio:
        return {
            "status": "skipped",
            "reason": "Video has no audio stream.",
        }

    job = db.scalar(
        select(Transcription).where(
            Transcription.video_id == video.id
        )
    )

    existing_segments = db.scalar(
        select(TranscriptSegment.id)
        .where(TranscriptSegment.video_id == video.id)
        .limit(1)
    )

    if job and job.status == "completed" and existing_segments:
        return {
            "status": "reused",
            "message": "Existing completed transcript reused.",
        }

    if job and job.status in {"pending", "processing"}:
        raise RuntimeError(
            "A transcription job is already running for this video."
        )

    result = transcribe_video(
        video_path=video_path,
        model_name=None,  # configured default (WHISPER_MODEL)
    )

    db.query(TranscriptSegment).filter(
        TranscriptSegment.video_id == video.id
    ).delete(synchronize_session=False)

    for item in result["segments"]:
        db.add(
            TranscriptSegment(
                video_id=video.id,
                start_time=item["start_time"],
                end_time=item["end_time"],
                text=item["text"],
            )
        )

    if job is None:
        job = Transcription(
            video_id=video.id,
            status="completed",
            model_name=result["model_name"],
        )
        db.add(job)

    job.status = "completed"
    job.language = result["language"]
    job.model_name = result["model_name"]
    job.error_message = None
    job.completed_at = datetime.utcnow()

    db.commit()

    return {
        "status": "completed",
        "total_segments": result["total_segments"],
        "language": result["language"],
        "model_name": result["model_name"],
    }


def _ensure_scenes(db, video: Video, video_path: Path) -> dict:
    scenes = db.scalars(
        select(Scene)
        .where(Scene.video_id == video.id)
        .order_by(Scene.scene_number)
    ).all()

    if scenes:
        return {
            "status": "reused",
            "total_scenes": len(scenes),
            "message": "Existing scenes reused; none were deleted.",
        }

    detected = detect_scenes(video_path)

    if not detected:
        raise RuntimeError(
            "Scene detection did not find any scenes."
        )

    scenes = [
        Scene(video_id=video.id, **item)
        for item in detected
    ]

    db.add_all(scenes)
    db.commit()

    return {
        "status": "completed",
        "total_scenes": len(scenes),
    }


def _ensure_thumbnails(db, video: Video, video_path: Path) -> dict:
    scenes = db.scalars(
        select(Scene)
        .where(Scene.video_id == video.id)
        .order_by(Scene.scene_number)
    ).all()

    if not scenes:
        raise RuntimeError(
            "Cannot generate thumbnails because no scenes exist."
        )

    output_dir = get_video_storage_paths(
        video.id
    )["scene_thumbnails"]

    output_dir.mkdir(parents=True, exist_ok=True)
    expected_directory = output_dir.resolve()

    missing = []

    for scene in scenes:
        if not scene.thumbnail_path:
            missing.append(scene)
            continue

        try:
            thumbnail_path = resolve_video_storage_path(
                video.id,
                scene.thumbnail_path,
            )

            if not thumbnail_path.is_relative_to(expected_directory):
                missing.append(scene)
                continue

            if not thumbnail_path.is_file():
                missing.append(scene)

        except (ValueError, OSError):
            missing.append(scene)

    if not missing:
        return {
            "status": "reused",
            "total_scenes": len(scenes),
            "thumbnails_created": 0,
        }

    # Regenerate all thumbnails if any are missing or invalid.
    generated_paths = generate_scene_thumbnails(
        video_path=video_path,
        scenes=scenes,
        output_dir=output_dir,
        frame_rate=video.frame_rate,
    )

    for scene, generated_path in zip(scenes, generated_paths):
        resolved_path = Path(generated_path).resolve()

        if not resolved_path.is_relative_to(expected_directory):
            raise ValueError(
                f"Generated thumbnail is outside video {video.id} storage: "
                f"{resolved_path}"
            )

        if not resolved_path.is_file():
            raise FileNotFoundError(
                f"Generated thumbnail is missing: {resolved_path}"
            )

        scene.thumbnail_path = to_stored_path(resolved_path)

    db.commit()

    return {
        "status": "completed",
        "total_scenes": len(scenes),
        "thumbnails_regenerated": len(generated_paths),
        "scenes_that_needed_thumbnails": len(missing),
    }


def _match_scene_transcripts(db, video_id: int) -> dict:
    """
    Match existing transcript segments to existing scenes.

    Only replaces matching records belonging to this video.
    Does not run transcription or scene detection.
    """
    scenes = db.scalars(
        select(Scene)
        .where(Scene.video_id == video_id)
        .order_by(Scene.start_time)
    ).all()

    transcript_segments = db.scalars(
        select(TranscriptSegment)
        .where(TranscriptSegment.video_id == video_id)
        .order_by(TranscriptSegment.start_time)
    ).all()

    if not scenes or not transcript_segments:
        return {
            "status": "skipped",
            "total_scenes": len(scenes),
            "total_transcript_segments": len(transcript_segments),
            "total_matches": 0,
            "scenes_with_dialogue": 0,
            "scenes_without_dialogue": len(scenes),
            "reason": (
                "No scenes found."
                if not scenes
                else "No transcript segments found."
            ),
        }

    matches = match_scenes_with_transcripts(
        scenes,
        transcript_segments,
    )

    # Replace matches for this video only.
    db.query(SceneTranscriptMatch).filter(
        SceneTranscriptMatch.video_id == video_id
    ).delete(synchronize_session=False)

    db.add_all([
        SceneTranscriptMatch(**match)
        for match in matches
    ])

    db.commit()

    matched_scene_ids = {
        match["scene_id"] for match in matches
    }

    return {
        "status": "completed",
        "total_scenes": len(scenes),
        "total_transcript_segments": len(transcript_segments),
        "total_matches": len(matches),
        "scenes_with_dialogue": len(matched_scene_ids),
        "scenes_without_dialogue": (
            len(scenes) - len(matched_scene_ids)
        ),
    }


def transcribe(run: PipelineRun):
    run.start("transcription", 2)
    result = _run_transcription(run.db, run.video, run.video_path)
    status = result.pop("status")
    run.finish(
        "skipped" if status == "skipped" else "completed",
        10,
        {"result": result, "reuse_status": status},
    )


def find_scenes(run: PipelineRun):
    run.start("scene_detection", 12)
    run.finish("completed", 20, _ensure_scenes(run.db, run.video, run.video_path))


def create_thumbnails(run: PipelineRun):
    run.start("thumbnail_generation", 22)
    run.finish("completed", 30, _ensure_thumbnails(run.db, run.video, run.video_path))


def match_transcript(run: PipelineRun):
    run.start("scene_transcript_matching", 31)
    result = _match_scene_transcripts(run.db, run.video.id)
    run.finish(result["status"], 32, result)
