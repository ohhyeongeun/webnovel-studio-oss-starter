"""Korean web novel manuscript analysis utilities."""

from __future__ import annotations

import re

DIALOGUE_PATTERN = re.compile(r'["“][^"”\n]+["”]')


def analyze_manuscript(text: str, target_chars: int = 5500) -> dict[str, int | float]:
    """Compute Korean web novel platform metrics for a manuscript.

    Args:
        text: Raw episode manuscript text.
        target_chars: Target character count (with spaces, excluding newlines).

    Returns:
        Dictionary with char counts, paragraph count, dialogue ratio, and progress.
    """
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    chars_with_spaces = len(normalized.replace("\n", ""))
    chars_without_spaces = len(re.sub(r"\s+", "", normalized))

    paragraphs = [line.strip() for line in normalized.split("\n") if line.strip()]
    dialogue_chars = sum(len(m.group(0)) for m in DIALOGUE_PATTERN.finditer(normalized))
    dialogue_ratio = (
        round((dialogue_chars / chars_with_spaces) * 100, 1) if chars_with_spaces > 0 else 0.0
    )

    safe_target = max(1, int(target_chars))
    target_progress = round(min(999.0, (chars_with_spaces / safe_target) * 100), 1)

    return {
        "chars_with_spaces": chars_with_spaces,
        "chars_without_spaces": chars_without_spaces,
        "paragraphs": len(paragraphs),
        "dialogue_ratio": dialogue_ratio,
        "target_chars": safe_target,
        "target_progress": target_progress,
    }
