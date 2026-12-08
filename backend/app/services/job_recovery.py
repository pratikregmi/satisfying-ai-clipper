"""Reconcile jobs that a previous server process left unfinished.

Pipeline and transcription jobs run inside the server process. When the
server stops (including `--reload` restarts), those jobs stop too, but their
database rows still say "pending"/"running". Left alone they block new runs
with 409 errors and make the dashboard poll forever.

This must run once at startup, before any new job can be scheduled, and only
with a single server worker process.
"""

from datetime import datetime

from sqlalchemy import update
from sqlalchemy.orm import Session

from backend.app.models.pipeline_job import PipelineJob
from backend.app.models.transcription import Transcription

INTERRUPTED_MESSAGE = (
    "Interrupted because the server stopped. "
    "Resume processing to continue; completed work is reused."
)


def mark_interrupted_jobs(db: Session) -> dict[str, int]:
    now = datetime.utcnow()

    pipelines = db.execute(
        update(PipelineJob)
        .where(PipelineJob.status.in_(["pending", "running"]))
        .values(
            status="failed",
            error_message=INTERRUPTED_MESSAGE,
            completed_at=now,
            updated_at=now,
        )
    ).rowcount

    transcriptions = db.execute(
        update(Transcription)
        .where(Transcription.status.in_(["pending", "processing"]))
        .values(status="failed", error_message=INTERRUPTED_MESSAGE)
    ).rowcount

    db.commit()

    return {"pipelines": pipelines, "transcriptions": transcriptions}
