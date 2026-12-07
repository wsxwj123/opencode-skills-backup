#!/usr/bin/env python3
"""section_gate.py — Per-section gate for review-writing: deterministic checks, then blind-review sign-off.

Check mode (default) runs 4 deterministic O(1) single-file checks in an isolated temporary workspace:
  1. validate_citations.py --drafts-dir <tmp_ws>/drafts --index-path <root>/data/literature_index.json --fail-on-orphan
  2. style_checker.py --file <draft_abs> --report <tmp_ws>/style_check_report.json
     Fails on a non-zero exit code, or on a report issue of type forbidden_ai_phrases or
     bullet_points_in_prose. Other issue types only lower the score.
  3. proofread.py --manuscript-dir <tmp_ws>/drafts --report <tmp_ws>/proofread_report.json --fail-on misspelling,chinese_punct,subsup_bare
  4. word_counter.py --file <tmp_ws>/drafts/<file.name> --language <en|cn> (cwd=<tmp_ws>) + placeholder scan

Finalize mode (--finalize --checklist <dod_checklist.json>) verifies this section's blind-review
return file through delegate_review.py verify and signs the marker off.

Manual release mode (--manual-release "<reason>") is for a section, the last one included, that
the user ruled may skip the blind review. It needs a gate_passed or reviewed marker whose
file_sha256 equals the current draft, so the script checks are never waived. It cannot be combined
with --finalize.

--file must sit inside <root>/drafts/ and be named section_<n>(_<n>)*.md with the same numbers as
--section. --section is dotted numbers without leading zeros (1.1 for section_01_01.md).

Marker contract (<root>/.review_pass/<section>.json, consumed by prewrite_gate.py):
  - No file: the check mode has not passed.
  - passed=false, stage="gate_passed", file, file_sha256, checks, word_count, timestamp:
    checks passed, blind review pending. Written by check mode.
  - passed=true, stage="reviewed", mode="section_gate_reviewed", file, file_sha256, review:
    the blind review passed for the draft with this fingerprint. Written by finalize mode only.
  - passed=true, manual=true, reason, file, file_sha256: manual release written by
    --manual-release here or by prewrite_gate.py. Check mode neither changes nor deletes it
    while its file_sha256 equals the current draft fingerprint.
  - Check failure (exit 1) deletes the marker (reported as stale_marker_removed=true|false).
  - Check mode with an unchanged draft and an existing gate_passed or reviewed marker writes nothing.
  - Exit 2 (bad arguments, environment, unreadable files) never creates, changes or deletes a
    marker and prints one stderr line: SECTION_GATE_ERROR: <code>: <message>.

The return file is <root>/.review_return/<section>/.review_return_section-dod.json. Check mode
deletes it whenever it writes a new gate_passed marker, so a verdict cannot outlive the draft it
judged. Every finalize verification appends one line to <root>/.review_pass/SECTION_REVIEW_AUDIT.log.
Every manual release appends one line to <root>/.review_pass/MANUAL_REVIEW_AUDIT.log, the file and
line format prewrite_gate.py uses.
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

SECTION_ID_RE = re.compile(r"[0-9]+(?:\.[0-9]+)*")
MAX_SECTION_ID_LENGTH = 64
DRAFT_NAME_RE = re.compile(r"section_([0-9]+(?:_[0-9]+)*)\.md", re.IGNORECASE)
BLOCKING_STYLE_ISSUE_TYPES = ("forbidden_ai_phrases", "bullet_points_in_prose")
REVIEW_GATE_ID = "section-dod"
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

    def __init__(self, message: str, code: str = "invalid_input") -> None:
        super().__init__(message)
        self.code = code


def _report_gate_error(exc: GateEnvError) -> int:
    """Print the single stderr line for an exit-2 outcome and return 2."""
    print(f"SECTION_GATE_ERROR: {exc.code}: {' '.join(str(exc).split())}", file=sys.stderr)
    return 2


def validate_section_id(section: str) -> str:
    """Accept dotted numeric ids such as 1.1 or 2.10.3 and refuse parts with a leading zero.

    The id names the marker file and the return directory, and prewrite_gate.py looks the marker
    up by the id written in outline.md. One section must therefore have exactly one spelling.
    Digits and dots only also rule out path traversal and Windows reserved device names.
    """
    if (
        not isinstance(section, str)
        or len(section) > MAX_SECTION_ID_LENGTH
        or not SECTION_ID_RE.fullmatch(section)
    ):
        raise GateEnvError(
            f"Invalid --section {section!r}: use dotted numbers such as 1.1 or 2.10.", "bad_section"
        )
    if any(len(part) > 1 and part.startswith("0") for part in section.split(".")):
        raise GateEnvError(
            f"Invalid --section {section!r}: drop leading zeros, write 1.1 for section_01_01.md.",
            "bad_section",
        )
    return section


def validate_draft_location(root: Path, draft_abs: Path, section: str) -> str:
    """Check that the draft sits in <root>/drafts/ and its file name carries the section numbers.

    Returns the draft path relative to the project root with forward slashes.
    """
    drafts_root = (root / "drafts").resolve()
    try:
        inside = draft_abs.relative_to(drafts_root)
    except ValueError:
        raise GateEnvError(
            f"Invalid --file {str(draft_abs)!r}: the draft must be inside {drafts_root}.",
            "file_outside_drafts",
        ) from None
    name_match = DRAFT_NAME_RE.fullmatch(draft_abs.name)
    section_numbers = [int(part) for part in section.split(".")]
    if name_match is None or [int(part) for part in name_match.group(1).split("_")] != section_numbers:
        raise GateEnvError(
            f"Invalid --file {draft_abs.name!r} for --section {section!r}: the file name must be "
            "section_<n>(_<n>)*.md with the same numbers as the section id.",
            "file_section_mismatch",
        )
    return "drafts/" + inside.as_posix()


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


def style_blocking_issues(report_path: Path) -> List[str]:
    """Return the blocking issue types found in a style_checker.py report, in a fixed order.

    The report holds a top-level `files` list, each file object has an `issues` list, and each
    issue carries its `type`.
    """
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
        found = {
            issue.get("type")
            for file_report in report["files"]
            for issue in file_report.get("issues", [])
            if isinstance(issue, dict)
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise GateEnvError(
            f"Cannot read style report {report_path}: {exc}", "style_report_unreadable"
        ) from exc
    return [issue_type for issue_type in BLOCKING_STYLE_ISSUE_TYPES if issue_type in found]


def _read_marker(marker_path: Path) -> Optional[Dict[str, Any]]:
    """Return the marker object, or None when the file is missing, unreadable or not a JSON object."""
    try:
        data = json.loads(marker_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _return_path(root: Path, section: str) -> Path:
    """Where the blind reviewer of this section writes its verdicts (delegate_review.py pack --workdir)."""
    return root / ".review_return" / section / f".review_return_{REVIEW_GATE_ID}.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _append_review_audit(
    root: Path, section: str, file_sha256: str, result: str, return_sha256: str, timestamp: str
) -> None:
    """Append one line per finalize verification. The log is a trace only, no script reads it back."""
    log_path = root / ".review_pass" / "SECTION_REVIEW_AUDIT.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(
            f"{timestamp}\tsection={section}\tfile_sha256={file_sha256}"
            f"\tresult={result}\treturn_sha256={return_sha256}\n"
        )


def _locate_verifier(root: Path) -> Path:
    """Locate delegate_review.py: prefer the sibling script, fall back to <root>/scripts/."""
    for candidate in (
        Path(__file__).resolve().parent / "delegate_review.py",
        root / "scripts" / "delegate_review.py",
    ):
        if candidate.is_file():
            return candidate
    raise GateEnvError("delegate_review.py not found next to section_gate.py.", "verifier_missing")


def cmd_finalize(
    checklist_arg: Optional[str],
    root: Path,
    section: str,
    file_rel: str,
    file_sha256: str,
    marker_path: Path,
) -> int:
    """Finalize mode: sign the marker off once this section's blind review passed.

    Judged in this order, first match wins: unusable checklist or verifier (exit 2), manual
    marker with matching fingerprint (exit 0), reviewed marker with matching fingerprint
    (exit 0), fingerprint mismatch (exit 1 draft_changed), no gate_passed marker (exit 1
    gate_not_passed), missing return file (exit 2), unusable verification (exit 2), audit log
    not writable (exit 2), review failed (exit 1), marker not writable (exit 2), sign-off (exit 0).
    Raises GateEnvError for every exit-2 outcome.
    """
    if not checklist_arg:
        raise GateEnvError(
            "--finalize requires --checklist <path to dod_checklist.json>.", "checklist_unreadable"
        )
    checklist = Path(checklist_arg).resolve()
    try:
        if not isinstance(json.loads(checklist.read_text(encoding="utf-8")), dict):
            raise ValueError("top level is not a JSON object")
    except (OSError, ValueError) as exc:
        raise GateEnvError(f"Cannot read checklist {checklist}: {exc}", "checklist_unreadable") from exc
    verifier = _locate_verifier(root)

    marker = _read_marker(marker_path) or {}
    stage = marker.get("stage")
    fingerprint_matches = marker.get("file_sha256") == file_sha256
    base: Dict[str, Any] = {"section": section, "marker_path": str(marker_path)}

    def refuse(code: str, message: str, **extra: Any) -> int:
        out = {"ok": False, "passed": False, **base, "code": code, "message": message, **extra}
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 1

    if marker.get("manual") is True and fingerprint_matches:
        print(json.dumps({"ok": True, "passed": True, "stage": "manual", **base}, indent=2, ensure_ascii=False))
        return 0
    if stage == "reviewed" and fingerprint_matches:
        out = {
            "ok": True,
            "passed": marker.get("passed") is True,
            "stage": "reviewed",
            **base,
            "review": marker.get("review"),
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    if stage in ("reviewed", "gate_passed") and not fingerprint_matches:
        return refuse(
            "draft_changed",
            "The draft changed after the section gate passed. Run the check mode again, then repeat the blind review.",
        )
    if stage != "gate_passed":
        return refuse(
            "gate_not_passed",
            "No gate_passed marker for this section. Run the check mode first.",
        )

    return_path = _return_path(root, section)
    try:
        return_sha256 = "sha256:" + hashlib.sha256(return_path.read_bytes()).hexdigest()
    except OSError as exc:
        raise GateEnvError(
            f"Blind review return file not readable: {return_path} ({exc.strerror or exc})",
            "return_missing",
        ) from exc

    try:
        proc = _run_subscript(
            [
                sys.executable or "python3",
                str(verifier),
                "verify",
                "--checklist",
                str(checklist),
                "--gate",
                REVIEW_GATE_ID,
                "--return",
                str(return_path),
            ],
            cwd=root,
        )
    except GateEnvError as exc:
        raise GateEnvError(str(exc), "verify_unusable") from exc
    if proc.returncode not in (0, 1):
        raise GateEnvError(
            f"delegate_review.py verify could not judge the return file: {_summarize_output(proc)}",
            "verify_unusable",
        )
    try:
        summary = json.loads(proc.stdout)
    except ValueError:
        summary = None
    if not isinstance(summary, dict):
        raise GateEnvError(
            f"delegate_review.py verify printed no JSON summary: {_summarize_output(proc)}",
            "verify_unusable",
        )

    verified_at = _utc_now()
    try:
        _append_review_audit(
            root, section, file_sha256, "pass" if proc.returncode == 0 else "fail", return_sha256, verified_at
        )
    except OSError as exc:
        raise GateEnvError(
            f"Cannot append to SECTION_REVIEW_AUDIT.log: {exc}", "audit_log_unwritable"
        ) from exc

    if proc.returncode == 1:
        return refuse(
            "review_failed",
            "The blind review did not pass. Revise the draft, run the check mode, then repeat the blind review.",
            verify=summary,
        )

    review = {
        "gate": REVIEW_GATE_ID,
        "checked": summary.get("checked"),
        "return_sha256": return_sha256,
        "verified_at": verified_at,
    }
    marker_payload = {
        "passed": True,
        "stage": "reviewed",
        "mode": "section_gate_reviewed",
        "section": section,
        "file": file_rel,
        "file_sha256": file_sha256,
        "word_count": marker.get("word_count"),
        "checks": marker.get("checks"),
        "review": review,
        "timestamp": verified_at,
    }
    try:
        _atomic_write_json(marker_path, marker_payload)
    except OSError as exc:
        raise GateEnvError(f"Cannot write marker {marker_path}: {exc}", "marker_unwritable") from exc
    out = {"ok": True, "passed": True, "stage": "reviewed", **base, "review": review}
    if summary.get("soft_flags"):
        out["soft_flags"] = summary["soft_flags"]
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


def cmd_manual_release(
    reason: str, root: Path, section: str, file_rel: str, file_sha256: str, marker_path: Path
) -> int:
    """Manual release mode: the user ruled that this section may skip the blind review.

    The script checks are not waived. The marker must be gate_passed or reviewed and carry the
    fingerprint of the current draft. Writes the same marker shape and the same audit line as
    prewrite_gate.py record_manual_review. The audit line is written before the marker.
    """
    marker = _read_marker(marker_path) or {}
    stage = marker.get("stage")
    base: Dict[str, Any] = {"section": section, "marker_path": str(marker_path)}

    def refuse(code: str, message: str) -> int:
        out = {"ok": False, "passed": False, **base, "code": code, "message": message}
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 1

    if stage not in ("gate_passed", "reviewed"):
        return refuse(
            "gate_not_passed",
            "No gate_passed or reviewed marker for this section. Run the check mode first.",
        )
    if marker.get("file_sha256") != file_sha256:
        return refuse(
            "draft_changed",
            "The draft changed after the section gate passed. Run the check mode again.",
        )

    timestamp = datetime.now(timezone.utc).isoformat()
    try:
        log_path = marker_path.parent / "MANUAL_REVIEW_AUDIT.log"
        with open(log_path, "a", encoding="utf-8", newline="\n") as handle:
            # Whitespace runs are folded so that one release is always one line.
            handle.write(
                f"{timestamp}\tsection={section}\tmanual_review_override\treason={' '.join(reason.split())}\n"
            )
    except OSError as exc:
        raise GateEnvError(
            f"Cannot append to MANUAL_REVIEW_AUDIT.log: {exc}", "audit_log_unwritable"
        ) from exc
    marker_payload = {
        "passed": True,
        "manual": True,
        "section": section,
        "reason": reason,
        "timestamp": timestamp,
        "file": file_rel,
        "file_sha256": file_sha256,
    }
    try:
        _atomic_write_json(marker_path, marker_payload)
    except OSError as exc:
        raise GateEnvError(f"Cannot write marker {marker_path}: {exc}", "marker_unwritable") from exc
    out = {"ok": True, "passed": True, "stage": "manual", **base, "reason": reason}
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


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
    parser.add_argument(
        "--finalize",
        action="store_true",
        help="Finalize mode: verify this section's blind-review return file and sign the marker off",
    )
    parser.add_argument(
        "--checklist",
        default=None,
        help="Path to dod_checklist.json (required with --finalize)",
    )
    parser.add_argument(
        "--manual-release",
        default=None,
        metavar="REASON",
        help="Manual release mode: the user ruled that this section skips the blind review. "
        "Needs a gate_passed or reviewed marker for the unchanged draft",
    )
    args = parser.parse_args()

    # Phase 1: Strict input & environment validation (exit 2, NEVER touches .review_pass/)
    try:
        section = validate_section_id(args.section)

        manual_reason: Optional[str] = None
        if args.manual_release is not None:
            if args.finalize:
                raise GateEnvError(
                    "--manual-release and --finalize cannot be used together.", "bad_arguments"
                )
            manual_reason = args.manual_release.strip()
            if not manual_reason:
                raise GateEnvError(
                    "--manual-release requires a non-empty reason.", "manual_reason_required"
                )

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
        file_rel = validate_draft_location(root, draft_abs, section)

        try:
            draft_bytes = draft_abs.read_bytes()
            draft_text = draft_bytes.decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise GateEnvError(f"Cannot read draft file {draft_abs}: {exc}") from exc

        file_sha256 = "sha256:" + hashlib.sha256(draft_bytes).hexdigest()
        marker_path = root / ".review_pass" / f"{section}.json"

        if args.finalize:
            return cmd_finalize(args.checklist, root, section, file_rel, file_sha256, marker_path)
        if manual_reason is not None:
            return cmd_manual_release(manual_reason, root, section, file_rel, file_sha256, marker_path)

        index_path = root / "data" / "literature_index.json"
        validate_literature_index(index_path)

        subscripts = locate_subscripts(root)

    except GateEnvError as exc:
        return _report_gate_error(exc)

    norm_lang = "cn" if args.language == "zh" else args.language
    py = sys.executable or "python3"

    checks: List[Dict[str, Any]] = []
    failures: List[Dict[str, Any]] = []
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
            style_failure: Optional[Dict[str, Any]] = None
            if p_style.returncode != 0:
                style_failure = {
                    "check": "style_checker",
                    "code": "style_check_failed",
                    "message": _summarize_output(p_style),
                }
            else:
                # Exit 0 only means no hard fail. Bullet lists and banned phrases must also block.
                blocking_types = style_blocking_issues(tmp_ws / "style_check_report.json")
                if blocking_types:
                    style_failure = {
                        "check": "style_checker",
                        "code": "style_blocking_issue",
                        "message": blocking_types,
                    }
            checks.append(
                {"name": "style_checker", "ok": style_failure is None, "rc": p_style.returncode}
            )
            if style_failure is not None:
                failures.append(style_failure)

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
        return _report_gate_error(exc)

    # Phase 3: decide what happens to the marker
    existing = _read_marker(marker_path) or {}
    fingerprint_matches = existing.get("file_sha256") == file_sha256
    manual_release_kept = existing.get("manual") is True and fingerprint_matches
    return_path = _return_path(root, section)

    if failures:
        # A manual release bound to this exact draft stays. Every other marker is removed.
        stale_removed = False if manual_release_kept else _remove_marker_if_exists(marker_path)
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

    if manual_release_kept:
        stage, passed = "manual", True
    elif fingerprint_matches and existing.get("stage") in ("gate_passed", "reviewed"):
        # Same draft, same marker: write nothing so that a rerun is byte-identical.
        stage, passed = existing["stage"], existing.get("passed") is True
    else:
        stage, passed = "gate_passed", False
        marker_payload = {
            "passed": False,
            "stage": "gate_passed",
            "section": section,
            "file": file_rel,
            "file_sha256": file_sha256,
            "word_count": word_count,
            "checks": checks,
            "timestamp": _utc_now(),
        }
        try:
            try:
                return_path.parent.mkdir(parents=True, exist_ok=True)
                if os.path.lexists(str(return_path)):
                    os.unlink(str(return_path))
            except OSError as exc:
                raise GateEnvError(
                    f"Cannot clear the old blind review return file {return_path}: {exc}",
                    "return_cleanup_failed",
                ) from exc
            try:
                _atomic_write_json(marker_path, marker_payload)
            except OSError as exc:
                raise GateEnvError(
                    f"Cannot write marker {marker_path}: {exc}", "marker_unwritable"
                ) from exc
        except GateEnvError as exc:
            return _report_gate_error(exc)

    out = {
        "ok": True,
        "passed": passed,
        "stage": stage,
        "review_required": stage == "gate_passed",
        "section": section,
        "word_count": word_count,
        "marker_path": str(marker_path),
        "return_path": str(return_path),
        "stale_marker_removed": False,
        "checks": checks,
        "failures": [],
    }
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
