
import json
from pathlib import Path

from backend.app.core.config import settings
from backend.app.integrations.ollama import chat_json


def analyze_scene_image(image_path: Path) -> dict:
    """
    Analyze one scene thumbnail using the local Ollama vision model.
    """

    if not image_path.is_file():
        raise FileNotFoundError(
            f"Scene thumbnail not found: {image_path}"
        )

    prompt = """
Analyze this video scene image.

Return a JSON object with exactly these fields:

{
  "description": "A concise description of what is visibly happening.",
  "characters": ["Visible characters or people"],
  "actions": ["Visible actions"],
  "objects": ["Important visible objects"],
  "setting": "The visible location or environment",
  "mood": "The overall mood or atmosphere"
}

Rules:
- Only describe details supported by the image.
- Do not invent character names or identities.
- Use an empty array when no characters, actions, or objects can be identified.
- Keep the description concise and factual.
- Return valid JSON only.
"""

    analysis = chat_json(prompt, temperature=0.2, image_path=image_path)

    required_fields = [
        "description",
        "characters",
        "actions",
        "objects",
        "setting",
        "mood",
    ]

    for field in required_fields:
        if field not in analysis:
            raise ValueError(
                f"AI response is missing the field: {field}"
            )

    for field in ["characters", "actions", "objects"]:
        if not isinstance(analysis[field], list):
            raise ValueError(
                f"AI response field '{field}' must be a list."
            )

    return {
        "description": str(analysis["description"]),
        "characters": analysis["characters"],
        "actions": analysis["actions"],
        "objects": analysis["objects"],
        "setting": (
            str(analysis["setting"])
            if analysis["setting"] is not None else None
        ),
        "mood": (
            str(analysis["mood"])
            if analysis["mood"] is not None else None
        ),
        "raw_response": json.dumps(analysis, ensure_ascii=False),
        "model_name": settings.ollama_model,
    }
