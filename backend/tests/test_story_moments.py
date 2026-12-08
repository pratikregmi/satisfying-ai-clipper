"""Finding moments from the transcript, with the language model faked."""

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.core.database import Base
from backend.app.models.moment_candidate import MomentCandidate
from backend.app.models.transcription import TranscriptSegment
from backend.app.models.video import Video
from backend.app.services import story_moment_service as stories
from backend.app.services.viral_selection_service import shortlist_candidates


def _lines(count, seconds=2.0):
    return [
        TranscriptSegment(
            start_time=i * seconds, end_time=(i + 1) * seconds, text=f"line {i}"
        )
        for i in range(count)
    ]


def _moment(first, peak, last, score=80, feeling="funny"):
    return {"start_line": first, "peak_line": peak, "end_line": last,
            "feeling": feeling, "reason": "Something happens.", "score": score}


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


@pytest.fixture
def video(db):
    video = Video(original_filename="a", stored_filename="a", file_path="x", duration=400)
    db.add(video)
    db.flush()
    for line in _lines(200):
        line.video_id = video.id
        db.add(line)
    db.commit()
    return video


def test_parts_overlap_and_cover_every_line():
    lines = _lines(200)
    parts = stories.split_transcript(lines)

    assert {index for part in parts for index in part} == set(range(200))
    assert all(a[-1] > b[0] for a, b in zip(parts, parts[1:]))
    assert stories.split_transcript([]) == []


@pytest.mark.parametrize("first, peak, last", [
    (50, 51, 52),  # too short
    (50, 95, 99),  # too long, payoff near the end
    (50, 52, 99),  # too long, payoff near the start
    (0, 0, 0),
    (199, 199, 199),
])
def test_clip_has_a_good_length_and_keeps_the_payoff(first, peak, last):
    lines = _lines(200)
    start, end = stories.fit_clip(lines, first, peak, last)

    assert stories.MIN_SECONDS <= end - start <= stories.MAX_SECONDS
    assert start <= lines[peak].start_time and lines[peak].end_time <= end


def test_good_length_is_left_alone():
    assert stories.fit_clip(_lines(200), 10, 20, 25) == (20.0, 52.0)


def test_unusable_replies_are_ignored():
    lines = _lines(50)
    part = range(10, 40)
    bad = [
        "text", {}, _moment(5, 12, 20), _moment(20, 15, 30), _moment(12, 15, 45),
        _moment(12, 15, 20, score=900), _moment(12, 15, 20, feeling="bored"),
        _moment(12, None, 20),
    ]
    assert [stories._read_moment(item, lines, part) for item in bad] == [None] * len(bad)
    assert stories._read_moment(_moment(12, 15, 20), lines, part)["key_line"] == "line 15"


def test_best_version_of_overlapping_moments_is_kept():
    moments = [
        {"start_time": 0, "end_time": 30, "score": 70},
        {"start_time": 5, "end_time": 35, "score": 90},
        {"start_time": 34, "end_time": 60, "score": 60},
    ]
    assert [m["score"] for m in stories.drop_overlapping(moments)] == [90, 60]


def test_moments_are_saved_once_and_lead_the_shortlist(db, video, monkeypatch):
    prompts = []

    def fake_chat(prompt, temperature):
        prompts.append(prompt)
        return {"moments": [_moment(20, 28, 32, score=88, feeling="tense")]
                if len(prompts) == 1 else []}

    monkeypatch.setattr(stories, "chat_json", fake_chat)
    db.add(MomentCandidate(
        video_id=video.id, title="rule", summary="", start_time=200, end_time=230,
        duration=30, transcript_excerpt="why but then what", evidence="{}"))
    db.commit()

    result = stories.find_story_moments(db, video.id)
    calls = len(prompts)

    assert (result["found"], result["failed_parts"]) == (1, 0)
    saved = db.query(MomentCandidate).filter_by(discovery_version="story_v1").one()
    assert (saved.start_time, saved.end_time) == (40.0, 66.0)
    assert json.loads(saved.evidence)["story"]["feeling"] == "tense"

    shortlist = shortlist_candidates(db, video.id, 400, 10)["selected_candidates"]
    assert shortlist[0]["id"] == saved.id
    assert len(shortlist) == 2  # rule-based moments still fill free places

    assert stories.find_story_moments(db, video.id)["reused"] is True
    assert len(prompts) == calls


def test_model_failure_does_not_stop_the_search(db, video, monkeypatch):
    def offline(prompt, temperature):
        raise RuntimeError("Could not connect to Ollama.")

    monkeypatch.setattr(stories, "chat_json", offline)
    result = stories.find_story_moments(db, video.id)

    assert result["found"] == 0
    assert result["failed_parts"] == result["parts"] > 0
