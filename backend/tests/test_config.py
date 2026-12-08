from pathlib import Path

import pytest

from backend.app.core import config
from backend.app.core.config import (
    PROJECT_ROOT,
    load_settings,
    resolve_stored_path,
    to_stored_path,
)

ENV_VARS = [
    "SATISFYINGAI_DATA_DIR", "SATISFYINGAI_DATABASE_URL", "SATISFYINGAI_MEDIA_ROOT",
    "SATISFYINGAI_WORKFLOW_LOG", "OLLAMA_URL", "OLLAMA_MODEL", "OLLAMA_TIMEOUT_SECONDS", "OLLAMA_KEEP_ALIVE",
    "WHISPER_MODEL", "WHISPER_DEVICE", "WHISPER_COMPUTE_TYPE", "WHISPER_ALLOWED_MODELS",
    "SATISFYINGAI_MAX_UPLOAD_BYTES", "SATISFYINGAI_ALLOWED_VIDEO_EXTENSIONS",
    "PIPELINE_EVALUATION_LIMIT", "PIPELINE_EVALUATION_BATCH_SIZE",
    "PIPELINE_SCENE_BATCH_SIZE", "PIPELINE_MAX_SHORTS", "PIPELINE_MIN_VIRAL_SCORE",
    "PIPELINE_VISION_FRAMES_PER_CANDIDATE", "PIPELINE_FULL_VISUAL_ANALYSIS",
    "PIPELINE_GENERATE_REVIEW_CLIPS", "SHORTS_LEAD_IN_SECONDS", "SHORTS_TAIL_SECONDS",
    "SHORTS_X264_PRESET", "SHORTS_CRF",
]


@pytest.fixture
def clean_env(monkeypatch):
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_defaults_match_original_hardcoded_values(clean_env):
    s = load_settings()
    assert s.data_dir == PROJECT_ROOT / "backend" / "data"
    assert s.database_url == f"sqlite:///{PROJECT_ROOT / 'backend' / 'data' / 'satisfyingai.db'}"
    assert s.video_storage_root == PROJECT_ROOT / "media" / "videos"
    assert s.workflow_log_file == PROJECT_ROOT / "logs.txt"
    assert s.ollama_chat_url == "http://localhost:11434/api/chat"
    assert s.ollama_model == "qwen3.5:4b"
    assert s.ollama_timeout_seconds == 300
    assert (s.whisper_model, s.whisper_device, s.whisper_compute_type) == ("small", "cpu", "int8")
    assert s.whisper_allowed_models == {"tiny", "base", "small"}
    assert s.max_upload_bytes == 1024 ** 3
    assert s.allowed_video_extensions == {".mp4", ".mov", ".m4v", ".mkv", ".webm"}
    assert (
        s.pipeline_evaluation_limit,
        s.pipeline_evaluation_batch_size,
        s.pipeline_scene_batch_size,
    ) == (10, 3, 5)
    assert s.pipeline_max_shorts == 5
    assert s.pipeline_min_viral_score == 60.0
    assert s.pipeline_full_visual_analysis is False
    assert s.pipeline_generate_review_clips is False


def test_environment_overrides(clean_env, tmp_path):
    clean_env.setenv("SATISFYINGAI_MEDIA_ROOT", str(tmp_path / "m"))
    clean_env.setenv("SATISFYINGAI_DATA_DIR", "custom/data")
    clean_env.setenv("OLLAMA_URL", "http://ollama:11434/")
    clean_env.setenv("OLLAMA_TIMEOUT_SECONDS", "60")
    clean_env.setenv("SATISFYINGAI_ALLOWED_VIDEO_EXTENSIONS", ".MP4, .mov")

    s = load_settings()

    assert s.video_storage_root == tmp_path / "m" / "videos"
    assert s.data_dir == PROJECT_ROOT / "custom" / "data"
    assert s.database_url.endswith("custom/data/satisfyingai.db")
    assert s.ollama_chat_url == "http://ollama:11434/api/chat"
    assert s.ollama_timeout_seconds == 60
    assert s.allowed_video_extensions == {".mp4", ".mov"}


def test_invalid_integer_is_a_clear_error(clean_env):
    clean_env.setenv("OLLAMA_TIMEOUT_SECONDS", "soon")
    with pytest.raises(ValueError, match="OLLAMA_TIMEOUT_SECONDS"):
        load_settings()


def test_stored_paths_keep_existing_repo_relative_format():
    inside = PROJECT_ROOT / "media" / "videos" / "video_8" / "original" / "a.mkv"
    assert to_stored_path(inside) == "media/videos/video_8/original/a.mkv"
    assert resolve_stored_path("media/videos/video_8/original/a.mkv") == inside.resolve()


def test_stored_paths_outside_repo_are_absolute(tmp_path):
    outside = tmp_path / "media" / "x.mp4"
    stored = to_stored_path(outside)
    assert Path(stored).is_absolute()
    assert resolve_stored_path(stored) == outside.resolve()


def test_module_settings_is_cached_singleton():
    assert config.get_settings() is config.settings


def test_boolean_settings(clean_env):
    clean_env.setenv("PIPELINE_FULL_VISUAL_ANALYSIS", "yes")
    assert load_settings().pipeline_full_visual_analysis is True
    clean_env.setenv("PIPELINE_FULL_VISUAL_ANALYSIS", "maybe")
    with pytest.raises(ValueError, match="PIPELINE_FULL_VISUAL_ANALYSIS"):
        load_settings()
