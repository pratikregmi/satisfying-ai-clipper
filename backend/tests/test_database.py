import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from backend.app.core.database import (
    SQLITE_BUSY_TIMEOUT_MS,
    Base,
    configure_sqlite_connection,
)
from backend.app.models.scene import Scene
from backend.app.models.scene_analysis import SceneAnalysis
from backend.app.models.video import Video


@pytest.fixture
def engine(tmp_path):
    # Temporary file DB (WAL needs a file); never the real backend/data DB.
    eng = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    event.listen(eng, "connect", configure_sqlite_connection)
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


def test_pragmas_applied_on_every_connection(engine):
    with engine.connect() as conn:
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA busy_timeout")).scalar() == SQLITE_BUSY_TIMEOUT_MS
        assert conn.execute(text("PRAGMA synchronous")).scalar() == 1  # NORMAL


def test_deleting_scenes_cascades_to_analyses(engine):
    db = sessionmaker(bind=engine)()
    video = Video(original_filename="a.mp4", stored_filename="a.mp4", file_path="x")
    db.add(video)
    db.flush()
    scene = Scene(video_id=video.id, scene_number=1, start_time=0, end_time=1, duration=1)
    db.add(scene)
    db.flush()
    db.add(SceneAnalysis(scene_id=scene.id, description="d"))
    db.commit()

    # Same bulk delete the re-detect-scenes endpoint performs.
    db.query(Scene).filter(Scene.video_id == video.id).delete()
    db.commit()

    assert db.query(SceneAnalysis).count() == 0
    db.close()


def test_rows_pointing_at_missing_parents_are_rejected(engine):
    db = sessionmaker(bind=engine)()
    db.add(Scene(video_id=999, scene_number=1, start_time=0, end_time=1, duration=1))
    with pytest.raises(IntegrityError):
        db.commit()
    db.close()
