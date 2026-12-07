#!/usr/bin/env python3
"""Hard gate checks for atomic reviewer-response project."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from build_full_package import (  # noqa: E402
    ABSENT_SENTINEL,
    collect_comment_pairs,
    comment_fingerprint,
    comments_semantic_sha256,
    docx_semantic_sha256,
    extract_semantic_email,
    read_docx_text_from_bytes,
    sha256_hex,
)
from rebuttal_rules import (  # noqa: E402
    NO_CHANGE_WORDS,
    configure_utf8_stdio,
    has_valid_user_confirmation,
    is_no_change_text,
    is_pure_rebuttal_no_change,
    is_rebuttal_strategy,
    load_user_confirmations,
    normalize_text,
    resolve_cross_ref_target,
)


REQUIRED_UNIT_KEYS = ["unit_id", "order", "reviewer", "section", "comment_number", "title", "source", "links", "content", "status"]
REQUIRED_CONTENT_KEYS = ["reviewer_comment_zh", "reviewer_comment_en", "response_en", "atomic_location", "revised_excerpt_en", "notes_core_zh", "notes_support_zh", "evidence"]
REQUIRED_LINK_KEYS = ["anchors", "manuscript_unit_ids", "si_unit_ids"]
PLACEHOLDERS = {"", "not provided by user", "[ai_fill_required] response to reviewer in english.", "[ai_fill_required] revised manuscript/si text in english."}


_DEFERRED_NOTICE = (
    " (contains 'Not provided by user'; requires explicit user verification and interactive ledger record)"
)
_MANUAL_NOTICE = "; manual confirmation must be recorded interactively in ledger"


def _norm(s: object) -> str:
    if s is None:
        return ""
    return str(s).strip().lower()


def _is_not_provided_text(v: object) -> bool:
    return _norm(v) == "not provided by user"


def _deferred_notice(v: object, *, confirmed_deferred: bool) -> str:
    if not confirmed_deferred and _is_not_provided_text(v):
        return _DEFERRED_NOTICE
    return ""


def _is_explicit_ai_placeholder(v: object) -> bool:
    n = _norm(v)
    return ("待ai" in n) or ("ai_fill_required" in n)


def _is_placeholder_text(v: object, *, allow_not_provided: bool = False) -> bool:
    n = _norm(v)
    if allow_not_provided and n == "not provided by user":
        return False
    if n in PLACEHOLDERS:
        return True
    return _is_explicit_ai_placeholder(n)


def _read_json_dict(path: Path, label: str, errors: list[str]) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"Invalid JSON in {label} ({path}): {exc}")
        return None
    if not isinstance(data, dict):
        errors.append(f"Invalid JSON in {label} ({path}): top-level must be object")
        return None
    return data


def _load_units_with_paths(units_dir: Path, errors: list[str]) -> list[tuple[Path, dict[str, Any]]]:
    units: list[tuple[Path, dict[str, Any]]] = []
    try:
        files = sorted(units_dir.glob("*.json"))
    except OSError as exc:
        errors.append(f"Unable to read units directory ({units_dir}): {exc}")
        return units
    for p in files:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"Invalid JSON in unit {p}: {exc}")
            continue
        if not isinstance(data, dict):
            errors.append(f"Invalid JSON in unit {p}: top-level must be object")
            continue
        if "unit_id" not in data:
            sys.stderr.write(
                f"[strict_gate] skip non-unit json {p.name} "
                f"(no 'unit_id'; not a reviewer-response unit)\n"
            )
            continue
        units.append((p, data))
    return units


def _load_units_strict(units_dir: Path, errors: list[str]) -> list[dict[str, Any]]:
    return [data for _, data in _load_units_with_paths(units_dir, errors)]


def _load_source_units_strict(source_dir: Path, label: str, errors: list[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        files = sorted(source_dir.glob("*.json"))
    except OSError as exc:
        errors.append(f"Unable to read {label} directory ({source_dir}): {exc}")
        return out
    for p in files:
        item = _read_json_dict(p, f"{label} unit", errors)
        if item is not None:
            out.append(item)
    return out


_FINGERPRINT_RE = re.compile(r"^sha256:v1:[0-9a-f]{64}$")


def _verify_input_identity(state: dict, units: list[dict], errors: list[str]) -> None:
    """round22 源绑定：读取当前三输入，核 project_state 的 raw/semantic identity、
    重新解析出的 comment topology 与每个 unit 的 fingerprint。email unit 豁免。

    input_identity 缺失的旧项目（round22 之前构建/手工装配）不做本层检查——
    legacy 项目的收口在 build 侧（rc=2 要求新 root），gate 只对声明过身份的
    项目 fail-closed。"""
    identity = state.get("input_identity")
    if identity is None:
        return

    def _bad(msg: str) -> None:
        errors.append(f"input identity error: {msg}")

    if not isinstance(identity, dict) or not isinstance(identity.get("semantic"), dict):
        _bad("project_state.input_identity malformed/tampered (source identity unverifiable)")
        return
    semantic = identity["semantic"]

    def _load_record(label: str, allow_absent: bool) -> bytes | None:
        record = identity.get(label)
        if allow_absent and record == ABSENT_SENTINEL:
            return None
        if not (isinstance(record, dict) and isinstance(record.get("path"), str)
                and isinstance(record.get("raw_sha256"), str)):
            _bad(f"{label} identity record malformed/tampered")
            return None
        path = Path(record["path"])
        if not path.is_file():
            _bad(f"{label} source file missing/unreadable: {path}")
            return None
        try:
            data = path.read_bytes()
        except OSError as exc:
            _bad(f"{label} source file unreadable: {path} ({exc.__class__.__name__})")
            return None
        actual = "sha256:" + sha256_hex(data)
        if actual != record["raw_sha256"]:
            _bad(f"{label} raw sha256 mismatch: source bytes changed since build "
                 f"(stored {record['raw_sha256'][:23]}..., current {actual[:23]}...)")
        return data

    comments_bytes = _load_record("comments", allow_absent=False)
    manuscript_bytes = _load_record("manuscript", allow_absent=False)
    si_bytes = _load_record("si", allow_absent=True)

    # semantic identity 重算比对（能读到的输入才比，读不到的已在上面报错）
    rows = None
    if comments_bytes is not None:
        try:
            comments_text = read_docx_text_from_bytes(comments_bytes)
            rows = collect_comment_pairs(comments_text)
            current = comments_semantic_sha256(rows, extract_semantic_email(comments_text))
        except Exception as exc:
            _bad(f"comments source unparsable: {exc.__class__.__name__}")
        else:
            if current != semantic.get("comments_sha256"):
                _bad("comments semantic identity mismatch: comment topology/text/email changed")
    if manuscript_bytes is not None:
        try:
            current = docx_semantic_sha256(manuscript_bytes)
        except Exception as exc:
            _bad(f"manuscript source unparsable: {exc.__class__.__name__}")
        else:
            if current != semantic.get("manuscript_sha256"):
                _bad("manuscript semantic identity mismatch: visible text/structure changed")
    si_declared_absent = identity.get("si") == ABSENT_SENTINEL
    if si_declared_absent:
        if semantic.get("si_sha256") != ABSENT_SENTINEL:
            _bad("si semantic identity mismatch: state says absent but semantic hash present")
    elif si_bytes is not None:
        try:
            current = docx_semantic_sha256(si_bytes)
        except Exception as exc:
            _bad(f"si source unparsable: {exc.__class__.__name__}")
        else:
            if current != semantic.get("si_sha256"):
                _bad("si semantic identity mismatch: visible text/structure changed")

    # unit fingerprint：自洽（unit 自身字段重算）+ 与当前 comment topology 对齐
    comment_units = sorted(
        (u for u in units if u.get("section") != "email"),
        key=lambda u: (u.get("order", 0), str(u.get("unit_id", ""))),
    )
    stored_fingerprints: list[str] = []
    for u in comment_units:
        uid = u.get("unit_id", "<unknown>")
        src_obj = u.get("source")
        stored = src_obj.get("reviewer_comment_fingerprint") if isinstance(src_obj, dict) else None
        if not (isinstance(stored, str) and _FINGERPRINT_RE.match(stored)):
            errors.append(f"unit fingerprint error: {uid} missing/invalid reviewer_comment_fingerprint")
            continue
        content_obj = u.get("content") if isinstance(u.get("content"), dict) else {}
        recomputed = comment_fingerprint(
            str(u.get("reviewer", "")), str(u.get("section", "")),
            str(u.get("comment_number", "")),
            str(content_obj.get("reviewer_comment_en", "")),
        )
        if recomputed != stored:
            errors.append(
                f"unit fingerprint mismatch: {uid} stored fingerprint does not match "
                f"its own reviewer/section/number/comment payload")
        stored_fingerprints.append(stored)
    if rows is not None and not any(e.startswith("unit fingerprint") for e in errors):
        expected = [
            comment_fingerprint(row.reviewer, row.section, row.number, row.comment_en)
            for row in rows
        ]
        if expected != stored_fingerprints:
            _bad("comment topology mismatch: current comments source does not match unit fingerprints "
                 f"(current {len(expected)} comments vs {len(stored_fingerprints)} units)")


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Strict gate for reviewer-response atomic project")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--require-links", action="store_true", help="Fail if a comment unit has no manuscript/si links")
    parser.add_argument("--allow-placeholder", action="store_true", help="Allow placeholder revised text without failing")
    args = parser.parse_args()

    root = Path(args.project_root)
    errors: list[str] = []

    state_p = root / "project_state.json"
    index_p = root / "index.json"
    units_dir = root / "units"
    m_dir = root / "manuscript_units"
    s_dir = root / "si_units"

    if not root.exists() or not root.is_dir():
        errors.append(f"Missing required project root directory: {root}")
    for p, is_dir in [(state_p, False), (index_p, False), (units_dir, True), (m_dir, True)]:
        if is_dir:
            if not p.exists() or not p.is_dir():
                errors.append(f"Missing required path: {p}")
        else:
            if not p.exists() or not p.is_file():
                errors.append(f"Missing required path: {p}")

    if errors:
        print("STRICT_GATE: FAIL")
        for e in errors:
            print(f"- {e}")
        return 1

    state = _read_json_dict(state_p, "project_state.json", errors)
    index_data = _read_json_dict(index_p, "index.json", errors)
    ledger, ledger_err = load_user_confirmations(root)
    if ledger_err is not None:
        errors.append(ledger_err)
    unit_entries = _load_units_with_paths(units_dir, errors)
    units = [data for _, data in unit_entries]

    if state is None or index_data is None:
        print("STRICT_GATE: FAIL")
        for e in errors:
            print(f"- {e}")
        return 1

    unit_map = {u.get("unit_id", ""): u for u in units}

    # round22：先核当前源文件与身份绑定（raw/semantic/topology/fingerprint）
    _verify_input_identity(state, units, errors)

    # Basic key checks
    for u in units:
        uid = u.get("unit_id", "<unknown>")
        for k in REQUIRED_UNIT_KEYS:
            if k not in u:
                errors.append(f"Unit {uid} missing key: {k}")
        content = u.get("content")
        if not isinstance(content, dict):
            errors.append(f"Unit {uid} content must be object")
        else:
            for k in REQUIRED_CONTENT_KEYS:
                if k not in content:
                    errors.append(f"Unit {uid} content missing key: {k}")
        links = u.get("links")
        if not isinstance(links, dict):
            errors.append(f"Unit {uid} links must be object")
        else:
            for k in REQUIRED_LINK_KEYS:
                if k not in links:
                    errors.append(f"Unit {uid} links missing key: {k}")

    # Count checks
    counts_obj = state.get("counts")
    expected_total = counts_obj.get("total_units") if isinstance(counts_obj, dict) else None
    if expected_total is not None and expected_total != len(units):
        errors.append(f"total_units mismatch: state={expected_total}, actual={len(units)}")

    # TOC leaf count vs comment unit count
    leaf_ids: list[Any] = []
    toc_obj = index_data.get("toc")
    reviewers_list = toc_obj.get("reviewers", []) if isinstance(toc_obj, dict) else []
    if isinstance(reviewers_list, list):
        for rv in reviewers_list:
            if not isinstance(rv, dict):
                continue
            for sec in rv.get("sections", []) if isinstance(rv.get("sections"), list) else []:
                if not isinstance(sec, dict):
                    continue
                for item in sec.get("items", []) if isinstance(sec.get("items"), list) else []:
                    if isinstance(item, dict):
                        leaf_ids.append(item.get("unit_id"))

    comment_entries = [(p, u) for p, u in unit_entries if u.get("section") != "email"]
    comment_units = [u for _, u in comment_entries]
    valid_unit_ids: set[str] = set()
    for p, u in comment_entries:
        if p.stem:
            valid_unit_ids.add(p.stem)
        raw_uid = u.get("unit_id")
        if isinstance(raw_uid, str) and raw_uid.strip():
            valid_unit_ids.add(raw_uid.strip())

    if len(leaf_ids) != len(comment_units):
        errors.append(f"TOC leaf count mismatch: toc={len(leaf_ids)}, comment_units={len(comment_units)}")

    for uid in leaf_ids:
        if uid not in unit_map:
            errors.append(f"TOC references missing unit_id: {uid}")

    m_units_all = _load_source_units_strict(m_dir, "manuscript", errors)
    s_units_all = _load_source_units_strict(s_dir, "si", errors) if s_dir.exists() and s_dir.is_dir() else []
    m_ids = {u.get("unit_id") for u in m_units_all}
    s_ids = {u.get("unit_id") for u in s_units_all}

    # Source atomic-unit structure checks (manuscript/SI)
    def _check_source_units(units_all: list[dict], label: str) -> None:
        section_like_count = 0
        for u in units_all:
            for key in ["unit_id", "paragraph_index", "text", "unit_type", "section_unit_id"]:
                if key not in u:
                    errors.append(f"{label} unit {u.get('unit_id','<unknown>')} missing key: {key}")
            utype = u.get("unit_type")
            if utype in {"section_block", "section_heading"}:
                section_like_count += 1
        if not units_all:
            errors.append(f"{label} units are empty")
            return
        if section_like_count == 0 and label == "manuscript":
            errors.append(f"{label} has no section-level units (section_block/section_heading)")

    _check_source_units(m_units_all, "manuscript")
    if s_units_all:
        _check_source_units(s_units_all, "si")

    # Link validity & substantive checks
    for unit_path, u in comment_entries:
        uid = u.get("unit_id", "<unknown>")
        links = u.get("links") if isinstance(u.get("links"), dict) else {}
        m_links = links.get("manuscript_unit_ids", [])
        s_links = links.get("si_unit_ids", [])
        if not isinstance(m_links, list):
            errors.append(f"Unit {uid} links.manuscript_unit_ids must be list")
            m_links = []
        if not isinstance(s_links, list):
            errors.append(f"Unit {uid} links.si_unit_ids must be list")
            s_links = []

        content = u.get("content")
        if not isinstance(content, dict):
            continue
        status = u.get("status") if isinstance(u.get("status"), dict) else {}

        for mid in m_links:
            if mid not in m_ids:
                errors.append(f"Unit {uid} links unknown manuscript unit: {mid}")
        for sid in s_links:
            if sid and sid not in s_ids:
                errors.append(f"Unit {uid} links unknown si unit: {sid}")

        if args.require_links and not (m_links or s_links):
            errors.append(f"Unit {uid} has no manuscript/si links")

        # Substantive-quality checks
        response_en_val = content.get("response_en")
        revised_en_val = content.get("revised_excerpt_en")
        revised_zh_val = content.get("revised_excerpt_zh")
        original_en_val = content.get("original_excerpt_en")

        revised_en_norm = normalize_text(revised_en_val)
        original_en_norm = normalize_text(original_en_val)
        excerpt_state = _norm(status.get("excerpt_state"))

        strategy = content.get("strategy")
        is_rebuttal = is_rebuttal_strategy(strategy)
        en_nc = is_no_change_text(revised_en_val)
        zh_nc = is_no_change_text(revised_zh_val)
        pure_rebuttal_nc = is_pure_rebuttal_no_change(content)
        _, xref_status = resolve_cross_ref_target(
            u,
            comment_units,
            valid_unit_ids=valid_unit_ids,
            self_aliases={unit_path.stem},
            require_atomic_location=True,
            require_modification_landing=False,
            ledger=ledger,
        )
        valid_xref = xref_status == "ok"
        if xref_status not in {"empty", "ok"}:
            errors.append(f"Unit {uid} invalid cross_ref ({xref_status})")
        confirmed_deferred = has_valid_user_confirmation(u, "deferred", ledger=ledger)
        confirmed_manual = has_valid_user_confirmation(u, "manual", ledger=ledger)

        if not args.allow_placeholder:
            if _is_placeholder_text(response_en_val, allow_not_provided=confirmed_deferred):
                hint = _deferred_notice(response_en_val, confirmed_deferred=confirmed_deferred)
                errors.append(f"Unit {uid} response_en is placeholder/empty{hint}")

            if valid_xref:
                if _is_explicit_ai_placeholder(revised_en_val):
                    errors.append(f"Unit {uid} revised_excerpt_en is placeholder/empty")
            else:
                if not en_nc and _is_placeholder_text(revised_en_val, allow_not_provided=confirmed_deferred):
                    hint = _deferred_notice(revised_en_val, confirmed_deferred=confirmed_deferred)
                    errors.append(f"Unit {uid} revised_excerpt_en is placeholder/empty{hint}")
                elif en_nc and not is_rebuttal:
                    errors.append(
                        f"Unit {uid} revised_excerpt_en is no-change but strategy is {strategy!r} "
                        f"(only exact rebuttal strategies allowed)"
                    )

            ai_fields = [
                ("reviewer_comment_zh", content.get("reviewer_comment_zh")),
                ("reviewer_intent_zh", content.get("reviewer_intent_zh")),
                ("response_zh", content.get("response_zh")),
            ]
            for field_name, value in ai_fields:
                if _is_placeholder_text(value, allow_not_provided=confirmed_deferred):
                    hint = _deferred_notice(value, confirmed_deferred=confirmed_deferred)
                    errors.append(f"Unit {uid} {field_name} is placeholder/empty{hint}")

            if valid_xref:
                if _is_explicit_ai_placeholder(revised_zh_val):
                    errors.append(f"Unit {uid} revised_excerpt_zh is placeholder/empty")
            else:
                if not zh_nc and _is_placeholder_text(revised_zh_val, allow_not_provided=confirmed_deferred):
                    hint = _deferred_notice(revised_zh_val, confirmed_deferred=confirmed_deferred)
                    errors.append(f"Unit {uid} revised_excerpt_zh is placeholder/empty{hint}")
                elif zh_nc and not is_rebuttal:
                    errors.append(
                        f"Unit {uid} revised_excerpt_zh is no-change but strategy is {strategy!r} "
                        f"(only exact rebuttal strategies allowed)"
                    )

                if en_nc != zh_nc:
                    errors.append(
                        f"Unit {uid} asymmetric no-change excerpts (revised_excerpt_en vs revised_excerpt_zh)"
                    )

            notes_core = content.get("notes_core_zh", [])
            notes_support = content.get("notes_support_zh", [])
            if (
                not isinstance(notes_core, list)
                or not notes_core
                or any(_is_placeholder_text(x, allow_not_provided=confirmed_deferred) for x in notes_core)
            ):
                has_np = isinstance(notes_core, list) and any(_is_not_provided_text(x) for x in notes_core)
                hint = _DEFERRED_NOTICE if (not confirmed_deferred and has_np) else ""
                errors.append(f"Unit {uid} notes_core_zh is placeholder/empty{hint}")
            if (
                not isinstance(notes_support, list)
                or not notes_support
                or any(_is_placeholder_text(x, allow_not_provided=confirmed_deferred) for x in notes_support)
            ):
                has_np = isinstance(notes_support, list) and any(_is_not_provided_text(x) for x in notes_support)
                hint = _DEFERRED_NOTICE if (not confirmed_deferred and has_np) else ""
                errors.append(f"Unit {uid} notes_support_zh is placeholder/empty{hint}")

        all_placeholders_or_no_change = PLACEHOLDERS | NO_CHANGE_WORDS
        if (
            original_en_norm not in all_placeholders_or_no_change
            and revised_en_norm not in all_placeholders_or_no_change
            and revised_en_norm == original_en_norm
        ):
            errors.append(f"Unit {uid} revised_excerpt_en is identical to original_excerpt_en")

        if excerpt_state == "needs_manual_revision" and not args.allow_placeholder and not confirmed_manual:
            errors.append(
                f"Unit {uid} excerpt_state=needs_manual_revision (manual revision required{_MANUAL_NOTICE})"
            )

        atomic_loc = content.get("atomic_location")
        if not isinstance(atomic_loc, dict):
            errors.append(f"Unit {uid} invalid/missing atomic_location (must be object)")
        else:
            raw_m_uid = atomic_loc.get("manuscript_unit_id")
            m_uid = _norm(raw_m_uid)
            m_sent_idx = atomic_loc.get("manuscript_sentence_index")
            if not (pure_rebuttal_nc or valid_xref or confirmed_manual):
                if raw_m_uid is None or m_uid in {"", "none"}:
                    errors.append(f"Unit {uid} missing atomic_location.manuscript_unit_id")
                if m_sent_idx is None:
                    errors.append(f"Unit {uid} missing atomic_location.manuscript_sentence_index")

    if errors:
        print("STRICT_GATE: FAIL")
        for e in errors:
            print(f"- {e}")
        return 1

    print("STRICT_GATE: PASS")
    print(f"- units: {len(units)}")
    print(f"- toc leaf items: {len(leaf_ids)}")
    print(f"- manuscript units: {len(m_ids)}")
    print(f"- si units: {len(s_ids)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
