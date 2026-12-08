"""Generated clips and the library overview, read from disk and the DB.

Clip files live in media/videos/video_<id>/clips/ and are named
candidate_<candidate id>_<review|shorts|full>.mp4.
"""

import json
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.models.clip_metadata import ClipMetadata
from backend.app.models.moment_candidate import MomentCandidate
from backend.app.models.pipeline_job import PipelineJob
from backend.app.models.video import Video
from backend.app.schemas.video import VideoResponse
from backend.app.services.clip_metadata_service import metadata_to_dict
from backend.app.services.video_storage_service import get_video_storage_paths

CLIP_FILENAME_PATTERN = re.compile(r"candidate_(\d+)_(review|shorts|full)\.mp4")


def _moment_to_dict(candidate: MomentCandidate) -> dict:
    try:
        evidence = json.loads(candidate.evidence or "{}")
    except (json.JSONDecodeError, TypeError):
        evidence = {}
    if not isinstance(evidence, dict):
        evidence = {}
    ai = evidence.get("ai_evaluation", {})
    story = evidence.get("story") or {}

    return {
        "title": candidate.title,
        "start_time": candidate.start_time,
        "end_time": candidate.end_time,
        "duration": candidate.duration,
        "viral_score": candidate.overall_score,
        "hook_score": ai.get("hook_score") if isinstance(ai, dict) else None,
        "feeling": story.get("feeling"),
        "explanation": story.get("reason") or candidate.explanation,
    }


def collect_video_clips(db: Session, video_id: int) -> list[dict]:
    """All generated clips for one video, grouped by candidate, oldest first."""
    clips_directory = get_video_storage_paths(video_id)["clips"].resolve()

    if not clips_directory.is_dir():
        return []

    clips_by_candidate: dict[int, dict] = {}

    for clip_path in clips_directory.iterdir():
        match = CLIP_FILENAME_PATTERN.fullmatch(clip_path.name)

        if not match or not clip_path.is_file():
            continue

        try:
            resolved_path = clip_path.resolve()
            if not resolved_path.is_relative_to(clips_directory):
                continue
            size_bytes = resolved_path.stat().st_size
        except OSError:
            continue

        candidate_id = int(match.group(1))
        clip_type = match.group(2)

        item = clips_by_candidate.setdefault(
            candidate_id,
            {
                "candidate_id": candidate_id,
                "review": None,
                "shorts": None,
                "full": None,
                "metadata": None,
                "moment": None,
            },
        )

        item[clip_type] = {
            "filename": clip_path.name,
            "url": f"/api/videos/{video_id}/clips/{clip_path.name}",
            "size_bytes": size_bytes,
        }

    if not clips_by_candidate:
        return []

    candidate_ids = list(clips_by_candidate)

    for row in db.scalars(
        select(ClipMetadata).where(ClipMetadata.candidate_id.in_(candidate_ids))
    ).all():
        clips_by_candidate[row.candidate_id]["metadata"] = metadata_to_dict(row)

    for candidate in db.scalars(
        select(MomentCandidate).where(
            MomentCandidate.id.in_(candidate_ids),
            MomentCandidate.video_id == video_id,
        )
    ).all():
        clips_by_candidate[candidate.id]["moment"] = _moment_to_dict(candidate)

    return [clips_by_candidate[cid] for cid in sorted(clips_by_candidate)]


def _overlap_ratio(a: dict, b: dict) -> float:
    """Shared time of two moments as a fraction of the shorter one."""
    shared = min(a["end_time"], b["end_time"]) - max(a["start_time"], b["start_time"])
    shorter = min(a["end_time"] - a["start_time"], b["end_time"] - b["start_time"])
    if shared <= 0 or shorter <= 0:
        return 0.0
    return shared / shorter


def pick_top_shorts(clips: list[dict], limit: int, max_overlap: float = 0.5) -> list[dict]:
    """Best playable Shorts first, at most `limit`, skipping near-duplicate moments.

    Re-running a video can render the same moment twice; only the better copy
    is kept. Nothing is deleted from disk.
    """
    playable = [clip for clip in clips if clip["shorts"] or clip["full"]]
    playable.sort(
        key=lambda clip: (
            -((clip["moment"] or {}).get("viral_score") or -1),
            clip["candidate_id"],
        )
    )

    kept: list[dict] = []
    for clip in playable:
        if len(kept) >= limit:
            break
        moment = clip["moment"]
        if moment and any(
            other["moment"] and _overlap_ratio(moment, other["moment"]) > max_overlap
            for other in kept
        ):
            continue
        kept.append(clip)
    return kept


def _latest_pipeline_jobs(db: Session) -> dict[int, PipelineJob]:
    latest_ids = (
        select(func.max(PipelineJob.id)).group_by(PipelineJob.video_id).scalar_subquery()
    )
    return {
        job.video_id: job
        for job in db.scalars(select(PipelineJob).where(PipelineJob.id.in_(latest_ids))).all()
    }


def build_library(db: Session) -> list[dict]:
    """Every video, newest first, with its top Shorts and latest processing status."""
    videos = db.scalars(select(Video).order_by(Video.created_at.desc())).all()
    jobs = _latest_pipeline_jobs(db)
    limit = max(settings.pipeline_max_shorts, 1)

    library = []
    for video in videos:
        all_clips = collect_video_clips(db, video.id)
        top = pick_top_shorts(all_clips, limit)
        total_playable = sum(1 for clip in all_clips if clip["shorts"] or clip["full"])
        job = jobs.get(video.id)
        library.append({
            **VideoResponse.model_validate(video).model_dump(mode="json"),
            "shorts_count": len(top),
            "hidden_shorts_count": total_playable - len(top),
            "clips": top,
            "pipeline": (
                {
                    "job_id": job.id,
                    "status": job.status,
                    "current_stage": job.current_stage,
                    "progress_percent": job.progress_percent,
                    "error_message": job.error_message,
                }
                if job
                else None
            ),
        })
    return library
