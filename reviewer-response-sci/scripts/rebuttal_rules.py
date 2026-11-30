#!/usr/bin/env python3
"""Single source of truth for pure-rebuttal / no-change rules in reviewer-response-sci."""

from __future__ import annotations

import re
import sys

_CROSS_REF_RC_RE = re.compile(
    r"r(?:eviewer)?\s*#?\s*(\d+)\D{0,12}?c(?:omment)?\s*#?\s*(\d+)",
    re.IGNORECASE,
)
_CROSS_REF_UID_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(u-[A-Za-z0-9_-]+)(?![A-Za-z0-9_-])",
    re.IGNORECASE,
)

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


def _numkey(value: object) -> str:
    if not isinstance(value, (str, int)):
        return ""
    return ".".join(re.findall(r"\d+", str(value)))


def _extract_cross_ref_text(content: dict) -> str:
    raw = content.get("cross_ref")
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, dict):
        for key in ("target_unit_id", "unit_id"):
            val = raw.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def has_valid_cross_ref(
    unit: object,
    valid_unit_ids: object,
    *,
    units: list[dict] | None = None,
    self_aliases: set[str] | frozenset[str] | None = None,
) -> bool:
    """Return True iff unit.content.cross_ref points to another existing unit in valid_unit_ids.

    Rejects empty, malformed, dangling, and self-referencing cross_ref values.
    """
    if not isinstance(unit, dict):
        return False
    if not isinstance(valid_unit_ids, (set, frozenset)):
        return False
    content = unit.get("content")
    if not isinstance(content, dict):
        return False

    ref = _extract_cross_ref_text(content)
    if not ref:
        return False

    valid_low = {
        v.strip().lower()
        for v in valid_unit_ids
        if isinstance(v, str) and v.strip()
    }
    if not valid_low:
        return False

    self_low: set[str] = set()
    raw_self_uid = unit.get("unit_id")
    if isinstance(raw_self_uid, str) and raw_self_uid.strip():
        self_low.add(raw_self_uid.strip().lower())
    if isinstance(self_aliases, (set, frozenset)):
        for alias in self_aliases:
            if isinstance(alias, str) and alias.strip():
                self_low.add(alias.strip().lower())

    ref_low = ref.lower()
    if ref_low in self_low:
        return False
    if ref_low in valid_low:
        return True

    # Support standalone canonical u-xxx tokens embedded in cross_ref text (e.g. "See u-001").
    for m in _CROSS_REF_UID_TOKEN_RE.finditer(ref):
        tok_low = m.group(1).lower()
        if tok_low in self_low:
            return False
        if tok_low in valid_low:
            return True

    # Optional descriptive resolution ("Reviewer 2, Comment 3") when unit metadata is available.
    if isinstance(units, list):
        rc_match = _CROSS_REF_RC_RE.search(ref)
        if rc_match:
            r_no, c_no = rc_match.group(1), rc_match.group(2)
            for other in units:
                if not isinstance(other, dict):
                    continue
                other_uid = other.get("unit_id")
                if not isinstance(other_uid, str) or not other_uid.strip():
                    continue
                other_low = other_uid.strip().lower()
                if other_low in self_low or other_low not in valid_low:
                    continue
                if (
                    _numkey(other.get("reviewer")) == r_no
                    and _numkey(other.get("comment_number")) == c_no
                ):
                    return True

    return False


def is_user_confirmed_deferred(unit: object) -> bool:
    """Return True iff unit.status.user_confirmed_deferred is explicitly boolean True."""
    if not isinstance(unit, dict):
        return False
    status = unit.get("status")
    return isinstance(status, dict) and status.get("user_confirmed_deferred") is True


def is_user_confirmed_manual(unit: object) -> bool:
    """Return True iff unit.status.user_confirmed_manual is explicitly boolean True."""
    if not isinstance(unit, dict):
        return False
    status = unit.get("status")
    return isinstance(status, dict) and status.get("user_confirmed_manual") is True
