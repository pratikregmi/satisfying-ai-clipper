import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.integrations.ollama import chat_json
from backend.app.models.clip_metadata import ClipMetadata
from backend.app.models.moment_candidate import MomentCandidate
from backend.app.models.video import Video
from backend.app.prompts import load_prompt

# YouTube's limit for a title.
MAX_TITLE_LENGTH = 100
GENERATION_ATTEMPTS = 2

SWEAR_WORDS = re.compile(
    r"\b((?:the\s+)?\w*fuck\w*|\w*shit\w*|bitch\w*|ass|asshole\w*|cunt\w*|dick|dicks|dickhead\w*|"
    r"wank\w*|nigg\w*|fag\w*|whore\w*|slut\w*)\b",
    re.IGNORECASE,
)


def _parse_list(value) -> list:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            value = [value]

    if isinstance(value, list):
        return [str(item) for item in value if item]

    return []


def _without_swearing(transcript: str) -> str:
    """Drop lines with swear words, so the model can't quote them in a title."""
    return "\n".join(
        line for line in transcript.splitlines() if not SWEAR_WORDS.search(line)
    )


def _prepare_metadata_evidence(candidate: MomentCandidate) -> dict:
    try:
        evidence = json.loads(candidate.evidence or "{}")
    except (json.JSONDecodeError, TypeError):
        evidence = {}

    visual_scenes = evidence.get("visual_evidence", [])

    if not isinstance(visual_scenes, list):
        visual_scenes = []

    if len(visual_scenes) > 8:
        indexes = [
            round(i * (len(visual_scenes) - 1) / 7)
            for i in range(8)
        ]
        visual_scenes = [visual_scenes[i] for i in indexes]

    compact_scenes = []

    for scene in visual_scenes:
        if not isinstance(scene, dict):
            continue

        compact_scenes.append({
            "scene_number": scene.get("scene_number"),
            "start_time": scene.get("start_time"),
            "end_time": scene.get("end_time"),
            "description": str(scene.get("description") or "")[:500],
            "characters": _parse_list(scene.get("characters")),
            "actions": _parse_list(scene.get("actions")),
            "mood": scene.get("mood"),
        })

    return {
        "candidate_id": candidate.id,
        "start_time": candidate.start_time,
        "end_time": candidate.end_time,
        "duration": candidate.duration,
        "transcript": _without_swearing(candidate.transcript_excerpt or "")[:3500],
        "visual_scenes": compact_scenes,
    }


def metadata_to_dict(metadata: ClipMetadata) -> dict:
    try:
        hashtags = json.loads(metadata.hashtags or "[]")
    except (json.JSONDecodeError, TypeError):
        hashtags = []

    if not isinstance(hashtags, list):
        hashtags = []

    return {
        "id": metadata.id,
        "candidate_id": metadata.candidate_id,
        "title": metadata.title,
        "description": metadata.description,
        "hashtags": hashtags,
        "status": metadata.status,
        "model_name": metadata.model_name,
        "error_message": metadata.error_message,
        "created_at": (
            metadata.created_at.isoformat()
            if metadata.created_at else None
        ),
        "updated_at": (
            metadata.updated_at.isoformat()
            if metadata.updated_at else None
        ),
    }


def youtube_fields(metadata: ClipMetadata) -> dict:
    """Title and description exactly as they go into YouTube's upload form."""
    details = metadata_to_dict(metadata)
    hashtags = " ".join(f"#{tag}" for tag in details["hashtags"])
    return {
        "title": details["title"],
        "description": f"{details['description']}\n\n{hashtags}".strip(),
    }


def _clean_text(text: str, max_length: int | None = None) -> str:
    # YouTube rejects angle brackets in titles and descriptions.
    text = SWEAR_WORDS.sub("", re.sub(r"[<>]", "", text))
    text = re.sub(r"\s+", " ", text).strip()
    if max_length and len(text) > max_length:
        text = text[:max_length].rsplit(" ", 1)[0]
    return text


