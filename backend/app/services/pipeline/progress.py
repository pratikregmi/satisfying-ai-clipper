"""Records pipeline progress in the database and the logs."""

import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy.orm import Session

from backend.app.core.workflow_logger import log_workflow, log_workflow_error
from backend.app.models.pipeline_job import PipelineJob
from backend.app.models.video import Video
from backend.app.services.video_storage_service import get_video_logger


def log_video_event(
    video_id: int,
    level: str,
    message: str,
):
    try:
        logger = get_video_logger(video_id)
        log_method = getattr(logger, level, logger.info)
        log_method(message)
    except Exception as error:
        log_workflow_error(
            job_id=0,
            video_id=video_id,
            stage="video_logging",
            error=error,
        )


def _stage_details(job: PipelineJob) -> dict:
    try:
        value = json.loads(job.stage_details or "{}")
        return value if isinstance(value, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def save_stage(
    db,
    job: PipelineJob,
    stage: str,
    status: str,
    progress: int,
    details: dict | None = None,
    error: str | None = None,
):
    all_details = _stage_details(job)
    stage_data = all_details.get(stage, {})

    stage_data["status"] = status
    stage_data["updated_at"] = datetime.utcnow().isoformat()

    if status == "running" and "started_at" not in stage_data:
        stage_data["started_at"] = datetime.utcnow().isoformat()

    if status in {
        "completed",
        "completed_with_warnings",
        "failed",
        "skipped",
    }:
        stage_data["completed_at"] = datetime.utcnow().isoformat()

    if details is not None:
        stage_data.update(details)

    if error:
        stage_data["error"] = error[:4000]
    elif status in {"running", "completed", "skipped"}:
        stage_data.pop("error", None)

    all_details[stage] = stage_data

    job.stage_details = json.dumps(
        all_details,
        ensure_ascii=False,
    )
    job.current_stage = stage
    job.progress_percent = max(
        job.progress_percent,
        min(progress, 100),
    )
    job.updated_at = datetime.utcnow()

    db.commit()

    log_video_event(
        video_id=job.video_id,
        level=(
            "warning"
            if status in {"failed", "completed_with_warnings"}
            else "info"
        ),
        message=(
            f"Job {job.id} | Stage: {stage} | "
            f"Status: {status} | "
            f"Progress: {job.progress_percent}% | "
            f"Details: {details or {}}"
        ),
    )

    log_workflow(
        job_id=job.id,
        video_id=job.video_id,
        stage=stage,
        status=status,
        message=(
            f"Progress: {job.progress_percent}% | "
            f"Details: {details}"
            if details
            else f"Progress: {job.progress_percent}%"
        ),
    )


@dataclass
class PipelineRun:
    """State shared by the stages of one job."""

    db: Session
    job: PipelineJob
    video: Video
    video_path: Path
    evaluation_limit: int
    evaluation_batch_size: int
    scene_batch_size: int

    current_stage: str = "initialization"
    candidate_ids: list[int] = field(default_factory=list)
    selected_candidates: list[dict] = field(default_factory=list)
    shorts_generated: int = 0
    stages_with_warnings: list[str] = field(default_factory=list)

    def start(self, stage: str, progress: int):
        self.current_stage = stage
        self.update(progress)

    def update(self, progress: int, details: dict | None = None):
        save_stage(self.db, self.job, self.current_stage, "running", progress, details)

    def finish(
        self, status: str, progress: int, details: dict, error: str | None = None
    ):
        if status == "completed_with_warnings":
            self.stages_with_warnings.append(self.current_stage)
        save_stage(
            self.db, self.job, self.current_stage, status, progress, details, error
        )

    def warn(self, message: str):
        log_workflow(
            job_id=self.job.id,
            video_id=self.video.id,
            stage=self.current_stage,
            status="warning",
            message=message,
        )
