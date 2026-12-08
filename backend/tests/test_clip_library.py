from backend.app.services.clip_library_service import pick_top_shorts


def _clip(candidate_id, start, score, playable=True):
    file = {"filename": "f", "url": "u", "size_bytes": 1} if playable else None
    return {
        "candidate_id": candidate_id,
        "review": None,
        "shorts": file,
        "full": None,
        "metadata": None,
        "moment": {"start_time": start, "end_time": start + 30, "viral_score": score},
    }


def test_keeps_top_n_best_first():
    clips = [_clip(i, i * 100, score) for i, score in enumerate([50, 90, 70, 80, 60, 40, 95])]

    top = pick_top_shorts(clips, 5)

    assert [c["moment"]["viral_score"] for c in top] == [95, 90, 80, 70, 60]


def test_skips_near_duplicate_moments_and_unplayable_clips():
    clips = [
        _clip(1, 0, 90),
        _clip(2, 5, 85),  # same moment rendered again by a later run
        _clip(3, 200, 70),
        _clip(4, 400, 99, playable=False),  # review-only clip
    ]

    top = pick_top_shorts(clips, 5)

    assert [c["candidate_id"] for c in top] == [1, 3]


def test_clips_without_scores_go_last():
    clips = [{**_clip(1, 0, None), "moment": None}, _clip(2, 100, 10)]

    assert [c["candidate_id"] for c in pick_top_shorts(clips, 5)] == [2, 1]
