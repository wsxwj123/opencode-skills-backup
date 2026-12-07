#!/usr/bin/env python3
"""Single source of truth for pure-rebuttal / no-change rules in reviewer-response-sci."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

_CROSS_REF_RC_RE = re.compile(
    r"r(?:eviewer)?\s*#?\s*(\d+)\D{0,12}?c(?:omment)?\s*#?\s*(\d+)",
    re.IGNORECASE,
)
_CROSS_REF_UID_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_-])(u-[A-Za-z0-9_-]+)(?![A-Za-z0-9_-])",
    re.IGNORECASE,
)

VALID_EXCEPTION_KINDS: frozenset[str] = frozenset({"deferred", "manual", "user_stat"})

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


def _is_explicit_ai_placeholder(v: object) -> bool:
    if not isinstance(v, str):
        return False
    low = v.strip().lower()
    return (
        "ai_fill_required" in low
        or "待ai" in low
        or low.startswith("[pending")
        or v.strip().startswith("【待")
        or "[todo:" in low
    )


def _is_not_provided_text(v: object) -> bool:
    if not isinstance(v, str):
        return False
    return "not provided by user" in v.strip().lower()


def _is_empty_or_placeholder(v: object) -> bool:
    if not isinstance(v, str):
        return True
    s = v.strip()
    if not s:
        return True
    return _is_explicit_ai_placeholder(s) or _is_not_provided_text(s)


def compute_unit_content_sha256(unit: dict) -> str:
    """Compute canonical content fingerprint for a single atomic unit."""
    status = unit.get("status") if isinstance(unit.get("status"), dict) else {}
    payload = {
        "unit_id": str(unit.get("unit_id", "")),
        "content": unit.get("content"),
        "excerpt_state": status.get("excerpt_state", ""),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def load_user_confirmations(project_root: Path | str) -> tuple[dict[str, Any], str | None]:
    """Load <project_root>/logs/user_confirmations.json with fail-closed error reporting."""
    ledger_path = Path(project_root) / "logs" / "user_confirmations.json"
    if not ledger_path.exists():
        return {}, None
    if not ledger_path.is_file():
        return {}, f"confirmation ledger is not a regular file: {ledger_path}"
    try:
        raw = ledger_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {}, f"invalid confirmation ledger ({ledger_path}): {exc}"
    if not isinstance(data, dict):
        return {}, f"invalid confirmation ledger ({ledger_path}): top-level must be object"
    records = data.get("records")
    if records is not None and not isinstance(records, dict):
        return {}, f"invalid confirmation ledger ({ledger_path}): records must be object"
    return data, None


def _get_valid_confirmation_entry(
    unit: object,
    kind: str,
    *,
    ledger: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if not isinstance(unit, dict) or not isinstance(ledger, dict):
        return None
    if kind not in VALID_EXCEPTION_KINDS:
        return None
    uid = str(unit.get("unit_id", "") or "").strip()
    if not uid:
        return None
    records = ledger.get("records")
    if not isinstance(records, dict):
        return None
    unit_records = records.get(uid)
    if not isinstance(unit_records, dict):
        return None
    entry = unit_records.get(kind)
    if not isinstance(entry, dict):
        return None
    reason = entry.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        return None
    stored_fp = entry.get("content_sha256")
    if not isinstance(stored_fp, str) or stored_fp != compute_unit_content_sha256(unit):
        return None
    if kind == "user_stat":
        stats = entry.get("stats")
        if (
            not isinstance(stats, list)
            or not stats
            or not all(isinstance(s, str) and s.strip() for s in stats)
        ):
            return None
    return entry


def has_valid_user_confirmation(
    unit: object,
    kind: str,
    *,
    ledger: dict[str, Any] | None = None,
) -> bool:
    """Pure check whether unit has a fingerprint-matching confirmation entry of `kind`."""
    return _get_valid_confirmation_entry(unit, kind, ledger=ledger) is not None


def get_valid_user_confirmed_stats(
    unit: object,
    *,
    ledger: dict[str, Any] | None = None,
) -> list[str]:
    """Pure helper returning fingerprint-verified user_stat strings for `unit`."""
    entry = _get_valid_confirmation_entry(unit, "user_stat", ledger=ledger)
    if entry is None:
        return []
    return [s.strip() for s in entry["stats"] if isinstance(s, str) and s.strip()]


def get_valid_unit_exceptions(
    unit: object,
    *,
    ledger: dict[str, Any] | None = None,
) -> dict[str, dict[str, Any]]:
    """Pure helper returning all fingerprint-valid exception records for `unit`."""
    out: dict[str, dict[str, Any]] = {}
    for kind in ("deferred", "manual", "user_stat"):
        entry = _get_valid_confirmation_entry(unit, kind, ledger=ledger)
        if entry is not None:
            out[kind] = dict(entry)
    return out


def is_substantive_canonical_target(
    target_unit: object,
    *,
    require_atomic_location: bool = False,
    require_modification_landing: bool = False,
    source_is_rebuttal: bool = False,
    ledger: dict[str, Any] | None = None,
) -> bool:
    """Validate whether a resolved cross_ref target is a substantive canonical unit."""
    if not isinstance(target_unit, dict):
        return False
    if target_unit.get("section") == "email":
        return False
    content = target_unit.get("content")
    if not isinstance(content, dict):
        return False

    # Target must have a concrete, non-placeholder response_en.
    if _is_empty_or_placeholder(content.get("response_en")):
        return False

    # Pure rebuttal no-change target is only acceptable when the source itself is
    # a rebuttal strategy AND modification landing is not required.
    if is_pure_rebuttal_no_change(content):
        return bool(source_is_rebuttal and not require_modification_landing)

    rev_en = content.get("revised_excerpt_en")
    rev_zh = content.get("revised_excerpt_zh")

    # Target excerpts must not carry explicit AI placeholders or deferred markers.
    if _is_explicit_ai_placeholder(rev_en) or _is_not_provided_text(rev_en):
        return False
    if _is_explicit_ai_placeholder(rev_zh) or _is_not_provided_text(rev_zh):
        return False

    # Substantive modification requirement: valid modification_actions OR concrete revised_excerpt_en.
    actions = content.get("modification_actions")
    has_valid_action = False
    if isinstance(actions, list):
        for act in actions:
            if not isinstance(act, dict):
                continue
            reason = act.get("reason")
            if not _is_empty_or_placeholder(reason):
                has_valid_action = True
                break

    has_valid_revised = (
        isinstance(rev_en, str)
        and bool(rev_en.strip())
        and not _is_empty_or_placeholder(rev_en)
        and not is_no_change_text(rev_en)
    )
    if not (has_valid_action or has_valid_revised):
        return False

    if require_atomic_location:
        if not has_valid_user_confirmation(target_unit, "manual", ledger=ledger):
            loc = content.get("atomic_location")
            if not isinstance(loc, dict):
                return False
            raw_mid = loc.get("manuscript_unit_id")
            mid = normalize_text(raw_mid)
            msent = loc.get("manuscript_sentence_index")
            if raw_mid is None or mid in {"", "none"} or msent is None:
                return False

    return True


def _unit_key(unit: dict) -> str:
    raw = unit.get("unit_id")
    if isinstance(raw, str) and raw.strip():
        return raw.strip().lower()
    return f"__id_{id(unit)}"


def resolve_cross_ref_target(
    unit: object,
    units: list[dict] | None,
    *,
    valid_unit_ids: set[str] | frozenset[str] | None = None,
    self_aliases: set[str] | frozenset[str] | None = None,
    require_atomic_location: bool = False,
    require_modification_landing: bool = False,
    ledger: dict[str, Any] | None = None,
) -> tuple[dict | None, str]:
    """Pure single-source-of-truth cross_ref graph resolver.

    Returns (target_unit_or_None, reason_code) where reason_code is one of:
      'empty', 'self_ref', 'target_not_found', 'cycle', 'chained_ref',
      'target_incomplete', 'ok'.
    """
    if not isinstance(unit, dict):
        return None, "empty"
    content = unit.get("content")
    if not isinstance(content, dict):
        return None, "empty"
    ref = _extract_cross_ref_text(content)
    if not ref:
        return None, "empty"

    comment_units = [
        u for u in (units or [])
        if isinstance(u, dict) and u.get("section") != "email"
    ]

    valid_low: set[str] | None = None
    if isinstance(valid_unit_ids, (set, frozenset)):
        valid_low = {
            v.strip().lower()
            for v in valid_unit_ids
            if isinstance(v, str) and v.strip()
        }

    uid_to_unit: dict[str, dict] = {}
    for other in comment_units:
        raw_uid = other.get("unit_id")
        if isinstance(raw_uid, str) and raw_uid.strip():
            uid_low = raw_uid.strip().lower()
            if valid_low is None or uid_low in valid_low:
                uid_to_unit[uid_low] = other

    def _direct_step(src: dict, extra_self_aliases: set[str] | frozenset[str] | None = None) -> tuple[dict | None, str]:
        src_content = src.get("content")
        if not isinstance(src_content, dict):
            return None, "empty"
        src_ref = _extract_cross_ref_text(src_content)
        if not src_ref:
            return None, "empty"

        self_low: set[str] = set()
        raw_self = src.get("unit_id")
        if isinstance(raw_self, str) and raw_self.strip():
            self_low.add(raw_self.strip().lower())
        if isinstance(extra_self_aliases, (set, frozenset)):
            for alias in extra_self_aliases:
                if isinstance(alias, str) and alias.strip():
                    self_low.add(alias.strip().lower())

        ref_low = src_ref.lower()
        if ref_low in self_low:
            return None, "self_ref"
        if ref_low in uid_to_unit:
            return uid_to_unit[ref_low], "found"

        for m in _CROSS_REF_UID_TOKEN_RE.finditer(src_ref):
            tok_low = m.group(1).lower()
            if tok_low in self_low:
                return None, "self_ref"
            if tok_low in uid_to_unit:
                return uid_to_unit[tok_low], "found"

        rc_match = _CROSS_REF_RC_RE.search(src_ref)
        if rc_match:
            r_no, c_no = rc_match.group(1), rc_match.group(2)
            r_self = _numkey(src.get("reviewer"))
            c_self = _numkey(src.get("comment_number"))
            if r_self and c_self and r_no == r_self and c_no == c_self:
                return None, "self_ref"
            for other in comment_units:
                other_uid = other.get("unit_id")
                if not isinstance(other_uid, str) or not other_uid.strip():
                    continue
                other_low = other_uid.strip().lower()
                if valid_low is not None and other_low not in valid_low:
                    continue
                if (
                    _numkey(other.get("reviewer")) == r_no
                    and _numkey(other.get("comment_number")) == c_no
                ):
                    if other_low in self_low:
                        return None, "self_ref"
                    return other, "found"

        return None, "target_not_found"

    first_target, step_status = _direct_step(unit, self_aliases)
    if step_status != "found" or first_target is None:
        return None, step_status

    # Graph traversal to detect cycles (2-cycle, N-cycle, and rho-shaped graphs) before chained_ref.
    visited: set[str] = {_unit_key(unit)}
    curr = first_target
    while True:
        curr_key = _unit_key(curr)
        if curr_key in visited:
            return None, "cycle"
        visited.add(curr_key)
        nxt, nxt_status = _direct_step(curr)
        if nxt_status == "self_ref":
            return None, "cycle"
        if nxt_status == "found" and nxt is not None:
            curr = nxt
            continue
        break

    # Disallow chained references: canonical target must not itself declare a cross_ref.
    target_content = first_target.get("content") if isinstance(first_target.get("content"), dict) else {}
    if _extract_cross_ref_text(target_content):
        return None, "chained_ref"

    source_is_rebuttal = is_rebuttal_strategy(content.get("strategy"))
    if not is_substantive_canonical_target(
        first_target,
        require_atomic_location=require_atomic_location,
        require_modification_landing=require_modification_landing,
        source_is_rebuttal=source_is_rebuttal,
        ledger=ledger,
    ):
        return None, "target_incomplete"

    return first_target, "ok"


def has_valid_cross_ref(
    unit: object,
    valid_unit_ids: object,
    *,
    units: list[dict] | None = None,
    self_aliases: set[str] | frozenset[str] | None = None,
    require_atomic_location: bool = False,
    require_modification_landing: bool = False,
    ledger: dict[str, Any] | None = None,
) -> bool:
    """Return True iff unit.content.cross_ref resolves cleanly to a canonical target unit."""
    if not isinstance(valid_unit_ids, (set, frozenset)):
        return False
    _, status = resolve_cross_ref_target(
        unit,
        units,
        valid_unit_ids=valid_unit_ids,
        self_aliases=self_aliases,
        require_atomic_location=require_atomic_location,
        require_modification_landing=require_modification_landing,
        ledger=ledger,
    )
    return status == "ok"


def validate_project_structure(
    project_root: Path | str,
    *,
    require_email: bool = True,
    require_project_state: bool = True,
    allow_missing_email_count_delta: bool = False,
) -> tuple[dict[str, Any] | None, str | None]:
    """Shared structural integrity validator for render_docx and render_from_atomic_json."""
    root = Path(project_root)
    if not root.exists() or not root.is_dir():
        return None, f"project_root does not exist or is not a directory: {root}"

    units_dir = root / "units"
    if not units_dir.exists() or not units_dir.is_dir():
        return None, f"missing units directory: {units_dir}"

    index_path = root / "index.json"
    if not index_path.exists() or not index_path.is_file():
        return None, f"missing index.json: {index_path}"
    try:
        index_data = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, f"invalid index.json ({index_path}): {exc}"
    if not isinstance(index_data, dict):
        return None, f"invalid index.json ({index_path}): top-level must be object"

    toc = index_data.get("toc")
    if not isinstance(toc, dict) or not isinstance(toc.get("reviewers"), list):
        return None, f"invalid index.json ({index_path}): toc.reviewers must be list"

    state_path = root / "project_state.json"
    state_data: dict[str, Any] | None = None
    if require_project_state:
        if not state_path.exists() or not state_path.is_file():
            return None, f"missing project_state.json: {state_path}"
        try:
            loaded_state = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return None, f"invalid project_state.json ({state_path}): {exc}"
        if not isinstance(loaded_state, dict):
            return None, f"invalid project_state.json ({state_path}): top-level must be object"
        state_data = loaded_state
    elif state_path.exists() and state_path.is_file():
        try:
            loaded_state = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(loaded_state, dict):
                state_data = loaded_state
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            state_data = None

    units: list[dict[str, Any]] = []
    unit_map: dict[str, dict[str, Any]] = {}
    email_unit: dict[str, Any] | None = None
    comment_units: list[dict[str, Any]] = []

    try:
        unit_files = sorted(units_dir.glob("*.json"))
    except OSError as exc:
        return None, f"cannot list units directory ({units_dir}): {exc}"

    for p in unit_files:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return None, f"invalid unit JSON ({p.name}): {exc}"
        if not isinstance(data, dict):
            return None, f"invalid unit JSON ({p.name}): top-level must be object"
        if "unit_id" not in data:
            sys.stderr.write(
                f"[validate_project_structure] skip non-unit json {p.name} "
                f"(no 'unit_id'; not a reviewer-response unit)\n"
            )
            continue
        uid = data.get("unit_id")
        if not isinstance(uid, str) or not uid.strip():
            return None, f"invalid unit_id in {p.name}: must be non-empty string"
        if uid in unit_map:
            return None, f"duplicate unit_id detected: {uid}"
        units.append(data)
        unit_map[uid] = data
        if data.get("section") == "email" or p.name == "000_email.json":
            if email_unit is not None:
                return None, f"duplicate email unit detected: {p.name}"
            email_unit = data
        else:
            comment_units.append(data)

    if require_email and email_unit is None:
        return None, "missing required email unit: units/000_email.json"

    leaf_ids: list[str] = []
    seen_leaf: set[str] = set()
    for rev in toc.get("reviewers", []):
        if not isinstance(rev, dict) or not isinstance(rev.get("sections"), list):
            return None, "invalid index.json: reviewer entry malformed"
        for sec in rev.get("sections", []):
            if not isinstance(sec, dict) or not isinstance(sec.get("items"), list):
                return None, "invalid index.json: section entry malformed"
            for item in sec.get("items", []):
                if not isinstance(item, dict):
                    return None, "invalid index.json: item entry malformed"
                uid = item.get("unit_id")
                if not isinstance(uid, str) or not uid.strip():
                    return None, "invalid index.json: item missing unit_id"
                if uid in seen_leaf:
                    return None, f"duplicate unit_id in index.json TOC: {uid}"
                seen_leaf.add(uid)
                leaf_ids.append(uid)

    disk_comment_ids = {str(u["unit_id"]) for u in comment_units}
    if len(leaf_ids) != len(comment_units) or seen_leaf != disk_comment_ids:
        missing_on_disk = sorted(seen_leaf - disk_comment_ids)
        missing_in_toc = sorted(disk_comment_ids - seen_leaf)
        return (
            None,
            f"TOC leaf unit_ids mismatch disk comment units "
            f"(missing_on_disk={missing_on_disk}, missing_in_toc={missing_in_toc})",
        )

    if state_data is not None and isinstance(state_data.get("counts"), dict):
        counts = state_data["counts"]
        expected_total = counts.get("total_units")
        expected_comments = counts.get("comment_units")
        if email_unit is None and allow_missing_email_count_delta:
            if isinstance(expected_comments, int) and expected_comments != len(comment_units):
                return (
                    None,
                    f"project_state counts.comment_units mismatch: "
                    f"state={expected_comments}, actual={len(comment_units)}",
                )
            if isinstance(expected_total, int) and expected_total not in {len(units), len(units) + 1}:
                return (
                    None,
                    f"project_state counts.total_units mismatch: "
                    f"state={expected_total}, actual={len(units)}",
                )
        else:
            if isinstance(expected_total, int) and expected_total != len(units):
                return (
                    None,
                    f"project_state counts.total_units mismatch: "
                    f"state={expected_total}, actual={len(units)}",
                )
            if isinstance(expected_comments, int) and expected_comments != len(comment_units):
                return (
                    None,
                    f"project_state counts.comment_units mismatch: "
                    f"state={expected_comments}, actual={len(comment_units)}",
                )

    return (
        {
            "state": state_data,
            "index": index_data,
            "units": units,
            "unit_map": unit_map,
            "email_unit": email_unit,
            "comment_units": comment_units,
            "leaf_ids": leaf_ids,
        },
        None,
    )


def is_user_confirmed_deferred(unit: object) -> bool:
    """Deprecated unit-level boolean bypass; always returns False."""
    _ = unit
    return False


def is_user_confirmed_manual(unit: object) -> bool:
    """Deprecated unit-level boolean bypass; always returns False."""
    _ = unit
    return False
