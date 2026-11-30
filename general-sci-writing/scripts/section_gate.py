#!/usr/bin/env python3
"""section_gate.py — Deterministic single-section gate for general-sci-writing.

Issues or revokes `<root>/.review_pass/<section>.json` for non-key sections so
Stage 5 respects the subagent blind-review quota without deadlocking
`prewrite_gate.py` or `academic_gate_hook.py` (F10).

CLI:
  python3 scripts/section_gate.py --root <dir> --section <sid> --file <md>
      [--min-words 80] [--json]

Exit codes:
  0: All deterministic checks passed; atomically writes
     `<root>/.review_pass/<section>.json` with `passed: true`,
     `mode: "deterministic_section_gate"`, `file_sha256`, `timestamp`, `checks`.
  1: Deterministic check failed (empty / below min words / unresolved
     placeholders / forbidden AI punctuation); atomically removes any existing
     `<root>/.review_pass/<section>.json` to prevent stale pass bypass.
  2: Invalid CLI arguments or environment error (invalid `--root`, unsafe or
     Windows-reserved `--section`, non-`.md` or missing `--file`,
     `--min-words <= 0`, unreadable UTF-8); NEVER touches `<root>/.review_pass/`.
"""

from __future__ import annotations

import sys as _sys

try:
    _sys.stdout.reconfigure(encoding="utf-8")
    _sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

try:
    import style_checker as _style_checker
except Exception:  # pragma: no cover - standalone fallback
    _style_checker = None

SECTION_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

SUBSTRING_PLACEHOLDERS = (
    "DATA_PENDING",
    "CITE_PENDING",
    "REF_DROPPED",
)
WORD_BOUNDARY_PLACEHOLDERS = (
    ("TODO", re.compile(r"\bTODO\b")),
    ("TBD", re.compile(r"\bTBD\b")),
)

CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
CJK_TEXT_RE = re.compile(r"[\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]")

# Fallback regexes mirroring sibling style_checker.py
_FALLBACK_EM_DASH_RE = re.compile(
    r"(?<!\d)—+(?!\d)"
    r"|(?<!\d\s)(?<=\s)–+(?=\s)"
    r"|(?<=\s)–+(?=\s(?!\d))"
)
_FALLBACK_SCARE_QUOTE_RE = re.compile(r'(?<!\[)(?<!\d)"([A-Za-z][^"]{1,40})"(?!\s*:)')
_FALLBACK_EXPLANATORY_COLON_RE = re.compile(
    r"(?<!\d)([A-Z][a-z]{2,}(?:\s[A-Za-z][a-z]{1,}){0,3})\s*:\s+[A-Za-z][a-z]"
)
_FALLBACK_CODE_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
_FALLBACK_HEADING_RE = re.compile(r"^#+\s+", re.MULTILINE)


class GateEnvError(Exception):
    """Invalid arguments or environment failure (exit 2; never mutates .review_pass)."""


def validate_section_id(section: str) -> str:
    """Validate section ID against whitelist regex and Windows reserved names."""
    if not isinstance(section, str) or not section:
        raise GateEnvError("Invalid --section: must be a non-empty string.")
    if ".." in section or "/" in section or "\\" in section or ":" in section:
        raise GateEnvError(
            f"Invalid --section {section!r}: path separators, '..', and ':' are forbidden."
        )
    if section.endswith("."):
        raise GateEnvError(
            f"Invalid --section {section!r}: trailing '.' is forbidden."
        )
    if not SECTION_ID_RE.fullmatch(section):
        raise GateEnvError(
            f"Invalid --section {section!r}: must match ^[A-Za-z0-9][A-Za-z0-9._-]{{0,63}}$."
        )
    upper_full = section.upper()
    first_stem = section.split(".", 1)[0].upper()
    if upper_full in WINDOWS_RESERVED_NAMES or first_stem in WINDOWS_RESERVED_NAMES:
        raise GateEnvError(
            f"Invalid --section {section!r}: Windows reserved device name is forbidden."
        )
    return section


def extract_prose(text: str) -> str:
    """Extract prose body using sibling style_checker._extract_prose (or fallback)."""
    if _style_checker is not None and hasattr(_style_checker, "_extract_prose"):
        return _style_checker._extract_prose(text)
    cleaned = _FALLBACK_CODE_BLOCK_RE.sub("", text)
    lines = [
        ln for ln in cleaned.splitlines()
        if ln.strip() and not _FALLBACK_HEADING_RE.match(ln.strip())
    ]
    return "\n".join(lines)


