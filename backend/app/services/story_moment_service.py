"""Finds moments by letting the language model read the whole transcript.

The model reads a few minutes at a time and points at the lines where a
funny, tense, surprising, emotional or satisfying moment starts, peaks and
ends. Clip lengths are then fixed in code, because a small model is good at
spotting moments but bad at timing them.
"""

import json
from collections.abc import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.integrations.ollama import chat_json
from backend.app.models.moment_candidate import MomentCandidate
from backend.app.models.scene import Scene
from backend.app.models.transcription import TranscriptSegment
from backend.app.prompts import load_prompt

DISCOVERY_VERSION = "story_v1"
FEELINGS = {"funny", "tense", "surprising", "emotional", "satisfying"}

PART_SECONDS = 180.0
PART_OVERLAP_SECONDS = 30.0
ATTEMPTS_PER_PART = 2

MIN_SECONDS = 20.0
MAX_SECONDS = 50.0
REACTION_SECONDS = 8.0
MAX_OVERLAP = 0.5


def split_transcript(lines: list[TranscriptSegment]) -> list[range]:
    """Index ranges of overlapping parts, so no moment is cut at a border."""
    if not lines:
        return []

    parts = []
    part_start = lines[0].start_time
    while True:
        indexes = [
            index
            for index, line in enumerate(lines)
            if part_start <= line.start_time < part_start + PART_SECONDS
        ]
        if indexes:
            parts.append(range(indexes[0], indexes[-1] + 1))
        if part_start + PART_SECONDS > lines[-1].start_time:
            return parts
        part_start += PART_SECONDS - PART_OVERLAP_SECONDS


def fit_clip(
    lines: list[TranscriptSegment], first: int, peak: int, last: int
) -> tuple[float, float]:
    """Start and end time for a moment, on line borders where possible.

    Long moments keep the payoff and lose the beginning. Short ones get a
    little more reaction, then more build-up.
    """
    payoff_end = lines[peak].end_time

    if lines[last].end_time - lines[first].start_time > MAX_SECONDS:
        while last > peak and lines[last].end_time > payoff_end + REACTION_SECONDS:
            last -= 1
        while first < peak and lines[last].end_time - lines[first].start_time > MAX_SECONDS:
            first += 1

    def length() -> float:
        return lines[last].end_time - lines[first].start_time

    def can_grow_to(new_first: int, new_last: int) -> bool:
        return lines[new_last].end_time - lines[new_first].start_time <= MAX_SECONDS

    while (
        length() < MIN_SECONDS
        and last + 1 < len(lines)
        and lines[last + 1].end_time <= payoff_end + REACTION_SECONDS
        and can_grow_to(first, last + 1)
    ):
        last += 1
    while length() < MIN_SECONDS and first > 0 and can_grow_to(first - 1, last):
        first -= 1
    while length() < MIN_SECONDS and last + 1 < len(lines) and can_grow_to(first, last + 1):
        last += 1

    start = lines[first].start_time
    # A single line can be longer than a Short when Whisper misjudges silence.
    return start, min(lines[last].end_time, start + MAX_SECONDS)


def _read_moment(item: object, lines: list[TranscriptSegment], part: range) -> dict | None:
    """Check one moment from the model. None if it can't be used."""
    if not isinstance(item, dict):
        return None
    try:
        first, peak, last = (
            int(item[key]) for key in ("start_line", "peak_line", "end_line")
        )
        score = float(item["score"])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None

    feeling = str(item.get("feeling", "")).strip().lower()
    if (
        not (first in part and last in part and first <= peak <= last)
        or not 0 <= score <= 100
        or feeling not in FEELINGS
    ):
        return None

    start_time, end_time = fit_clip(lines, first, peak, last)
    return {
        "start_time": start_time,
        "end_time": end_time,
        "feeling": feeling,
        "key_line": lines[peak].text.strip(),
        "reason": str(item.get("reason") or "").strip(" :"),
        "score": score,
    }


def _ask_model(lines: list[TranscriptSegment], part: range) -> list[dict]:
    transcript = "\n".join(
        f"{index} | {int(lines[index].start_time) // 60}:"
        f"{int(lines[index].start_time) % 60:02d} | {lines[index].text.strip()}"
        for index in part
    )
    reply = chat_json(load_prompt("find_moments") + transcript, temperature=0.1)
    items = reply.get("moments")
    if not isinstance(items, list):
        raise ValueError("The model did not return a list of moments.")
    moments = (_read_moment(item, lines, part) for item in items)
    return [moment for moment in moments if moment]


def drop_overlapping(moments: list[dict]) -> list[dict]:
    """Best first, keeping one version of moments that cover the same time."""
    kept: list[dict] = []
    for moment in sorted(moments, key=lambda item: -item["score"]):
        length = moment["end_time"] - moment["start_time"]
        if length <= 0:
            continue
        if all(
            min(moment["end_time"], other["end_time"])
            - max(moment["start_time"], other["start_time"])
            < MAX_OVERLAP * min(length, other["end_time"] - other["start_time"])
            for other in kept
        ):
            kept.append(moment)
    return kept


def _save_moments(
    db: Session, video_id: int, moments: list[dict], lines: list[TranscriptSegment]
) -> None:
    scenes = db.scalars(
        select(Scene).where(Scene.video_id == video_id).order_by(Scene.start_time)
    ).all()

    for moment in moments:
        start, end = moment["start_time"], moment["end_time"]
        spoken = [line for line in lines if start <= line.start_time < end]
        scene_ids = [
            scene.id for scene in scenes if scene.start_time < end and scene.end_time > start
        ]
        db.add(MomentCandidate(
            video_id=video_id,
            title=moment["key_line"][:100] or "Untitled moment",
            summary=moment["reason"],
            start_time=start,
            end_time=end,
            duration=end - start,
            scene_ids=json.dumps(scene_ids),
            transcript_excerpt="\n".join(line.text.strip() for line in spoken),
            evidence=json.dumps({
                "scene_count": len(scene_ids),
                "visual_evidence": [],
                "story": {
                    key: moment[key] for key in ("feeling", "key_line", "reason", "score")
                },
            }, ensure_ascii=False),
            status="pending",
            discovery_version=DISCOVERY_VERSION,
        ))
    db.commit()


def find_story_moments(
    db: Session,
    video_id: int,
    on_progress: Callable[[int, int], None] = lambda done, total: None,
) -> dict:
    """Read the transcript and save the moments found.

    Moments from an earlier run are reused. A part the model can't read is
    counted as failed and the rest of the video is still searched.
    """
    existing = db.query(MomentCandidate).filter(
        MomentCandidate.video_id == video_id,
        MomentCandidate.discovery_version == DISCOVERY_VERSION,
    ).count()
    if existing:
        return {"found": existing, "reused": True, "parts": 0, "failed_parts": 0}

    lines = list(db.scalars(
        select(TranscriptSegment)
        .where(TranscriptSegment.video_id == video_id)
        .order_by(TranscriptSegment.start_time)
    ).all())
    parts = split_transcript(lines)

    moments: list[dict] = []
    failed_parts = 0
    for number, part in enumerate(parts, start=1):
        for attempt in range(ATTEMPTS_PER_PART):
            try:
                moments.extend(_ask_model(lines, part))
                break
            except (RuntimeError, ValueError, OSError):
                if attempt == ATTEMPTS_PER_PART - 1:
                    failed_parts += 1
        on_progress(number, len(parts))

    kept = drop_overlapping(moments)
    _save_moments(db, video_id, kept, lines)
    return {
        "found": len(kept),
        "reused": False,
        "parts": len(parts),
        "failed_parts": failed_parts,
    }
