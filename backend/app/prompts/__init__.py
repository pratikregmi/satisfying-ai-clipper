"""Prompts for the local model, kept as text files so they are easy to edit."""

from pathlib import Path


def load_prompt(name: str) -> str:
    """Read prompts/<name>.txt. Read each time, so edits apply without a restart."""
    return (Path(__file__).parent / f"{name}.txt").read_text(encoding="utf-8")
