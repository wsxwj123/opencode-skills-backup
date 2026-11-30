#!/usr/bin/env python3
"""section_gate.py — Deterministic single-file per-section hard gate for review-writing.

Runs 4 deterministic O(1) single-file checks in an isolated temporary workspace:
  1. validate_citations.py --drafts-dir <tmp_ws>/drafts --index-path <root>/data/literature_index.json --fail-on-orphan
  2. style_checker.py --file <draft_abs> --report <tmp_ws>/style_check_report.json
  3. proofread.py --manuscript-dir <tmp_ws>/drafts --report <tmp_ws>/proofread_report.json --fail-on misspelling,chinese_punct,subsup_bare
  4. word_counter.py --file <tmp_ws>/drafts/<file.name> --language <en|cn> (cwd=<tmp_ws>) + placeholder scan

Marker contract (byte-compatible with prewrite_gate.py):
  - All checks pass (exit 0): atomically write <root>/.review_pass/<section_id>.json
    with passed=true, mode="deterministic_section_gate", file_sha256, checks, timestamp.
  - Business check failure (exit 1): fail-closed AND atomically delete any existing
    <root>/.review_pass/<section_id>.json (reported as stale_marker_removed=true|false).
  - Invalid arguments / environment / missing or corrupt literature_index.json (exit 2):
    NEVER create, modify, or delete any file under <root>/.review_pass/.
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
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
PLACEHOLDER_TOKENS = (
    "CITE_PENDING",
    "DATA_PENDING",
    "REF_DROPPED",
    "【待",
    "AI_FILL_REQUIRED",
    "TODO:",
)
CURRENT_SECTION_RE = re.compile(r"Current Section\s*\([^)]*\)\s*:\s*(\d+)\s+\w+")
REQUIRED_SUBSCRIPTS = (
    "validate_citations.py",
    "style_checker.py",
    "proofread.py",
    "word_counter.py",
)


class GateEnvError(Exception):
    """Invalid argument, missing/corrupt environment dependency, or subprocess startup error (exit 2)."""


def validate_section_id(section: str) -> str:
    """Validate section ID against whitelist regex and Windows reserved device names."""
    if not isinstance(section, str) or not section:
        raise GateEnvError("Invalid --section: must be a non-empty string.")
    if ".." in section:
        raise GateEnvError(f"Invalid --section {section!r}: '..' is forbidden.")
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


def validate_literature_index(index_path: Path) -> None:
    """Verify <root>/data/literature_index.json exists and is valid JSON list or dict with papers."""
    if not index_path.exists() or not index_path.is_file():
        raise GateEnvError(f"Missing required literature index: {index_path}")
    try:
        raw = index_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise GateEnvError(f"Cannot read literature index {index_path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GateEnvError(f"Corrupt JSON in literature index {index_path}: {exc}") from exc
    if isinstance(data, list):
        if not all(isinstance(item, dict) for item in data):
            raise GateEnvError(f"Invalid literature index {index_path}: list elements must be JSON objects.")
        return
    if isinstance(data, dict) and isinstance(data.get("papers"), list):
        if not all(isinstance(item, dict) for item in data["papers"]):
            raise GateEnvError(f"Invalid literature index {index_path}: 'papers' elements must be JSON objects.")
        return
    raise GateEnvError(
        f"Invalid literature index {index_path}: expected JSON list or object with 'papers' list."
    )


def locate_subscripts(root: Path) -> Dict[str, Path]:
    """Locate required subscripts: prefer sibling scripts/, fall back to <root>/scripts/."""
    here = Path(__file__).resolve().parent
    resolved: Dict[str, Path] = {}
    missing: List[str] = []
    for name in REQUIRED_SUBSCRIPTS:
        cand_same = here / name
        cand_root = root / "scripts" / name
        if cand_same.is_file():
            resolved[name] = cand_same
        elif cand_root.is_file():
            resolved[name] = cand_root
        else:
            missing.append(name)
    if missing:
        raise GateEnvError(
            f"Missing required subscript(s): {', '.join(missing)} "
            f"(checked {here} and {root / 'scripts'})"
        )
    return resolved


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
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
    if os.path.lexists(str(marker_path)):
        try:
            os.unlink(str(marker_path))
            return True
        except FileNotFoundError:
            return False
    return False


def _run_subscript(cmd: List[str], cwd: Path, timeout: int = 120) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise GateEnvError(f"Failed to execute subscript {cmd[1]}: {exc}") from exc


def _summarize_output(proc: subprocess.CompletedProcess) -> str:
    combined = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if err:
        combined = f"{combined} | {err}" if combined else err
    if len(combined) > 300:
        combined = combined[:297] + "..."
    return combined or f"exit code {proc.returncode}"


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic single-file per-section hard gate for review-writing."
    )
    parser.add_argument("--section", required=True, help="Section ID (e.g. 1.1)")
    parser.add_argument("--file", required=True, help="Path to target markdown draft (.md)")
    parser.add_argument("--root", required=True, help="Project root directory")
    parser.add_argument(
        "--language",
        default="en",
        choices=["en", "cn", "zh"],
        help="Language mode (en|cn|zh; zh maps to cn for word_counter.py)",
    )
    parser.add_argument(
        "--min-words",
        type=int,
        default=100,
        help="Minimum required word/character count (default: 100, must be >= 1)",
    )
    parser.add_argument(
        "--max-words",
        type=int,
        default=None,
        help="Optional maximum word/character count (must be >= min-words)",
    )
    args = parser.parse_args()

    # Phase 1: Strict input & environment validation (exit 2, NEVER touches .review_pass/)
    try:
        section = validate_section_id(args.section)

        if args.min_words < 1:
            raise GateEnvError(f"Invalid --min-words {args.min_words}: must be >= 1.")
        if args.max_words is not None:
            if args.max_words < 1:
                raise GateEnvError(f"Invalid --max-words {args.max_words}: must be >= 1.")
            if args.max_words < args.min_words:
                raise GateEnvError(
                    f"Invalid bounds: --max-words ({args.max_words}) < --min-words ({args.min_words})."
                )

        root = Path(args.root).resolve()
        if not root.exists() or not root.is_dir():
            raise GateEnvError(f"Invalid --root {args.root!r}: directory does not exist.")

        draft = Path(args.file)
        if not draft.exists() or not draft.is_file():
            raise GateEnvError(f"Invalid --file {args.file!r}: file does not exist.")
        if draft.suffix.lower() != ".md":
            raise GateEnvError(
                f"Invalid --file {args.file!r}: must have .md extension (got {draft.suffix!r})."
            )
        draft_abs = draft.resolve()

        index_path = root / "data" / "literature_index.json"
        validate_literature_index(index_path)

        subscripts = locate_subscripts(root)

        try:
            draft_bytes = draft_abs.read_bytes()
            draft_text = draft_abs.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise GateEnvError(f"Cannot read draft file {draft_abs}: {exc}") from exc

    except GateEnvError as exc:
        print(f"SECTION_GATE_ERROR: {exc}", file=sys.stderr)
        return 2

    file_sha256 = "sha256:" + hashlib.sha256(draft_bytes).hexdigest()
    norm_lang = "cn" if args.language == "zh" else args.language
    py = sys.executable or "python3"
    marker_path = root / ".review_pass" / f"{section}.json"

    checks: List[Dict[str, Any]] = []
    failures: List[Dict[str, str]] = []
    word_count: int = 0

    # Phase 2: Execute 4 deterministic single-file checks in an isolated temp workspace
    try:
        with tempfile.TemporaryDirectory(prefix="rw_secgate_") as tmp_dir:
            tmp_ws = Path(tmp_dir)
            tmp_drafts = tmp_ws / "drafts"
            tmp_drafts.mkdir(parents=True, exist_ok=True)
            tmp_draft_file = tmp_drafts / draft_abs.name
            shutil.copy2(str(draft_abs), str(tmp_draft_file))

            # 1. validate_citations
            p_cite = _run_subscript(
                [
                    py,
                    str(subscripts["validate_citations.py"]),
                    "--drafts-dir",
                    str(tmp_drafts),
                    "--index-path",
                    str(index_path),
                    "--fail-on-orphan",
                ],
                cwd=tmp_ws,
            )
            cite_ok = p_cite.returncode == 0
            checks.append({"name": "validate_citations", "ok": cite_ok, "rc": p_cite.returncode})
            if not cite_ok:
                failures.append(
                    {
                        "check": "validate_citations",
                        "code": "citation_validation_failed",
                        "message": _summarize_output(p_cite),
                    }
                )

            # 2. style_checker
            p_style = _run_subscript(
                [
                    py,
                    str(subscripts["style_checker.py"]),
                    "--file",
                    str(draft_abs),
                    "--report",
                    str(tmp_ws / "style_check_report.json"),
                ],
                cwd=tmp_ws,
            )
            style_ok = p_style.returncode == 0
            checks.append({"name": "style_checker", "ok": style_ok, "rc": p_style.returncode})
            if not style_ok:
                failures.append(
                    {
                        "check": "style_checker",
                        "code": "style_check_failed",
                        "message": _summarize_output(p_style),
                    }
                )

            # 3. proofread
            p_proof = _run_subscript(
                [
                    py,
                    str(subscripts["proofread.py"]),
                    "--manuscript-dir",
                    str(tmp_drafts),
                    "--report",
                    str(tmp_ws / "proofread_report.json"),
                    "--fail-on",
                    "misspelling,chinese_punct,subsup_bare",
                ],
                cwd=tmp_ws,
            )
            proof_ok = p_proof.returncode == 0
            checks.append({"name": "proofread", "ok": proof_ok, "rc": p_proof.returncode})
            if not proof_ok:
                failures.append(
                    {
                        "check": "proofread",
                        "code": "proofread_failed",
                        "message": _summarize_output(p_proof),
                    }
                )

            # 4. word_counter + placeholder scan
            p_wc = _run_subscript(
                [
                    py,
                    str(subscripts["word_counter.py"]),
                    "--file",
                    str(tmp_draft_file),
                    "--language",
                    norm_lang,
                ],
                cwd=tmp_ws,
            )
            wc_failures: List[Dict[str, str]] = []
            if p_wc.returncode != 0:
                wc_failures.append(
                    {
                        "check": "word_and_placeholders",
                        "code": "word_counter_failed",
                        "message": _summarize_output(p_wc),
                    }
                )
            else:
                m_wc = CURRENT_SECTION_RE.search(p_wc.stdout or "")
                if not m_wc:
                    wc_failures.append(
                        {
                            "check": "word_and_placeholders",
                            "code": "word_count_parse_failed",
                            "message": (
                                "word_counter.py returned 0 but stdout did not match "
                                "'Current Section (<name>): <N> <unit>'."
                            ),
                        }
                    )
                else:
                    word_count = int(m_wc.group(1))
                    if not draft_text.strip() or word_count == 0:
                        wc_failures.append(
                            {
                                "check": "word_and_placeholders",
                                "code": "empty_content",
                                "message": "Draft file is empty or has 0 countable words/characters.",
                            }
                        )
                    elif word_count < args.min_words:
                        wc_failures.append(
                            {
                                "check": "word_and_placeholders",
                                "code": "below_min_words",
                                "message": (
                                    f"Section word/char count {word_count} is below "
                                    f"minimum {args.min_words}."
                                ),
                            }
                        )
                    if args.max_words is not None and word_count > args.max_words:
                        wc_failures.append(
                            {
                                "check": "word_and_placeholders",
                                "code": "above_max_words",
                                "message": (
                                    f"Section word/char count {word_count} exceeds "
                                    f"maximum {args.max_words}."
                                ),
                            }
                        )

            hit_tokens = [tok for tok in PLACEHOLDER_TOKENS if tok in draft_text]
            if hit_tokens:
                wc_failures.append(
                    {
                        "check": "word_and_placeholders",
                        "code": "placeholder_detected",
                        "message": f"Residual placeholder token(s) found: {', '.join(hit_tokens)}.",
                    }
                )

            wc_ok = len(wc_failures) == 0
            checks.append(
                {
                    "name": "word_and_placeholders",
                    "ok": wc_ok,
                    "rc": 0 if wc_ok else (p_wc.returncode if p_wc.returncode != 0 else 1),
                }
            )
            failures.extend(wc_failures)

    except GateEnvError as exc:
        print(f"SECTION_GATE_ERROR: {exc}", file=sys.stderr)
        return 2

    # Phase 3: Atomic pass marker write OR stale marker deletion
    try:
        file_rel = draft_abs.relative_to(root).as_posix()
    except ValueError:
        file_rel = str(draft_abs)

    if not failures:
        ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        marker_payload = {
            "passed": True,
            "mode": "deterministic_section_gate",
            "section": section,
            "file": file_rel,
            "file_sha256": file_sha256,
            "word_count": word_count,
            "checks": checks,
            "timestamp": ts,
        }
        _atomic_write_json(marker_path, marker_payload)
        out = {
            "ok": True,
            "passed": True,
            "section": section,
            "word_count": word_count,
            "marker_path": str(marker_path),
            "stale_marker_removed": False,
            "checks": checks,
            "failures": [],
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    stale_removed = _remove_marker_if_exists(marker_path)
    out = {
        "ok": False,
        "passed": False,
        "section": section,
        "word_count": word_count,
        "marker_path": str(marker_path),
        "stale_marker_removed": stale_removed,
        "checks": checks,
        "failures": failures,
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 1


if __name__ == "__main__":
    sys.exit(main())
