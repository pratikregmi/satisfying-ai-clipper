"""Fast rule-based scores (0-100) used to shortlist moments without AI."""

import json
import re

from backend.app.models.moment_candidate import MomentCandidate


HUMOR_KEYWORDS = {
    "funny", "joke", "laugh", "hilarious", "silly",
    "oops", "sorry", "what", "why", "really",
    "surprise", "surprised", "no way", "oh no",
    "mistake", "wrong", "crazy", "ridiculous",
}

EMOTION_KEYWORDS = {
    "angry", "sad", "happy", "scared", "shocked",
    "surprised", "excited", "crying", "afraid",
    "worried", "confused", "disappointed",
}

STORY_KEYWORDS = {
    "because", "but", "then", "finally", "suddenly",
    "sorry", "thank", "help", "problem", "together",
    "remember", "why", "what happened",
}

LOW_VALUE_PHRASES = {
    "oh",
    "okay",
    "yeah",
    "yes",
    "no",
    "hmm",
    "ah",
}


def count_keyword_matches(text: str, keywords: set[str]) -> int:
    text = text.lower()

    return sum(
        len(re.findall(r"\b" + re.escape(keyword) + r"\b", text))
        for keyword in keywords
    )


def calculate_dialogue_score(text: str) -> float:
    if not text.strip():
        return 0.0

    words = re.findall(r"\b[\w']+\b", text.lower())

    if not words:
        return 0.0

    if len(words) <= 2 and text.strip().lower().strip(".!?") in LOW_VALUE_PHRASES:
        return 5.0

    length_score = min(len(words) / 35, 1.0) * 35

    unique_word_ratio = len(set(words)) / len(words)
    variety_score = unique_word_ratio * 20

    dialogue_score = min(
        count_keyword_matches(text, HUMOR_KEYWORDS) * 5,
        25,
    )

    story_score = min(
        count_keyword_matches(text, STORY_KEYWORDS) * 4,
        20,
    )

    return round(
        min(
            length_score + variety_score + dialogue_score + story_score,
            100,
        ),
        2,
    )


def calculate_visual_score(candidate: MomentCandidate) -> float:
    try:
        evidence = json.loads(candidate.evidence or "{}")
    except (json.JSONDecodeError, TypeError):
        return 0.0

    scenes = evidence.get("visual_evidence", [])

    if not scenes:
        return 0.0

    generic_actions = {
        "standing",
        "standing still",
        "looking forward",
        "sitting",
        "smiling",
        "mouth open",
        "mouth slightly open",
        "eyes closed",
    }

    meaningful_keywords = {
        "peeking",
        "reacting",
        "gesturing",
        "leaping",
        "running",
        "jumping",
        "chasing",
        "interacting",
        "fighting",
        "playing",
        "throwing",
        "catching",
        "pointing",
        "waving",
        "dancing",
        "falling",
        "hiding",
        "approaching",
        "escaping",
        "surprised",
        "laughing",
        "crying",
        "arguing",
    }

    interaction_keywords = {
        "each other",
        "together",
        "at each other",
        "toward each other",
        "facing",
        "handing",
        "giving",
        "chasing",
        "playing with",
    }

    def parse_list(value):
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except json.JSONDecodeError:
                value = [value]

        if isinstance(value, list):
            return [
                str(item).strip().lower()
                for item in value
                if str(item).strip()
            ]

        return []

    scene_actions = []
    scene_moods = []
    scene_character_counts = []

    descriptions_available = 0

    for scene in scenes:
        description = scene.get("description")

        if isinstance(description, str) and description.strip():
            descriptions_available += 1

        actions = parse_list(scene.get("actions"))
        characters = parse_list(scene.get("characters"))
        mood = str(scene.get("mood") or "").strip().lower()

        scene_actions.append(actions)
        scene_moods.append(mood)
        scene_character_counts.append(len(characters))

    # 1. Meaningful action evidence.
    all_actions = [
        action
        for actions in scene_actions
        for action in actions
    ]

    if all_actions:
        meaningful_count = sum(
            1
            for action in all_actions
            if action not in generic_actions
            and any(
                keyword in action
                for keyword in meaningful_keywords
            )
        )

        action_score = min(
            meaningful_count / max(len(scenes) * 0.5, 1) * 30,
            30,
        )
    else:
        action_score = 0.0

    # 2. Changes in action patterns between scenes.
    transitions = 0
    meaningful_transitions = 0

    for previous, current in zip(scene_actions, scene_actions[1:]):
        if previous and current:
            transitions += 1

            if set(previous) != set(current):
                meaningful_transitions += 1

    transition_score = (
        meaningful_transitions / transitions * 25
        if transitions
        else 0.0
    )

    # 3. Evidence of interaction between characters.
    interaction_scenes = 0

    for actions, character_count in zip(
        scene_actions,
        scene_character_counts,
    ):
        action_text = " ".join(actions)

        has_interaction = any(
            keyword in action_text
            for keyword in interaction_keywords
        )

        if character_count >= 2 and has_interaction:
            interaction_scenes += 1

    interaction_score = min(
        interaction_scenes / max(len(scenes) * 0.2, 1) * 20,
        20,
    )

    # 4. Mood changes across consecutive scenes.
    valid_moods = [
        mood for mood in scene_moods if mood
    ]

    mood_changes = sum(
        1
        for previous, current in zip(
            valid_moods,
            valid_moods[1:],
        )
        if previous != current
    )

    mood_score = min(
        mood_changes / max(len(valid_moods) * 0.4, 1) * 15,
        15,
    )

    # 5. Description coverage.
    coverage_score = (
        descriptions_available / len(scenes) * 10
    )

    total_score = (
        action_score
        + transition_score
        + interaction_score
        + mood_score
        + coverage_score
    )

    return round(min(total_score, 100.0), 2)


def calculate_pace_score(candidate: MomentCandidate) -> float:
    """Visual energy from editing pace: scene cuts per 10 seconds.

    Needs no AI, so it can rank candidates before any vision analysis.
    1 cut/10s -> 20, 3 -> 60, 5 or more -> 100.
    """
    try:
        scene_count = len(json.loads(candidate.scene_ids or "[]"))
    except (json.JSONDecodeError, TypeError):
        return 0.0

    if not candidate.duration or candidate.duration <= 0:
        return 0.0

    cuts_per_10s = scene_count / candidate.duration * 10
    return round(min(cuts_per_10s * 20, 100.0), 2)


def calculate_emotion_score(candidate: MomentCandidate) -> float:
    text = (
        (candidate.transcript_excerpt or "")
        + " "
        + (candidate.summary or "")
    )

    emotion_count = count_keyword_matches(
        text,
        EMOTION_KEYWORDS,
    )

    return round(min(emotion_count * 15, 100), 2)


def calculate_duration_score(duration: float) -> float:
    if 20 <= duration <= 40:
        return 100.0

    if 15 <= duration < 20:
        return 75.0

    if 40 < duration <= 50:
        return 80.0

    return 60.0
