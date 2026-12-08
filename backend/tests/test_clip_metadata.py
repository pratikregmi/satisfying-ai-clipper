import pytest

from backend.app.services import clip_metadata_service as service

GOOD = {
    "title": "We're stuck here forever!",
    "description": "Time stops.",
    "hashtags": ["ChaosReel", "Shorts", "Cartoon"],
}


def test_lines_with_swearing_are_not_shown_to_the_model():
    transcript = "Hands up.\nNo fuck ups.."
    assert service._without_swearing(transcript).startswith("Hands up.")
    assert "fuck" not in service._without_swearing(transcript)
    assert service._without_swearing("Dickens is a classic") == "Dickens is a classic"


def test_retries_once_when_the_reply_breaks_a_rule(monkeypatch):
    replies = iter([{**GOOD, "title": ""}, GOOD])
    monkeypatch.setattr(service, "chat_json", lambda *a, **k: next(replies))
    assert service._write_metadata("prompt")["title"] == GOOD["title"]


def test_swearing_is_removed_from_the_reply():
    result = service._validate_metadata({**GOOD, "title": "It's a fucking stick up"})
    assert result["title"] == "It's a stick up"
    result = service._validate_metadata({**GOOD, "title": "Get the fuck off me!"})
    assert result["title"] == "Get off me!"


def test_gives_up_after_the_last_attempt(monkeypatch):
    monkeypatch.setattr(service, "chat_json", lambda *a, **k: {**GOOD, "hashtags": []})
    with pytest.raises(ValueError, match="hashtags"):
        service._write_metadata("prompt")