def count_words(prose: str) -> int:
    """Count words in prose (whitespace tokens for EN; +1 per CJK character for ZH/mixed)."""
    cjk_count = len(CJK_CHAR_RE.findall(prose))
    if not cjk_count:
        return len(prose.split())
    non_cjk_words = len(CJK_TEXT_RE.sub(" ", prose).split())
    return non_cjk_words + cjk_count


def find_placeholders(raw_text: str) -> List[str]:
    """Scan raw markdown for unresolved placeholder markers."""
    hits: List[str] = []
    for token in SUBSTRING_PLACEHOLDERS:
        if token in raw_text:
            hits.append(token)
    for label, pattern in WORD_BOUNDARY_PLACEHOLDERS:
        if pattern.search(raw_text):
            hits.append(label)
    if "【待AI" in raw_text:
        hits.append("【待AI")
    elif "【待" in raw_text:
        hits.append("【待")
    return hits


def check_ai_forbidden_punctuation(prose: str) -> Dict[str, List[str]]:
    """Detect the 3 hard-banned AI punctuation patterns using style_checker rules."""
    em_dash_re = (
        _style_checker.EM_DASH_RE
        if _style_checker is not None and hasattr(_style_checker, "EM_DASH_RE")
        else _FALLBACK_EM_DASH_RE
    )
    scare_quote_re = (
        _style_checker.SCARE_QUOTE_RE
        if _style_checker is not None and hasattr(_style_checker, "SCARE_QUOTE_RE")
        else _FALLBACK_SCARE_QUOTE_RE
    )
    expl_colon_re = (
        _style_checker.EXPLANATORY_COLON_RE
        if _style_checker is not None and hasattr(_style_checker, "EXPLANATORY_COLON_RE")
        else _FALLBACK_EXPLANATORY_COLON_RE
    )

    hits: Dict[str, List[str]] = {}
    em_hits = em_dash_re.findall(prose)
    if em_hits:
        hits["decorative_em_dash"] = [str(m) for m in em_hits[:5]]

    scare_raw = scare_quote_re.findall(prose)
    scare_hits = [h for h in scare_raw if len(h.split()) <= 4 and not h.isupper()]
    if scare_hits:
        hits["scare_quotes"] = [str(m) for m in scare_hits[:5]]

    colon_hits = expl_colon_re.findall(prose)
    if colon_hits:
        hits["explanatory_colon_in_prose"] = [str(m) for m in colon_hits[:5]]

    return hits


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    """Atomically write UTF-8 JSON file via sibling tempfile + fsync + os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    tmp_name: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_name = tf.name
            tf.write(text)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_name, str(path))
        tmp_name = None
    finally:
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _remove_marker_if_exists(marker_path: Path) -> bool:
    """Atomically remove an existing marker file; return True if a file was removed."""
    if os.path.lexists(str(marker_path)):
        try:
            os.unlink(str(marker_path))
            return True
        except FileNotFoundError:
            return False
    return False


def run_gate(
    *,
    root_arg: str,
    section_arg: str,
    file_arg: str,
    min_words: int = 80,
) -> Tuple[int, Dict[str, Any]]:
    """Execute validation and deterministic checks.

    Raises GateEnvError for exit-2 input/environment errors before touching
    `<root>/.review_pass/`.
    """
    # Phase 1: Strict argument & environment validation (exit 2, read-only)
    section = validate_section_id(section_arg)

    if not isinstance(min_words, int) or min_words <= 0:
        raise GateEnvError(f"Invalid --min-words {min_words}: must be > 0.")

    root = Path(root_arg).resolve()
    if not root.exists() or not root.is_dir():
        raise GateEnvError(f"Invalid --root {root_arg!r}: directory does not exist.")

    draft = Path(file_arg)
    if not draft.exists() or not draft.is_file():
        raise GateEnvError(f"Invalid --file {file_arg!r}: file does not exist.")
    if draft.suffix.lower() != ".md":
        raise GateEnvError(
            f"Invalid --file {file_arg!r}: must have .md extension (got {draft.suffix!r})."
        )
    draft_abs = draft.resolve()

    marker_dir = (root / ".review_pass").resolve()
    marker_path = (marker_dir / f"{section}.json").resolve()
    try:
        marker_path.relative_to(root)
    except ValueError as exc:
        raise GateEnvError(
            f"Resolved marker path escapes project root: {marker_path}"
        ) from exc

    try:
        draft_bytes = draft_abs.read_bytes()
        draft_text = draft_bytes.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise GateEnvError(f"Cannot read draft file {draft_abs}: {exc}") from exc

    # Phase 2: Deterministic single-section checks (exit 1 on failure)
    file_sha256 = "sha256:" + hashlib.sha256(draft_bytes).hexdigest()
    prose = extract_prose(draft_text)
    word_count = count_words(prose)

    checks: List[Dict[str, Any]] = []
    failures: List[Dict[str, str]] = []

    # Check 1: Non-empty & minimum word count
    wc_ok = True
    if not draft_text.strip() or word_count == 0:
        wc_ok = False
        failures.append(
            {
                "check": "non_empty_and_word_count",
                "code": "empty_content",
                "message": "Draft file is empty or contains 0 countable prose words.",
            }
        )
    elif word_count < min_words:
        wc_ok = False
        failures.append(
            {
                "check": "non_empty_and_word_count",
                "code": "below_min_words",
                "message": (
                    f"Section word count {word_count} is below minimum {min_words}."
                ),
            }
        )
    checks.append(
        {
            "name": "non_empty_and_word_count",
            "ok": wc_ok,
            "word_count": word_count,
            "min_words": min_words,
        }
    )

    # Check 2: Unresolved placeholders
    placeholder_hits = find_placeholders(draft_text)
    ph_ok = len(placeholder_hits) == 0
    if not ph_ok:
        failures.append(
            {
                "check": "placeholders",
                "code": "placeholder_detected",
                "message": (
                    "Unresolved placeholder token(s) detected: "
                    + ", ".join(placeholder_hits)
                ),
            }
        )
    checks.append(
        {
            "name": "placeholders",
            "ok": ph_ok,
            "hits": placeholder_hits,
        }
    )

    # Check 3: AI forbidden 3 punctuation marks
    punct_hits = check_ai_forbidden_punctuation(prose)
    punct_ok = len(punct_hits) == 0
    if not punct_ok:
        for code, samples in punct_hits.items():
            failures.append(
                {
                    "check": "ai_forbidden_punctuation",
                    "code": code,
                    "message": (
                        f"Forbidden AI punctuation ({code}) detected: "
                        + ", ".join(repr(s) for s in samples)
                    ),
                }
            )
    checks.append(
        {
            "name": "ai_forbidden_punctuation",
            "ok": punct_ok,
            "hits": punct_hits,
        }
    )

    try:
        file_rel = draft_abs.relative_to(root).as_posix()
    except ValueError:
        file_rel = str(draft_abs)

    # Phase 3: Atomic marker write on pass OR atomic stale-marker removal on fail
    if not failures:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        marker_payload = {
            "passed": True,
            "mode": "deterministic_section_gate",
            "section": section,
            "file": file_rel,
            "file_sha256": file_sha256,
            "word_count": word_count,
            "min_words": min_words,
            "checks": checks,
            "timestamp": ts,
        }
        _atomic_write_json(marker_path, marker_payload)
        return 0, {
            "ok": True,
            "passed": True,
            "mode": "deterministic_section_gate",
            "section": section,
            "file": file_rel,
            "file_sha256": file_sha256,
            "word_count": word_count,
            "min_words": min_words,
            "marker_path": str(marker_path),
            "stale_marker_removed": False,
            "checks": checks,
            "failures": [],
            "timestamp": ts,
        }

    stale_removed = _remove_marker_if_exists(marker_path)
    return 1, {
        "ok": False,
        "passed": False,
        "mode": "deterministic_section_gate",
        "section": section,
        "file": file_rel,
        "file_sha256": file_sha256,
        "word_count": word_count,
        "min_words": min_words,
        "marker_path": str(marker_path),
        "stale_marker_removed": stale_removed,
        "checks": checks,
        "failures": failures,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Deterministic single-section gate for general-sci-writing "
            "(issues or revokes .review_pass/<section>.json)."
        )
    )
    parser.add_argument("--root", required=True, help="Project root directory")
    parser.add_argument(
        "--section", required=True, help="Storyline section ID (e.g. methods_2.1)"
    )
    parser.add_argument(
        "--file", required=True, help="Path to target section markdown file (.md)"
    )
    parser.add_argument(
        "--min-words",
        type=int,
        default=80,
        help="Minimum required prose word count (default: 80, must be > 0)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit structured JSON report on stdout (always enabled for machine consumption)",
    )
    args = parser.parse_args(argv)

    try:
        rc, payload = run_gate(
            root_arg=args.root,
            section_arg=args.section,
            file_arg=args.file,
            min_words=args.min_words,
        )
    except GateEnvError as exc:
        print(f"SECTION_GATE_ERROR: {exc}", file=sys.stderr)
        if args.as_json:
            print(
                json.dumps(
                    {"ok": False, "passed": False, "error": str(exc)},
                    ensure_ascii=False,
                )
            )
        return 2

    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
