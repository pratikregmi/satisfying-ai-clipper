"""Application settings, read once from environment variables.

Every value has a default that matches the original local setup, so the app
runs unchanged with no environment configured. See `.env.example` at the
repository root for the full list. Set variables in your shell (or, later,
in a container) — this module does not read `.env` files itself.
"""

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

# Repository root: backend/app/core/config.py -> parents[3]
PROJECT_ROOT = Path(__file__).resolve().parents[3]


def _env_str(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from error


def _env_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    path = Path(raw).expanduser()
    # Relative paths are relative to the repository root, not the cwd.
    return path if path.is_absolute() else PROJECT_ROOT / path


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError as error:
        raise ValueError(f"{name} must be a number, got {raw!r}") from error


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be true or false, got {raw!r}")


def _env_set(name: str, default: frozenset[str]) -> frozenset[str]:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return frozenset(item.strip().lower() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    # Storage
    data_dir: Path
    database_url: str
    media_root: Path
    workflow_log_file: Path

    # Ollama
    ollama_url: str
    ollama_model: str
    ollama_timeout_seconds: int
    ollama_keep_alive: str

    # Whisper
    whisper_model: str
    whisper_device: str
    whisper_compute_type: str
    whisper_allowed_models: frozenset[str]

    # Ingestion limits
    max_upload_bytes: int
    allowed_video_extensions: frozenset[str]

    # Pipeline defaults
    pipeline_evaluation_limit: int
    pipeline_evaluation_batch_size: int
    pipeline_scene_batch_size: int

    # Viral selection: how many Shorts, and how picky
    pipeline_max_shorts: int
    pipeline_min_viral_score: float
    pipeline_vision_frames_per_candidate: int
    pipeline_full_visual_analysis: bool
    pipeline_generate_review_clips: bool

    # Shorts rendering
    shorts_lead_in_seconds: float
    shorts_tail_seconds: float
    shorts_x264_preset: str
    shorts_crf: int

    project_root: Path = field(default=PROJECT_ROOT)

    @property
    def video_storage_root(self) -> Path:
        return self.media_root / "videos"

    @property
    def ollama_chat_url(self) -> str:
        return f"{self.ollama_url.rstrip('/')}/api/chat"


def load_settings() -> Settings:
    data_dir = _env_path("SATISFYINGAI_DATA_DIR", PROJECT_ROOT / "backend" / "data")

    return Settings(
        data_dir=data_dir,
        database_url=_env_str(
            "SATISFYINGAI_DATABASE_URL",
            f"sqlite:///{data_dir / 'satisfyingai.db'}",
        ),
        media_root=_env_path("SATISFYINGAI_MEDIA_ROOT", PROJECT_ROOT / "media"),
        workflow_log_file=_env_path(
            "SATISFYINGAI_WORKFLOW_LOG", PROJECT_ROOT / "logs.txt"
        ),
        ollama_url=_env_str("OLLAMA_URL", "http://localhost:11434"),
        ollama_model=_env_str("OLLAMA_MODEL", "qwen3.5:4b"),
        ollama_timeout_seconds=_env_int("OLLAMA_TIMEOUT_SECONDS", 300),
        # How long Ollama keeps the model in memory after the last request.
        ollama_keep_alive=_env_str("OLLAMA_KEEP_ALIVE", "1m"),
        whisper_model=_env_str("WHISPER_MODEL", "small"),
        whisper_device=_env_str("WHISPER_DEVICE", "cpu"),
        whisper_compute_type=_env_str("WHISPER_COMPUTE_TYPE", "int8"),
        whisper_allowed_models=_env_set(
            "WHISPER_ALLOWED_MODELS", frozenset({"tiny", "base", "small"})
        ),
        max_upload_bytes=_env_int("SATISFYINGAI_MAX_UPLOAD_BYTES", 1024 * 1024 * 1024),
        allowed_video_extensions=_env_set(
            "SATISFYINGAI_ALLOWED_VIDEO_EXTENSIONS",
            frozenset({".mp4", ".mov", ".m4v", ".mkv", ".webm"}),
        ),
        # Shortlist size: candidates the AI evaluates per video.
        pipeline_evaluation_limit=_env_int("PIPELINE_EVALUATION_LIMIT", 10),
        pipeline_evaluation_batch_size=_env_int("PIPELINE_EVALUATION_BATCH_SIZE", 3),
        pipeline_scene_batch_size=_env_int("PIPELINE_SCENE_BATCH_SIZE", 5),
        # At most this many Shorts per video (best first). The Library also
        # shows only each video's top N.
        pipeline_max_shorts=_env_int("PIPELINE_MAX_SHORTS", 5),
        pipeline_min_viral_score=_env_float("PIPELINE_MIN_VIRAL_SCORE", 60.0),
        pipeline_vision_frames_per_candidate=_env_int(
            "PIPELINE_VISION_FRAMES_PER_CANDIDATE", 4
        ),
        pipeline_full_visual_analysis=_env_bool("PIPELINE_FULL_VISUAL_ANALYSIS", False),
        pipeline_generate_review_clips=_env_bool("PIPELINE_GENERATE_REVIEW_CLIPS", False),
        shorts_lead_in_seconds=_env_float("SHORTS_LEAD_IN_SECONDS", 0.5),
        shorts_tail_seconds=_env_float("SHORTS_TAIL_SECONDS", 1.5),
        shorts_x264_preset=_env_str("SHORTS_X264_PRESET", "medium"),
        shorts_crf=_env_int("SHORTS_CRF", 20),
    )


@lru_cache
def get_settings() -> Settings:
    return load_settings()


settings = get_settings()


def to_stored_path(path: Path) -> str:
    """Path string to save in the database for a file under media storage.

    Existing rows store paths relative to the repository root
    (e.g. ``media/videos/video_8/original/x.mkv``); keep that format while
    media lives inside the repo, and fall back to an absolute path when
    SATISFYINGAI_MEDIA_ROOT points elsewhere.
    """
    resolved = Path(path).resolve()
    try:
        return str(resolved.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(resolved)


def resolve_stored_path(stored_path: str | Path) -> Path:
    """Inverse of to_stored_path: absolute, resolved path."""
    path = Path(stored_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()