def _validate_metadata(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("AI metadata response must be a JSON object.")

    title = data.get("title")
    description = data.get("description")
    hashtags = data.get("hashtags")

    if not isinstance(title, str) or not title.strip():
        raise ValueError("AI response must contain a non-empty title.")

    if not isinstance(description, str) or not description.strip():
        raise ValueError("AI response must contain a non-empty description.")

    if not isinstance(hashtags, list):
        raise ValueError("AI response hashtags must be a list.")

    cleaned_hashtags = []

    for item in hashtags:
        if not isinstance(item, str):
            continue

        tag = re.sub(r"[^\w]", "", item.strip().lstrip("#"))

        if tag and tag.lower() not in {
            existing.lower() for existing in cleaned_hashtags
        }:
            cleaned_hashtags.append(tag)

    if not 3 <= len(cleaned_hashtags) <= 8:
        raise ValueError("AI must generate between 3 and 8 valid hashtags.")

    return {
        "title": _clean_text(title, MAX_TITLE_LENGTH),
        "description": _clean_text(description),
        "hashtags": cleaned_hashtags,
    }


def _write_metadata(prompt: str) -> dict:
    """Ask the model, and ask again if the reply breaks a rule."""
    for attempt in range(1, GENERATION_ATTEMPTS + 1):
        try:
            return _validate_metadata(chat_json(prompt, temperature=0.4))
        except ValueError:
            if attempt == GENERATION_ATTEMPTS:
                raise


def generate_clip_metadata(
    db: Session,
    video_id: int,
    candidate_id: int,
) -> dict:
    candidate = db.scalar(
        select(MomentCandidate).where(
            MomentCandidate.id == candidate_id,
            MomentCandidate.video_id == video_id,
        )
    )

    if candidate is None:
        raise ValueError(
            f"Candidate {candidate_id} was not found for video {video_id}."
        )

    metadata = db.scalar(
        select(ClipMetadata).where(
            ClipMetadata.candidate_id == candidate_id
        )
    )

    if metadata is None:
        metadata = ClipMetadata(candidate_id=candidate_id)
        db.add(metadata)

    metadata.status = "generating"
    metadata.model_name = settings.ollama_model
    metadata.error_message = None
    db.commit()
    db.refresh(metadata)

    evidence = _prepare_metadata_evidence(candidate)
    evidence["source_video_name"] = db.get(Video, video_id).source_name

    prompt = load_prompt("shorts_metadata") + json.dumps(evidence, ensure_ascii=False)

    try:
        generated = _write_metadata(prompt)

        metadata.title = generated["title"]
        metadata.description = generated["description"]
        metadata.hashtags = json.dumps(
            generated["hashtags"],
            ensure_ascii=False,
        )
        metadata.status = "completed"
        metadata.model_name = settings.ollama_model
        metadata.error_message = None

        db.commit()
        db.refresh(metadata)

        return metadata_to_dict(metadata)

    except RuntimeError as error:
        failure_message = str(error)

    except (ValueError, TypeError, KeyError) as error:
        failure_message = f"Metadata validation failed: {error}"

    except Exception as error:
        failure_message = f"Metadata generation failed: {error}"

    db.rollback()

    metadata = db.scalar(
        select(ClipMetadata).where(
            ClipMetadata.candidate_id == candidate_id
        )
    )

    if metadata is None:
        raise RuntimeError(failure_message)

    metadata.status = "failed"
    metadata.error_message = failure_message[:2000]
    metadata.model_name = settings.ollama_model
    db.commit()
    db.refresh(metadata)

    return metadata_to_dict(metadata)


def ensure_clip_metadata(db: Session, video_id: int, candidate_id: int) -> dict:
    """Like generate_clip_metadata, but keeps details that already exist."""
    existing = db.scalar(
        select(ClipMetadata).where(
            ClipMetadata.candidate_id == candidate_id,
            ClipMetadata.status == "completed",
        )
    )
    if existing is not None:
        return metadata_to_dict(existing)
    return generate_clip_metadata(db, video_id, candidate_id)
