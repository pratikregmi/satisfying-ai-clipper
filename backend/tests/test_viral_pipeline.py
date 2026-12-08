"""Viral-only selection and the end-to-end pipeline, with all external
tools (Whisper, PySceneDetect, Ollama, FFmpeg) faked. Uses a temporary DB
and media folder; never touches backend/data, media/ or logs.txt."""

import json

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from backend.app.core.database import Base, configure_sqlite_connection
from backend.app.models.clip_metadata import ClipMetadata
from backend.app.models.moment_candidate import MomentCandidate
from backend.app.models.pipeline_job import PipelineJob
from backend.app.models.scene_analysis import SceneAnalysis
from backend.app.models.video import Video
from backend.app.integrations import ollama
from backend.app.prompts import load_prompt
from backend.app.services import (
    scene_batch_service,
    video_storage_service,
)
from backend.app.services.clip_metadata_service import ensure_clip_metadata, youtube_fields
from backend.app.services.moment_scoring import calculate_pace_score
from backend.app.services.pipeline import output, preparation, progress, runner
from backend.app.services.viral_selection_service import (
    mix_feelings,
    pick_evenly_spaced,
    select_viral_moments,
)


# ---------- unit tests ----------

def test_pick_evenly_spaced():
    items = list(range(10))
    assert pick_evenly_spaced(items, 4) == [0, 3, 6, 9]
    assert pick_evenly_spaced(items, 1) == [5]
    assert pick_evenly_spaced([1, 2], 4) == [1, 2]
    assert pick_evenly_spaced(items, 0) == []


def test_shortlist_mixes_feelings_before_rule_based_moments():
    ranked = [{"id": i, "feeling": f} for i, f in enumerate(
        ["tense", "tense", None, "tense", "funny", "emotional", "funny"])]
    assert [c["id"] for c in mix_feelings(ranked, 10)] == [0, 4, 5, 1, 6, 3, 2]
    assert [c["id"] for c in mix_feelings(ranked, 2)] == [0, 4]


def test_pace_score_rewards_fast_cutting():
    slow = MomentCandidate(scene_ids=json.dumps([1, 2]), duration=40)
    fast = MomentCandidate(scene_ids=json.dumps(list(range(20))), duration=40)
    assert calculate_pace_score(slow) == 10.0
    assert calculate_pace_score(fast) == 100.0


@pytest.fixture
def db(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 't.db'}")
    event.listen(engine, "connect", configure_sqlite_connection)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False)
    session = factory()
    session.factory = factory
    yield session
    session.close()
    engine.dispose()


def _candidate(db, video_id, start, overall, confidence=100.0):
    candidate = MomentCandidate(
        video_id=video_id, title=f"m{start}", summary="", start_time=start,
        end_time=start + 30, duration=30, scene_ids="[]", transcript_excerpt="",
        overall_score=overall, confidence=confidence, evidence="{}",
        status="pending", discovery_version="v1",
    )
    db.add(candidate)
    db.flush()
    return candidate


def test_select_viral_moments_keeps_best_few_above_bar(db):
    video = Video(original_filename="a", stored_filename="a", file_path="x", duration=600)
    db.add(video)
    db.flush()
    # Strong moments clustered at the start must all win; timeline
    # spreading must not force weak late moments in.
    ids = [_candidate(db, video.id, s, o).id for s, o in
           [(0, 95), (40, 90), (80, 85), (120, 80), (500, 20), (540, 10)]]
    db.commit()

    result = select_viral_moments(db, video.id, ids, 600, max_shorts=3, min_score=60)

    picked = [c["start_time"] for c in result["selected_candidates"]]
    assert picked == [0, 40, 80]
    assert result["below_threshold_fallback"] is False


def test_select_viral_moments_falls_back_to_single_best(db):
    video = Video(original_filename="a", stored_filename="a", file_path="x", duration=600)
    db.add(video)
    db.flush()
    ids = [_candidate(db, video.id, s, o).id for s, o in [(0, 30), (100, 40)]]
    db.commit()

    result = select_viral_moments(db, video.id, ids, 600, max_shorts=3, min_score=90)

    assert result["selected_count"] == 1
    assert result["selected_candidates"][0]["start_time"] == 100
    assert result["below_threshold_fallback"] is True


# ---------- end-to-end pipeline with fakes ----------

class FakeOllamaResponse:
    def __init__(self, content):
        self._body = json.dumps({"message": {"content": json.dumps(content)}}).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._body


