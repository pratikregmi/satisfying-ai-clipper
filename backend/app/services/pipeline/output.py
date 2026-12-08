"""Stages 10-13: write titles, render the selected moments and export results."""

from backend.app.core.config import settings
from backend.app.services.clip_generation_service import (
    generate_output_clips,
    generate_review_clips,
)
from backend.app.services.clip_metadata_service import ensure_clip_metadata
from backend.app.services.pipeline.progress import PipelineRun, log_video_event
from backend.app.services.video_results_service import refresh_video_results

NOTHING_SELECTED = "No final candidates were selected."


def write_metadata(run: PipelineRun):
    """Title, description and hashtags. A failure here never blocks the Shorts."""
    run.start("metadata_generation", 93)
    if not run.selected_candidates:
        run.finish("skipped", 95, {"reason": NOTHING_SELECTED})
        return

    results = [
        ensure_clip_metadata(run.db, run.video.id, candidate["id"])
        for candidate in run.selected_candidates
    ]
    failed = [item for item in results if item["status"] != "completed"]
    run.finish(
        "completed_with_warnings" if failed else "completed",
        95,
        {
            "written_count": len(results) - len(failed),
            "failed_count": len(failed),
            "titles": [item["title"] for item in results if item not in failed],
        },
        error=failed[0]["error_message"] if failed else None,
    )


def _render(run: PipelineRun, generate, progress: int, skip_reason: str | None) -> dict:
    if skip_reason:
        result = {
            "selected_count": len(run.selected_candidates),
            "generated_count": 0,
            "skipped_count": 0,
            "failed_count": 0,
            "reason": skip_reason,
        }
        run.finish("skipped", progress, result)
        return result

    result = generate(
        video_id=run.video.id,
        video_path=run.video_path,
        selected_candidates=run.selected_candidates,
    )
    failed = result["failed_count"]
    run.finish("completed_with_warnings" if failed else "completed", progress, result)
    if failed:
        run.warn(f"{failed} clips could not be rendered.")
    return result


def render_review_clips(run: PipelineRun):
    """Optional horizontal clips, off by default."""
    run.start("clip_generation", 95)
    skip_reason = None
    if not run.selected_candidates:
        skip_reason = NOTHING_SELECTED
    elif not settings.pipeline_generate_review_clips:
        skip_reason = "Review clips are turned off (PIPELINE_GENERATE_REVIEW_CLIPS)."
    _render(run, generate_review_clips, 96, skip_reason)


def render_shorts(run: PipelineRun):
    run.start("output_generation", 97)
    skip_reason = None if run.selected_candidates else NOTHING_SELECTED
    result = _render(run, generate_output_clips, 98, skip_reason)
    run.shorts_generated = result["generated_count"]


def export_results(run: PipelineRun):
    """A failed export is only a warning: the Shorts already exist."""
    run.start("results_export", 99)
    try:
        result = refresh_video_results(run.db, run.video.id)
    except Exception as error:
        run.db.rollback()
        run.finish("completed_with_warnings", 99, {}, error=str(error))
        log_video_event(run.video.id, "error", f"Results export failed: {error}")
        return
    run.finish("completed", 99, {"exported_count": result["exported_count"]})
