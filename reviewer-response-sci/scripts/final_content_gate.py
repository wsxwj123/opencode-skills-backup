#!/usr/bin/env python3
"""Final content gate: fail delivery when AI placeholder content remains."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from rebuttal_rules import (  # noqa: E402
    configure_utf8_stdio,
    has_valid_user_confirmation,
    is_no_change_text,
    is_pure_rebuttal_no_change,
    is_rebuttal_strategy,
    load_user_confirmations,
    resolve_cross_ref_target,
)


_DEFERRED_NOTICE = (
    " (contains 'Not provided by user'; requires explicit user verification and interactive ledger record)"
)


def _norm(v: object) -> str:
    if v is None:
        return ""
    return str(v).strip().lower()


def _contains_not_provided(v: object) -> bool:
    return "not provided by user" in _norm(v)


def _deferred_notice(v: object, *, confirmed_deferred: bool) -> str:
    if not confirmed_deferred and _contains_not_provided(v):
        return _DEFERRED_NOTICE
    return ""


def _is_explicit_ai_placeholder(v: object) -> bool:
    n = _norm(v)
    return ("待ai" in n) or ("ai_fill_required" in n)


def _is_placeholder(v: object, *, allow_not_provided: bool = False) -> bool:
    n = _norm(v)
    if not n:
        return True
    markers = [
        "待ai",
        "ai_fill_required",
        "[ai_fill_required]",
    ]
    if not allow_not_provided:
        markers.append("not provided by user")
    return any(m in n for m in markers)


def _load_units_strict(units_dir: Path, failures: list[str]) -> list[tuple[Path, dict]]:
    """Load reviewer-response units, recording failures on malformed JSON.

    Valid JSON dicts lacking `unit_id` (foreign flat files from revise-sci) are
    still skipped with a stderr warning for shared-root compatibility.
    """
    loaded: list[tuple[Path, dict]] = []
    try:
        files = sorted(units_dir.glob("*.json"))
    except OSError as exc:
        failures.append(f"units/: unreadable directory ({exc})")
        return loaded
    for p in files:
        try:
            raw = p.read_text(encoding="utf-8")
            data = json.loads(raw)
        except (OSError, json.JSONDecodeError) as exc:
            failures.append(f"{p.name}: invalid JSON ({exc})")
            continue
        if not isinstance(data, dict):
            failures.append(f"{p.name}: invalid JSON (top-level must be object)")
            continue
        if "unit_id" not in data:
            sys.stderr.write(
                f"[final_content_gate] skip non-unit json {p.name} "
                f"(no 'unit_id'; not a reviewer-response unit)\n"
            )
            continue
        loaded.append((p, data))
    return loaded


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Fail if placeholder content remains in units/*.json")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--allow-placeholder", action="store_true")
    args = parser.parse_args()

    if args.allow_placeholder:
        print("FINAL_CONTENT_GATE: SKIP (allow-placeholder enabled)")
        return 0

    root = Path(args.project_root)
    units_dir = root / "units"
    if not root.exists() or not root.is_dir() or not units_dir.exists() or not units_dir.is_dir():
        print("FINAL_CONTENT_GATE: FAIL")
        print(f"- Missing units directory: {units_dir}")
        return 1

    failures: list[str] = []
    ledger, ledger_err = load_user_confirmations(root)
    if ledger_err is not None:
        failures.append(ledger_err)
    units = _load_units_strict(units_dir, failures)
    comment_entries = [(p, u) for p, u in units if u.get("section") != "email"]
    comment_units = [u for _, u in comment_entries]
    valid_unit_ids: set[str] = set()
    for p, u in comment_entries:
        if p.stem:
            valid_unit_ids.add(p.stem)
        raw_uid = u.get("unit_id")
        if isinstance(raw_uid, str) and raw_uid.strip():
            valid_unit_ids.add(raw_uid.strip())

    for p, unit in comment_entries:
        uid = unit.get("unit_id", p.name)
        content = unit.get("content")
        if not isinstance(content, dict):
            failures.append(f"{uid}: invalid/missing content (must be object)")
            continue

        _, xref_status = resolve_cross_ref_target(
            unit,
            comment_units,
            valid_unit_ids=valid_unit_ids,
            self_aliases={p.stem},
            require_atomic_location=False,
            require_modification_landing=False,
            ledger=ledger,
        )
        valid_xref = xref_status == "ok"
        if xref_status not in {"empty", "ok"}:
            failures.append(f"{uid}: invalid cross_ref ({xref_status})")
        confirmed_deferred = has_valid_user_confirmation(unit, "deferred", ledger=ledger)

        core_scalar = [
            "reviewer_comment_zh",
            "reviewer_intent_zh",
            "response_zh",
            "response_en",
        ]
        for k in core_scalar:
            val = content.get(k)
            if _is_placeholder(val, allow_not_provided=confirmed_deferred):
                hint = _deferred_notice(val, confirmed_deferred=confirmed_deferred)
                failures.append(f"{uid}: placeholder in content.{k}{hint}")

        strategy = content.get("strategy")
        is_reb = is_rebuttal_strategy(strategy)
        en_val = content.get("revised_excerpt_en")
        zh_val = content.get("revised_excerpt_zh")
        en_nc = is_no_change_text(en_val)
        zh_nc = is_no_change_text(zh_val)
        pure_rebuttal_nc = is_pure_rebuttal_no_change(content)

        if valid_xref:
            if _is_explicit_ai_placeholder(en_val):
                failures.append(f"{uid}: placeholder in content.revised_excerpt_en")
            if _is_explicit_ai_placeholder(zh_val):
                failures.append(f"{uid}: placeholder in content.revised_excerpt_zh")
        else:
            if not en_nc and _is_placeholder(en_val, allow_not_provided=confirmed_deferred):
                hint = _deferred_notice(en_val, confirmed_deferred=confirmed_deferred)
                failures.append(f"{uid}: placeholder in content.revised_excerpt_en{hint}")
            if not zh_nc and _is_placeholder(zh_val, allow_not_provided=confirmed_deferred):
                hint = _deferred_notice(zh_val, confirmed_deferred=confirmed_deferred)
                failures.append(f"{uid}: placeholder in content.revised_excerpt_zh{hint}")

            if en_nc != zh_nc:
                failures.append(
                    f"{uid}: asymmetric no-change excerpts between content.revised_excerpt_en and content.revised_excerpt_zh"
                )
            elif en_nc and zh_nc and not is_reb:
                failures.append(
                    f"{uid}: no-change excerpts not allowed for non-rebuttal strategy {strategy!r}"
                )

        for k in ["notes_core_zh", "notes_support_zh"]:
            arr = content.get(k, [])
            if not isinstance(arr, list) or not arr:
                failures.append(f"{uid}: missing/empty content.{k}")
                continue
            if any(_is_placeholder(x, allow_not_provided=confirmed_deferred) for x in arr):
                has_np = any(_contains_not_provided(x) for x in arr)
                hint = _DEFERRED_NOTICE if (not confirmed_deferred and has_np) else ""
                failures.append(f"{uid}: placeholder in content.{k}{hint}")

        actions = content.get("modification_actions")
        if not isinstance(actions, list):
            failures.append(f"{uid}: missing/invalid content.modification_actions (must be list)")
        elif not actions:
            if not (pure_rebuttal_nc or valid_xref):
                failures.append(f"{uid}: missing/empty content.modification_actions")
        else:
            for i, act in enumerate(actions):
                if not isinstance(act, dict):
                    failures.append(f"{uid}: invalid content.modification_actions[{i}] (must be object)")
                    continue
                reason = act.get("reason", "")
                if _is_placeholder(reason, allow_not_provided=confirmed_deferred):
                    hint = _deferred_notice(reason, confirmed_deferred=confirmed_deferred)
                    failures.append(f"{uid}: placeholder in content.modification_actions[{i}].reason{hint}")

    if failures:
        print("FINAL_CONTENT_GATE: FAIL")
        for f in failures:
            print(f"- {f}")
        return 1

    print("FINAL_CONTENT_GATE: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
