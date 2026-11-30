#!/usr/bin/env python3
"""Single source of truth for pure-rebuttal / no-change rules in reviewer-response-sci."""

from __future__ import annotations

import sys

REBUTTAL_STRATEGIES: frozenset[str] = frozenset(
    {
        "push back",
        "acknowledge",
        "respectfully disagree with evidence",
        "respectfully disagree",
        "rebuttal",
        "no change",
    }
)

NO_CHANGE_WORDS: frozenset[str] = frozenset(
    {
        "无",
        "none",
        "n/a",
        "no change",
        "not applicable",
        "无需修改",
        "无修改",
    }
)


def configure_utf8_stdio() -> None:
    """Reconfigure stdout/stderr to UTF-8 when supported (Windows cp936/GBK guard)."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def normalize_text(v: object) -> str:
    """Normalize a string by stripping, lowercasing, and collapsing whitespace.

    Non-string values always return "" so they never implicitly stringify into a match.
    """
    if not isinstance(v, str):
        return ""
    return " ".join(v.strip().lower().split())


def is_rebuttal_strategy(strategy: object) -> bool:
    """Return True iff strategy is a string exactly matching REBUTTAL_STRATEGIES."""
    if not isinstance(strategy, str):
        return False
    return normalize_text(strategy) in REBUTTAL_STRATEGIES


def is_no_change_text(v: object) -> bool:
    """Return True iff v is a string exactly matching NO_CHANGE_WORDS."""
    if not isinstance(v, str):
        return False
    return normalize_text(v) in NO_CHANGE_WORDS


def has_asymmetric_no_change(content: object) -> bool:
    """Return True iff exactly one of revised_excerpt_en / revised_excerpt_zh is no-change."""
    if not isinstance(content, dict):
        return False
    return is_no_change_text(content.get("revised_excerpt_en")) != is_no_change_text(
        content.get("revised_excerpt_zh")
    )


def is_pure_rebuttal_no_change(content: object) -> bool:
    """Return True iff strategy is an exact rebuttal strategy and both excerpts are no-change."""
    if not isinstance(content, dict):
        return False
    return (
        is_rebuttal_strategy(content.get("strategy"))
        and is_no_change_text(content.get("revised_excerpt_en"))
        and is_no_change_text(content.get("revised_excerpt_zh"))
    )