def test_pipeline_makes_few_shorts_and_limited_vision_calls(db, tmp_path, monkeypatch):
    storage_root = tmp_path / "media" / "videos"
    monkeypatch.setattr(video_storage_service, "VIDEO_STORAGE_ROOT", storage_root)

    video = Video(original_filename="long.mp4", stored_filename="long.mp4",
                  file_path="pending", duration=1800.0, has_audio=True,
                  frame_rate="30/1", commercial_rights_confirmed=True)
    db.add(video)
    db.flush()
    paths = video_storage_service.ensure_video_storage(video.id)
    source = paths["original"] / "long.mp4"
    source.write_bytes(b"fake video")
    video.file_path = str(source)
    job = PipelineJob(video_id=video.id, status="pending", stage_details="{}")
    db.add(job)
    db.commit()
    job_id = job.id

    # 30-minute video, a scene cut every 4 seconds -> 450 scenes.
    scenes = [{"scene_number": i + 1, "start_time": i * 4.0,
               "end_time": i * 4.0 + 4.0, "duration": 4.0} for i in range(450)]
    monkeypatch.setattr(preparation, "detect_scenes", lambda *a, **k: scenes)

    def fake_thumbnails(video_path, scenes, output_dir, frame_rate):
        out = []
        for scene in scenes:
            path = output_dir / f"scene_{scene.scene_number:04d}.jpg"
            path.write_bytes(b"jpg")
            out.append(path)
        return out

    monkeypatch.setattr(preparation, "generate_scene_thumbnails", fake_thumbnails)

    transcript = [{"start_time": t, "end_time": t + 3, "text": line}
                  for t, line in [(100, "Oh no, why did you do that? That's crazy!"),
                                  (900, "Wait, what happened? I'm so surprised!"),
                                  (1500, "Finally! We did it together, thank you!")]]
    monkeypatch.setattr(preparation, "transcribe_video", lambda **k: {
        "language": "en", "model_name": "base", "segments": transcript,
        "total_segments": len(transcript)})

    vision_calls = []

    def fake_vision(image_path):
        vision_calls.append(image_path)
        return {"description": "Characters jumping and laughing", "characters": ["a"],
                "actions": ["jumping", "laughing"], "objects": [], "setting": "park",
                "mood": "playful", "raw_response": "{}", "model_name": "fake"}

    monkeypatch.setattr(scene_batch_service, "analyze_scene_image", fake_vision)

    evaluations = iter(range(100))

    def fake_urlopen(request, timeout):
        prompt = json.loads(request.data)["messages"][0]["content"]
        if "YouTube title and description" in prompt:
            return FakeOllamaResponse({
                "title": "She said <what>? " + "very long " * 12,
                "description": "A short story.",
                "hashtags": ["#ChaosReel", "Shorts", "Story"]})
        if prompt.startswith(load_prompt("find_moments")):
            return FakeOllamaResponse({"moments": []})
        n = next(evaluations)
        score = 92 - n * 3  # descending quality
        return FakeOllamaResponse({
            "hook_score": score, "humor_score": score, "storytelling_score": score,
            "visual_interest_score": score, "completeness_score": score,
            "dialogue_quality_score": score, "overall_score": score, "confidence": 90,
            "explanation": "x", "strengths": [], "weaknesses": []})

    monkeypatch.setattr(ollama, "urlopen", fake_urlopen)

    rendered = []

    def fake_render(video_id, video_path, selected_candidates):
        rendered.extend(selected_candidates)
        return {"video_id": video_id, "output_format": "youtube_shorts",
                "generated_count": len(selected_candidates), "skipped_count": 0,
                "failed_count": 0, "generated": [], "skipped": [], "failed": []}

    monkeypatch.setattr(output, "generate_output_clips", fake_render)
    review_calls = []
    monkeypatch.setattr(output, "generate_review_clips",
                        lambda **k: review_calls.append(k))
    for module in (output, runner):
        monkeypatch.setattr(module, "refresh_video_results",
                            lambda db, vid: {"exported_count": 0})
    for module in (progress, runner):
        monkeypatch.setattr(module, "log_workflow", lambda **k: None)
        monkeypatch.setattr(module, "log_workflow_error", lambda **k: None)
    monkeypatch.setattr(runner, "SessionLocal", db.factory)

    runner.run_pipeline_job(job_id)

    check = db.factory()
    finished = check.get(PipelineJob, job_id)
    details = json.loads(finished.stage_details)
    assert finished.status in {"completed", "completed_with_warnings"}, finished.error_message
    assert finished.progress_percent == 100

    # Only a handful of Shorts, and no review clips by default.
    assert 1 <= len(rendered) <= 5
    assert review_calls == []
    assert details["clip_generation"]["status"] == "skipped"

    # Vision ran only on shortlisted frames: <= 10 candidates x 4 frames,
    # far below the 450 scenes in the video.
    assert len(vision_calls) <= 40
    assert check.query(SceneAnalysis).count() == len(vision_calls)
    assert details["visual_analysis"]["mode"] == "shortlist_only"

    # Every Short has upload details that YouTube accepts.
    assert details["metadata_generation"]["written_count"] == len(rendered)
    for row in check.query(ClipMetadata).all():
        fields = youtube_fields(row)
        assert fields["title"].startswith("She said what?")
        assert len(fields["title"]) <= 100
        assert fields["description"] == "A short story.\n\n#ChaosReel #Shorts #Story"

    # The pipeline keeps details that were already written or edited.
    edited = check.query(ClipMetadata).first()
    edited.title = "My own title"
    check.commit()
    kept = ensure_clip_metadata(check, video.id, edited.candidate_id)
    assert kept["title"] == "My own title"

    # Best-scored moments were chosen, in score order.
    scores = [c["final_score"] for c in rendered]
    assert scores == sorted(scores, reverse=True)
    check.close()
