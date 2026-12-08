"""Client for the local Ollama server."""

import base64
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from backend.app.core.config import settings


def chat_json(prompt: str, temperature: float, image_path: Path | None = None) -> dict:
    """Send one prompt, optionally with an image, and return the JSON reply.

    Raises RuntimeError if Ollama can't answer and ValueError if the reply
    isn't a JSON object.
    """
    message: dict = {"role": "user", "content": prompt}
    if image_path is not None:
        message["images"] = [base64.b64encode(image_path.read_bytes()).decode("ascii")]

    request = Request(
        settings.ollama_chat_url,
        data=json.dumps({
            "model": settings.ollama_model,
            "messages": [message],
            "format": "json",
            "stream": False,
            "think": False,
            "keep_alive": settings.ollama_keep_alive,
            "options": {"temperature": temperature},
        }).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=settings.ollama_timeout_seconds) as response:
            body = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama returned HTTP {error.code}: {details}") from error
    except URLError as error:
        raise RuntimeError(
            "Could not connect to Ollama. Make sure Ollama is running."
        ) from error

    content = body.get("message", {}).get("content", "")
    try:
        reply = json.loads(content)
    except json.JSONDecodeError as error:
        raise ValueError(f"Ollama returned invalid JSON: {content}") from error
    if not isinstance(reply, dict):
        raise ValueError(f"Ollama did not return a JSON object: {content}")
    return reply
