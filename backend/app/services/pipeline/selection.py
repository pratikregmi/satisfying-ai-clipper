"""Stages 5-9: find candidate moments and keep only the strongest few."""

from sqlalchemy import select

from backend.app.core.config import settings
from backend.app.models.moment_candidate import MomentCandidate
from backend.app.models.scene import Scene
from backend.app.models.scene_analysis import SceneAnalysis
from backend.app.services.moment_discovery_service import discover_video_moments
from backend.app.services.moment_evaluation_service import evaluate_moment_candidates_batch
from backend.app.services.pipeline.progress import PipelineRun
from backend.app.services.scene_batch_service import process_scene_batch
from backend.app.services.story_moment_service import find_story_moments
from backend.app.services.viral_selection_service import (
    analyze_shortlist_frames,
    refresh_candidate_visual_evidence,
    select_viral_moments,
    shortlist_candidates,
)


def _analyze_remaining_scenes(
    db,
    video_id: int,
    batch_size: int = 5,
) -> dict:
    total = db.query(Scene).filter(
        Scene.video_id == video_id
    ).count()

    analyzed = db.query(SceneAnalysis).join(
        Scene,
        Scene.id == SceneAnalysis.scene_id,
    ).filter(
        Scene.video_id == video_id
    ).count()

    excluded_scene_ids = set()
    failed_scenes = []
    batches = 0

    while analyzed < total:
        result = process_scene_batch(
            db=db,
            video_id=video_id,
            batch_size=batch_size,
            exclude_scene_ids=excluded_scene_ids,
        )

        batches += 1
        failed_scenes.extend(result["failed_scenes"])

        excluded_scene_ids.update(
            item["scene_id"]
            for item in result["failed_scenes"]
        )

        analyzed = result["total_analyzed"]

        if result["processed_this_batch"] == 0:
            break

    return {
        "total_scenes": total,
        "total_analyzed": analyzed,
        "remaining_unanalyzed": total - analyzed,
        "failed_count": len(failed_scenes),
        "failed_scenes": failed_scenes,
        "batches_processed": batches,
    }


def discover(run: PipelineRun):
    run.start("moment_discovery", 34)
    result = discover_video_moments(run.db, run.video.id)
    story = find_story_moments(
        run.db,
        run.video.id,
        on_progress=lambda done, total: run.update(
            34 + int(4 * done / total),
            {"transcript_parts_read": done, "transcript_parts": total},
        ),
    )
    failed = story["failed_parts"]
    run.finish("completed_with_warnings" if failed else "completed", 38, {
        **{
            key: result[key]
            for key in (
                "candidates_created",
                "candidates_skipped_as_duplicates",
                "total_windows_generated",
            )
        },
        "story_moments": story,
    })
    if failed:
        run.warn(f"The AI could not read {failed} of {story['parts']} transcript parts.")
    if result["candidates_created"] == 0 and story["found"] == 0:
        run.warn("No new moment candidates were created.")


def shortlist(run: PipelineRun):
    """Pick the strongest distinct candidates before the slower AI checks."""
    run.start("preliminary_ranking", 40)
    result = shortlist_candidates(
        db=run.db,
        video_id=run.video.id,
        video_duration=run.video.duration,
        shortlist_size=run.evaluation_limit,
    )
    run.candidate_ids = [item["id"] for item in result["selected_candidates"]]
    run.finish(
        "completed" if run.candidate_ids else "completed_with_warnings",
        42,
        {
            "total_candidates": result["total_candidates"],
            "shortlist_count": len(run.candidate_ids),
            "candidate_ids": run.candidate_ids,
        },
    )
    if not run.candidate_ids:
        run.warn(f"None of {result['total_candidates']} candidates were shortlisted.")


def analyze_visuals(run: PipelineRun):
    """Describe a few frames per shortlisted moment, or every scene if configured."""
    run.start("visual_analysis", 44)

    if settings.pipeline_full_visual_analysis:
        result = _analyze_remaining_scenes(
            run.db, run.video.id, batch_size=run.scene_batch_size
        )
        candidates = run.db.scalars(
            select(MomentCandidate).where(MomentCandidate.id.in_(run.candidate_ids))
        ).all()
        refresh_candidate_visual_evidence(run.db, list(candidates))
        result["mode"] = "all_scenes"
    else:
        result = analyze_shortlist_frames(
            db=run.db,
            video_id=run.video.id,
            candidate_ids=run.candidate_ids,
            frames_per_candidate=settings.pipeline_vision_frames_per_candidate,
        )
        result["mode"] = "shortlist_only"

    incomplete = result["failed_count"] > 0 or result.get("remaining_unanalyzed", 0) > 0
    run.finish("completed_with_warnings" if incomplete else "completed", 60, result)


def evaluate(run: PipelineRun):
    run.start("ai_evaluation", 62)
    shortlist_count = len(run.candidate_ids)
    totals = {
        "evaluated_count": 0,
        "skipped_count": 0,
        "failed_count": 0,
        "failed": [],
        "shortlist_count": shortlist_count,
    }

    for start in range(0, shortlist_count, run.evaluation_batch_size):
        batch = run.candidate_ids[start:start + run.evaluation_batch_size]
        result = evaluate_moment_candidates_batch(
            db=run.db, candidate_ids=batch, batch_size=run.evaluation_batch_size
        )
        for key in ("evaluated_count", "skipped_count", "failed_count", "failed"):
            totals[key] += result[key]

        processed = start + len(batch)
        run.update(
            62 + int(25 * processed / shortlist_count),
            {**totals, "processed_count": processed},
        )

    failed = totals["failed_count"]
    run.finish("completed_with_warnings" if failed else "completed", 88, totals)
    if failed:
        run.warn(f"{failed} of {shortlist_count} candidates could not be evaluated.")


def select_best(run: PipelineRun):
    run.start("final_ranking", 90)
    result = select_viral_moments(
        db=run.db,
        video_id=run.video.id,
        candidate_ids=run.candidate_ids,
        video_duration=run.video.duration,
        max_shorts=settings.pipeline_max_shorts,
        min_score=settings.pipeline_min_viral_score,
    )
    run.selected_candidates = result["selected_candidates"]
    used_fallback = result["below_threshold_fallback"]

    run.finish(
        "completed_with_warnings"
        if used_fallback or not run.selected_candidates
        else "completed",
        93,
        {
            "selected_count": result["selected_count"],
            "max_shorts": result["max_shorts"],
            "min_viral_score": result["min_viral_score"],
            "below_threshold_fallback": used_fallback,
            "ai_evaluated_count": result.get("ai_evaluated_count", 0),
            "selected_candidates": run.selected_candidates,
        },
    )
    if used_fallback:
        run.warn(
            f"No moment reached {settings.pipeline_min_viral_score}; "
            "kept the single best one."
        )
