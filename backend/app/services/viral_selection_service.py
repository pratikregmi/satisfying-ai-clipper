"""Viral-only moment selection.

Instead of running the vision model on every scene (hundreds of Ollama
calls for a 30-minute video), the pipeline:

1. shortlists the moments the AI found in the transcript, a few of each
   feeling, then rule-based ones (dialogue, emotion words, pace),
2. runs vision only on a few evenly spaced frames of each shortlisted
   candidate (`analyze_shortlist_frames`),
3. lets the AI evaluate the shortlist, then
4. keeps only the best few above a quality bar (`select_viral_moments`).
"""

import json
from itertools import zip_longest

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.models.moment_candidate import MomentCandidate
from backend.app.models.scene import Scene
from backend.app.models.scene_analysis import SceneAnalysis
from backend.app.services.moment_discovery_service import build_visual_evidence
from backend.app.services.moment_ranking_service import rank_video_moments
from backend.app.services.scene_batch_service import analyze_and_save_scene


def pick_evenly_spaced(items: list, count: int) -> list:
    """Up to `count` items spread from first to last, order preserved."""
    if count <= 0 or not items:
        return []
    if len(items) <= count:
        return list(items)
    if count == 1:
        return [items[len(items) // 2]]
    step = (len(items) - 1) / (count - 1)
    return [items[round(i * step)] for i in range(count)]


def mix_feelings(candidates: list[dict], count: int) -> list[dict]:
    """Take the best of each feeling in turn, then candidates without one.

    `candidates` must be sorted best first.
    """
    by_feeling: dict[str, list[dict]] = {}
    others = []
    for candidate in candidates:
        if candidate["feeling"]:
            by_feeling.setdefault(candidate["feeling"], []).append(candidate)
        else:
            others.append(candidate)

    mixed = [
        candidate
        for turn in zip_longest(*by_feeling.values())
        for candidate in turn
        if candidate is not None
    ]
    return (mixed + others)[:count]


def _candidate_scene_ids(candidate: MomentCandidate) -> list[int]:
    try:
        ids = json.loads(candidate.scene_ids or "[]")
    except (json.JSONDecodeError, TypeError):
        return []
    return [int(i) for i in ids if isinstance(i, int)]


def analyze_shortlist_frames(
    db: Session,
    video_id: int,
    candidate_ids: list[int],
    frames_per_candidate: int,
) -> dict:
    """Vision-analyze a few frames per shortlisted candidate.

    Scenes that already have an analysis are reused, never re-analyzed.
    Afterwards each candidate's visual evidence is rebuilt so the AI
    evaluation can see what the frames show.
    """
    candidates = db.scalars(
        select(MomentCandidate).where(
            MomentCandidate.video_id == video_id,
            MomentCandidate.id.in_(candidate_ids),
        )
    ).all()

    wanted_scene_ids: list[int] = []
    for candidate in candidates:
        for scene_id in pick_evenly_spaced(
            _candidate_scene_ids(candidate), frames_per_candidate
        ):
            if scene_id not in wanted_scene_ids:
                wanted_scene_ids.append(scene_id)

    already_analyzed = set(
        db.scalars(
            select(SceneAnalysis.scene_id).where(
                SceneAnalysis.scene_id.in_(wanted_scene_ids)
            )
        ).all()
    )

    scenes_by_id = {
        scene.id: scene
        for scene in db.scalars(
            select(Scene).where(
                Scene.video_id == video_id,
                Scene.id.in_(wanted_scene_ids),
            )
        ).all()
    }

    analyzed = 0
    failed = []

    for scene_id in wanted_scene_ids:
        if scene_id in already_analyzed:
            continue
        scene = scenes_by_id.get(scene_id)
        if scene is None:
            continue
        try:
            analyze_and_save_scene(db, video_id, scene)
            analyzed += 1
        except Exception as error:
            db.rollback()
            failed.append({
                "scene_id": scene_id,
                "scene_number": scene.scene_number,
                "error": str(error)[:500],
            })

    refresh_candidate_visual_evidence(db, list(candidates))

    return {
        "shortlist_count": len(candidates),
        "frames_requested": len(wanted_scene_ids),
        "frames_reused": len(already_analyzed),
        "frames_analyzed": analyzed,
        "failed_count": len(failed),
        "failed_scenes": failed,
    }


def refresh_candidate_visual_evidence(
    db: Session,
    candidates: list[MomentCandidate],
) -> None:
    """Rewrite each candidate's evidence["visual_evidence"] from saved analyses."""
    all_scene_ids = {
        scene_id
        for candidate in candidates
        for scene_id in _candidate_scene_ids(candidate)
    }
    if not all_scene_ids:
        return

    scenes_by_id = {
        scene.id: scene
        for scene in db.scalars(
            select(Scene).where(Scene.id.in_(all_scene_ids))
        ).all()
    }
    analysis_by_scene = {
        analysis.scene_id: analysis
        for analysis in db.scalars(
            select(SceneAnalysis).where(SceneAnalysis.scene_id.in_(all_scene_ids))
        ).all()
    }

    for candidate in candidates:
        scenes = sorted(
            (
                scenes_by_id[scene_id]
                for scene_id in _candidate_scene_ids(candidate)
                if scene_id in scenes_by_id
            ),
            key=lambda scene: scene.start_time,
        )
        try:
            evidence = json.loads(candidate.evidence or "{}")
        except (json.JSONDecodeError, TypeError):
            evidence = {}
        if not isinstance(evidence, dict):
            evidence = {}
        evidence["visual_evidence"] = build_visual_evidence(scenes, analysis_by_scene)
        candidate.evidence = json.dumps(evidence, ensure_ascii=False)

    db.commit()


def shortlist_candidates(
    db: Session,
    video_id: int,
    video_duration: float | None,
    shortlist_size: int,
) -> dict:
    """Distinct candidates worth a closer look: a mix of feelings, then the rest.

    Without the mix, tense moments score highest and crowd out funny ones.
    """
    candidate_count = db.query(MomentCandidate).filter(
        MomentCandidate.video_id == video_id
    ).count()
    result = rank_video_moments(
        db=db,
        video_id=video_id,
        max_results=max(candidate_count, 1),
        video_duration=video_duration,
        temporal_buckets=1,
        minimum_score=0.0,
    )
    result["selected_candidates"] = mix_feelings(
        result["selected_candidates"], max(shortlist_size, 1)
    )
    result["selected_count"] = len(result["selected_candidates"])
    return result


def select_viral_moments(
    db: Session,
    video_id: int,
    candidate_ids: list[int],
    video_duration: float | None,
    max_shorts: int,
    min_score: float,
) -> dict:
    """Keep only the strongest few candidates.

    Best-first (no spreading across the timeline) with overlap removal.
    If nothing clears `min_score`, the single best candidate is kept and
    flagged, so a processed video never ends with zero Shorts.
    """
    result = rank_video_moments(
        db=db,
        video_id=video_id,
        max_results=max(max_shorts, 1),
        video_duration=video_duration,
        temporal_buckets=1,
        minimum_score=min_score,
        candidate_ids=candidate_ids,
    )
    result["below_threshold_fallback"] = False

    if result["selected_count"] == 0 and candidate_ids:
        fallback = rank_video_moments(
            db=db,
            video_id=video_id,
            max_results=1,
            video_duration=video_duration,
            temporal_buckets=1,
            minimum_score=0.0,
            candidate_ids=candidate_ids,
        )
        fallback["below_threshold_fallback"] = fallback["selected_count"] > 0
        result = fallback

    result["min_viral_score"] = min_score
    result["max_shorts"] = max_shorts
    return result
