from datetime import datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.database import Base
from backend.app.models.pipeline_job import PipelineJob
from backend.app.models.transcription import Transcription
from backend.app.models.video import Video
from backend.app.services.job_recovery import (
    INTERRUPTED_MESSAGE,
    mark_interrupted_jobs,
)


@pytest.fixture
def db():
    # In-memory database: never touches backend/data.
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()


def _video(db, n: int) -> Video:
    video = Video(
        original_filename=f"v{n}.mp4",
        stored_filename=f"v{n}.mp4",
        file_path=f"media/videos/video_{n}/original/v{n}.mp4",
    )
    db.add(video)
    db.flush()
    return video


def test_marks_only_unfinished_jobs_as_failed(db):
    videos = [_video(db, n) for n in range(1, 5)]
    statuses = ["running", "pending", "completed", "failed"]
    for video, status in zip(videos, statuses):
        db.add(PipelineJob(video_id=video.id, status=status, error_message=None))
    db.add(Transcription(video_id=videos[0].id, status="processing"))
    db.add(Transcription(video_id=videos[1].id, status="completed",
                         completed_at=datetime.utcnow()))
    db.commit()

    result = mark_interrupted_jobs(db)

    assert result == {"pipelines": 2, "transcriptions": 1}
    jobs = {j.video_id: j for j in db.query(PipelineJob)}
    assert jobs[videos[0].id].status == "failed"
    assert jobs[videos[0].id].error_message == INTERRUPTED_MESSAGE
    assert jobs[videos[0].id].completed_at is not None
    assert jobs[videos[1].id].status == "failed"
    assert jobs[videos[2].id].status == "completed"
    assert jobs[videos[3].id].error_message is None

    transcriptions = {t.video_id: t.status for t in db.query(Transcription)}
    assert transcriptions == {videos[0].id: "failed", videos[1].id: "completed"}


def test_no_unfinished_jobs_is_a_no_op(db):
    assert mark_interrupted_jobs(db) == {"pipelines": 0, "transcriptions": 0}
