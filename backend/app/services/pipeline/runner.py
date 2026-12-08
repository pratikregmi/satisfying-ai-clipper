"""Runs every pipeline stage in order for one job."""

from datetime import datetime

from backend.app.core.config import settings
from backend.app.core.database import SessionLocal
from backend.app.core.workflow_logger import log_workflow, log_workflow_error
from backend.app.models.pipeline_job import PipelineJob
from backend.app.models.video import Video
from backend.app.services.pipeline import output, preparation, selection
from backend.app.services.pipeline.progress import (
    PipelineRun,
    log_video_event,
    save_stage,
)
from backend.app.services.video_results_service import refresh_video_results

STAGES = (
    preparation.transcribe,
    preparation.find_scenes,
    preparation.create_thumbnails,
    preparation.match_transcript,
    selection.discover,
    selection.shortlist,
    selection.analyze_visuals,
    selection.evaluate,
    selection.select_best,
    output.write_metadata,
    output.render_review_clips,
    output.render_shorts,
    output.export_results,
)


def run_pipeline_job(
    job_id: int,
    evaluation_limit: int = settings.pipeline_evaluation_limit,
    evaluation_batch_size: int = settings.pipeline_evaluation_batch_size,
    scene_batch_size: int = settings.pipeline_scene_batch_size,
):
    """Process one video. Work finished by an earlier run is reused."""
    db = SessionLocal()
    run = None

    try:
        job = db.get(PipelineJob, job_id)
        if job is None:
            raise ValueError(f"Pipeline job {job_id} was not found.")
        if job.status in {"completed", "completed_with_warnings"}:
            return

        video = db.get(Video, job.video_id)
        if video is None:
            raise ValueError(f"Video {job.video_id} was not found.")

        job.status = "running"
        job.error_message = None
        job.started_at = job.started_at or datetime.utcnow()
        db.commit()
        _log_pipeline(job, "started", f"Filename: {video.original_filename}")

        run = PipelineRun(
            db=db,
            job=job,
            video=video,
            video_path=preparation.resolve_video_path(video),
            evaluation_limit=evaluation_limit,
            evaluation_batch_size=evaluation_batch_size,
            scene_batch_size=scene_batch_size,
        )
        for stage in STAGES:
            stage(run)

        _complete(run)
    except Exception as error:
        db.rollback()
        _fail(db, job_id, run.current_stage if run else "initialization", error)
    finally:
        db.close()


def _log_pipeline(job: PipelineJob, status: str, message: str):
    log_video_event(
        job.video_id, "info", f"Pipeline {status} | Job: {job.id} | {message}"
    )
    log_workflow(
        job_id=job.id,
        video_id=job.video_id,
        stage="pipeline",
        status=status,
        message=message,
    )


def _complete(run: PipelineRun):
    job = run.job
    job.status = "completed_with_warnings" if run.stages_with_warnings else "completed"
    job.current_stage = "completed"
    job.progress_percent = 100
    job.completed_at = job.updated_at = datetime.utcnow()
    run.db.commit()

    _log_pipeline(
        job,
        job.status,
        f"Shortlisted: {len(run.candidate_ids)} | "
        f"Selected: {len(run.selected_candidates)} | "
        f"Shorts generated: {run.shorts_generated} | "
        f"Warnings: {', '.join(run.stages_with_warnings) or 'none'}",
    )


def _fail(db, job_id: int, stage: str, error: Exception):
    job = db.get(PipelineJob, job_id)
    if job is None:
        log_workflow_error(job_id=job_id, video_id=0, stage=stage, error=error)
        return

    video_id = job.video_id
    log_video_event(
        video_id, "error", f"Pipeline failed | Job: {job_id} | Stage: {stage} | {error}"
    )
    log_workflow_error(job_id=job_id, video_id=video_id, stage=stage, error=error)

    try:
        save_stage(db, job, stage, "failed", job.progress_percent, error=str(error))
        job.status = "failed"
        job.error_message = str(error)[:4000]
        job.completed_at = job.updated_at = datetime.utcnow()
        db.commit()
    except Exception as save_error:
        db.rollback()
        log_workflow_error(
            job_id=job_id, video_id=video_id, stage="failure_handler", error=save_error
        )
        return

    try:
        refresh_video_results(db, video_id)
    except Exception as export_error:
        log_video_event(
            video_id, "error", f"Partial results export failed: {export_error}"
        )
