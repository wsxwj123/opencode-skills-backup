#!/usr/bin/env python3
"""State manager for atomic reviewer-response units."""

from __future__ import annotations
import sys as _sys
try:  # Windows GBK 控制台/管道捕获下 emoji print 防 UnicodeEncodeError
    _sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    _sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import argparse
import json
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in _sys.path:
    _sys.path.insert(0, _SCRIPT_DIR)

from rebuttal_rules import (  # noqa: E402
    NO_CHANGE_WORDS,
    VALID_EXCEPTION_KINDS,
    compute_unit_content_sha256,
    configure_utf8_stdio,
    get_valid_unit_exceptions,
    has_valid_user_confirmation,
    is_no_change_text,
    is_pure_rebuttal_no_change,
    load_user_confirmations,
    normalize_text,
    resolve_cross_ref_target,
)
from unit_glob import iter_units  # noqa: E402

try:
    import fcntl
except Exception:  # pragma: no cover
    fcntl = None

VALID_STATES = ["prewrite", "draft", "checked", "final"]


def _read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


@contextmanager
def _lock(project_root: Path):
    lock_path = project_root / "logs" / ".state.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o644)
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        if fcntl is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except Exception:
                pass
        os.close(fd)


def _unit_files(project_root: Path) -> list[Path]:
    return [p for p, _ in iter_units(project_root / "units")]


def _state_path(project_root: Path) -> Path:
    return project_root / "logs" / "unit_state.json"


def _load_state(project_root: Path) -> dict:
    return _read_json(_state_path(project_root), {"updated_at": "", "units": {}, "pipeline": {}})


def _sync_units(project_root: Path, state: dict) -> dict:
    units = state.setdefault("units", {})
    for fp in _unit_files(project_root):
        u = _read_json(fp, {})
        uid = u.get("unit_id")
        if not uid:
            continue
        item = units.setdefault(uid, {})
        item.setdefault("state", "final" if u.get("section") == "email" else "draft")
        item["title"] = u.get("title", uid)
        item["reviewer"] = u.get("reviewer", "")
        item["section"] = u.get("section", "")
        item["comment_number"] = str(u.get("comment_number", ""))
    state["updated_at"] = datetime.now(timezone.utc).isoformat()
    return state


def cmd_init(args) -> int:
    root = Path(args.project_root)
    with _lock(root):
        state = {"updated_at": "", "units": {}, "pipeline": {"last_run": "", "last_status": ""}}
        state = _sync_units(root, state)
        _write_json(_state_path(root), state)
    print("STATE_INIT: PASS")
    print(f"- units tracked: {len(state['units'])}")
    return 0


def cmd_sync(args) -> int:
    root = Path(args.project_root)
    with _lock(root):
        state = _load_state(root)
        before = len(state.get("units", {}))
        state = _sync_units(root, state)
        after = len(state.get("units", {}))
        if args.pipeline_status:
            state.setdefault("pipeline", {})["last_status"] = args.pipeline_status
            state["pipeline"]["last_run"] = datetime.now(timezone.utc).isoformat()
        _write_json(_state_path(root), state)
    print("STATE_SYNC: PASS")
    print(f"- units before: {before}")
    print(f"- units after: {after}")
    return 0


def cmd_set(args) -> int:
    root = Path(args.project_root)
    if args.state not in VALID_STATES:
        print(f"STATE_SET: FAIL\n- invalid state: {args.state}")
        return 1
    with _lock(root):
        state = _load_state(root)
        state = _sync_units(root, state)
        units = state.setdefault("units", {})
        if args.unit_id not in units:
            print(f"STATE_SET: FAIL\n- unknown unit_id: {args.unit_id}")
            return 1
        units[args.unit_id]["state"] = args.state
        units[args.unit_id]["updated_at"] = datetime.now(timezone.utc).isoformat()
        if args.note:
            units[args.unit_id]["note"] = args.note
        _write_json(_state_path(root), state)
    print("STATE_SET: PASS")
    print(f"- unit: {args.unit_id}")
    print(f"- state: {args.state}")
    return 0


def _snapshots_dir(project_root: Path) -> Path:
    return project_root / "logs" / "snapshots"


def cmd_snapshot(args) -> int:
    import shutil

    root = Path(args.project_root)
    units_dir = root / "units"
    if not units_dir.exists():
        print("STATE_SNAPSHOT: FAIL")
        print(f"- units dir not found: {units_dir}")
        return 1
    with _lock(root):
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
        dest = _snapshots_dir(root) / f"units_{ts}"
        dest.mkdir(parents=True, exist_ok=True)
        copied = []
        for fp in _unit_files(root):
            shutil.copy2(fp, dest / fp.name)
            copied.append(fp.name)
        # also snapshot key tracking products if present
        for extra in ("index.json", "project_state.json"):
            ep = root / extra
            if ep.exists():
                shutil.copy2(ep, dest / extra)
                copied.append(extra)
    print("STATE_SNAPSHOT: PASS")
    print(f"- snapshot dir: {dest}")
    print(f"- files copied: {len(copied)}")
    return 0


def cmd_rollback(args) -> int:
    import shutil

    root = Path(args.project_root)
    snaps_dir = _snapshots_dir(root)
    if args.snapshot:
        snap = Path(args.snapshot)
        if not snap.is_absolute():
            snap = snaps_dir / args.snapshot
    else:
        candidates = sorted(p for p in snaps_dir.glob("units_*") if p.is_dir())
        if not candidates:
            print("STATE_ROLLBACK: FAIL")
            print(f"- no snapshot found under: {snaps_dir}")
            return 1
        snap = candidates[-1]
    if not snap.exists():
        print("STATE_ROLLBACK: FAIL")
        print(f"- snapshot not found: {snap}")
        return 1
    with _lock(root):
        units_dir = root / "units"
        units_dir.mkdir(parents=True, exist_ok=True)
        restored = []
        for fp in sorted(snap.glob("*.json")):
            if fp.name in ("index.json", "project_state.json"):
                shutil.copy2(fp, root / fp.name)
            else:
                shutil.copy2(fp, units_dir / fp.name)
            restored.append(fp.name)
    print("STATE_ROLLBACK: PASS")
    print(f"- from snapshot: {snap}")
    print(f"- files restored: {len(restored)}")
    for name in restored:
        print(f"  - {name}")
    return 0


_PLACEHOLDER = "[PENDING Step 7]"
_NO_CHANGE_VALUES = NO_CHANGE_WORDS | {"无改动"}


def _is_explicit_ai_placeholder(value: object) -> bool:
    if not isinstance(value, str):
        return False
    low = value.strip().lower()
    return (
        low == _PLACEHOLDER.lower()
        or low.startswith("[ai_fill_required]")
        or low.startswith("[pending")
        or "待ai" in low
        or "ai_fill_required" in low
        or value.strip().startswith("【待")
    )


def _is_placeholder(value: object, *, allow_not_provided: bool = False) -> bool:
    if not isinstance(value, str):
        return True
    v = value.strip()
    low = v.lower()
    if not v:
        return True
    if not allow_not_provided and low == "not provided by user":
        return True
    return _is_explicit_ai_placeholder(v)


def _is_no_change(value: object) -> bool:
    if not isinstance(value, str):
        return False
    return is_no_change_text(value) or normalize_text(value) in _NO_CHANGE_VALUES


def _extract_cross_ref_label(content: dict) -> str:
    raw = content.get("cross_ref")
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, dict):
        for key in ("target_unit_id", "unit_id"):
            val = raw.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{os.getpid()}.tmp"
    try:
        with open(tmp_path, "wb") as fh:
            fh.write(data)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def _atomic_write_text(path: Path, text: str) -> None:
    _atomic_write_bytes(path, text.encode("utf-8"))


def _ledger_path(project_root: Path) -> Path:
    return project_root / "logs" / "user_confirmations.json"


def _audit_log_path(project_root: Path) -> Path:
    return project_root / "logs" / "USER_CONFIRMATION_AUDIT.log"


def _validate_reason_text(reason: object) -> tuple[str | None, str | None]:
    if not isinstance(reason, str):
        return None, "invalid_reason: reason must be string"
    if any(ch in reason for ch in ("\r", "\n", "\t")):
        return None, "invalid_reason: control characters are not allowed"
    cleaned = reason.strip()
    if len(cleaned) < 4 or len(cleaned) > 500:
        return None, "invalid_reason: length must be between 4 and 500 characters"
    if _is_explicit_ai_placeholder(cleaned) or "not provided by user" in cleaned.lower():
        return None, "invalid_reason: placeholder text is not allowed"
    return cleaned, None


def _validate_stat_expr(stat: object) -> tuple[str | None, str | None]:
    if not isinstance(stat, str):
        return None, "invalid_stat: stat must be string"
    if any(ch in stat for ch in ("\r", "\n", "\t", ";")):
        return None, "invalid_stat: control characters or semicolons are not allowed"
    cleaned = " ".join(stat.strip().split())
    if len(cleaned) < 3 or len(cleaned) > 120:
        return None, "invalid_stat: length must be between 3 and 120 characters"
    if _is_explicit_ai_placeholder(cleaned) or "not provided by user" in cleaned.lower():
        return None, "invalid_stat: placeholder text is not allowed"
    return cleaned, None


def _find_comment_unit_strict(root: Path, unit_id: str) -> tuple[dict | None, str | None]:
    units_dir = root / "units"
    if not root.exists() or not root.is_dir():
        return None, f"project_root_missing: {root}"
    if not units_dir.exists() or not units_dir.is_dir():
        return None, f"units_dir_missing: {units_dir}"
    try:
        files = sorted(units_dir.glob("*.json"))
    except OSError as exc:
        return None, f"units_dir_unreadable: {exc}"

    corrupt_errors: list[str] = []
    for fp in files:
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            corrupt_errors.append(f"{fp.name}: {exc}")
            continue
        if not isinstance(data, dict):
            corrupt_errors.append(f"{fp.name}: top-level must be object")
            continue
        if data.get("unit_id") == unit_id:
            if data.get("section") == "email" or fp.name == "000_email.json":
                return None, f"email_unit_not_allowed: {unit_id}"
            return data, None

    if corrupt_errors:
        return None, f"corrupt_unit_json: {'; '.join(corrupt_errors)}"
    return None, f"unit_not_found: {unit_id}"


def _write_ledger_and_audit(
    root: Path,
    new_ledger: dict,
    audit_line: str,
    err_prefix: str,
) -> int:
    ledger_file = _ledger_path(root)
    audit_file = _audit_log_path(root)
    existed_before = ledger_file.exists()
    old_bytes: bytes | None = None
    if existed_before:
        try:
            old_bytes = ledger_file.read_bytes()
        except OSError as exc:
            _sys.stderr.write(f"{err_prefix}: write_failed ({exc})\n")
            return 2

    payload_text = json.dumps(new_ledger, ensure_ascii=False, indent=2) + "\n"
    try:
        _atomic_write_text(ledger_file, payload_text)
    except OSError as exc:
        _sys.stderr.write(f"{err_prefix}: write_failed ({exc})\n")
        return 2

    try:
        audit_file.parent.mkdir(parents=True, exist_ok=True)
        with open(audit_file, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(audit_line)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
    except OSError as exc:
        # Roll back ledger atomically when audit log append fails.
        try:
            if existed_before and old_bytes is not None:
                _atomic_write_bytes(ledger_file, old_bytes)
            elif not existed_before and ledger_file.exists():
                ledger_file.unlink()
        except OSError:
            pass
        _sys.stderr.write(f"{err_prefix}: audit_log_write_failed ({exc})\n")
        return 2
    return 0


def cmd_record_exception(args) -> int:
    err_prefix = "RECORD_EXCEPTION_ERROR"
    if not _sys.stdin.isatty():
        _sys.stderr.write(f"{err_prefix}: interactive_tty_required\n")
        return 2

    kind = str(args.kind or "").strip()
    if kind not in VALID_EXCEPTION_KINDS:
        _sys.stderr.write(f"{err_prefix}: invalid_kind\n")
        return 2

    reason_clean, reason_err = _validate_reason_text(args.reason)
    if reason_err is not None or reason_clean is None:
        _sys.stderr.write(f"{err_prefix}: {reason_err}\n")
        return 2

    raw_stats = list(args.stat or [])
    cleaned_stats: list[str] = []
    if kind == "user_stat":
        if not raw_stats:
            _sys.stderr.write(f"{err_prefix}: missing_stat_for_user_stat\n")
            return 2
        for item in raw_stats:
            st_clean, st_err = _validate_stat_expr(item)
            if st_err is not None or st_clean is None:
                _sys.stderr.write(f"{err_prefix}: {st_err}\n")
                return 2
            cleaned_stats.append(st_clean)
    elif raw_stats:
        _sys.stderr.write(f"{err_prefix}: stat_only_allowed_for_user_stat\n")
        return 2

    root = Path(args.project_root)
    uid = str(args.unit_id or "").strip()
    unit, unit_err = _find_comment_unit_strict(root, uid)
    if unit_err is not None or unit is None:
        print("RECORD_EXCEPTION: FAIL")
        _sys.stderr.write(f"{err_prefix}: {unit_err}\n")
        return 1

    ledger, ledger_err = load_user_confirmations(root)
    if ledger_err is not None:
        print("RECORD_EXCEPTION: FAIL")
        _sys.stderr.write(f"{err_prefix}: {ledger_err}\n")
        return 1

    fp = compute_unit_content_sha256(unit)

    # Precompute merged stats for user_stat so limit violations abort before prompt.
    merged_stats: list[str] = []
    if kind == "user_stat":
        existing_records = ledger.get("records") if isinstance(ledger.get("records"), dict) else {}
        existing_u = existing_records.get(uid) if isinstance(existing_records.get(uid), dict) else {}
        existing_entry = existing_u.get("user_stat") if isinstance(existing_u.get("user_stat"), dict) else {}
        base_stats: list[str] = []
        if (
            not args.replace
            and existing_entry.get("content_sha256") == fp
            and isinstance(existing_entry.get("stats"), list)
        ):
            base_stats = [s.strip() for s in existing_entry["stats"] if isinstance(s, str) and s.strip()]
        seen_norm: set[str] = set()
        for expr in base_stats + cleaned_stats:
            key = normalize_text(expr)
            if key and key not in seen_norm:
                seen_norm.add(key)
                merged_stats.append(expr)
        if len(merged_stats) > 20:
            _sys.stderr.write(f"{err_prefix}: too_many_stats (max 20 per unit)\n")
            return 2

    expected_phrase = f"CONFIRM {uid} {kind}"
    print(f"Unit: {uid}")
    print(f"Kind: {kind}")
    print(f"Content Fingerprint: {fp}")
    print(f"Reason: {reason_clean}")
    if kind == "user_stat":
        print(f"Stats: {'; '.join(merged_stats)}")
    print(f"Type exact phrase to confirm: {expected_phrase}")
    _sys.stdout.flush()

    try:
        entered = _sys.stdin.readline()
    except OSError as exc:
        _sys.stderr.write(f"{err_prefix}: user_aborted ({exc})\n")
        return 2
    if not entered or entered.strip() != expected_phrase:
        _sys.stderr.write(f"{err_prefix}: user_aborted\n")
        return 2

    try:
        with _lock(root):
            latest_ledger, latest_err = load_user_confirmations(root)
            if latest_err is not None:
                print("RECORD_EXCEPTION: FAIL")
                _sys.stderr.write(f"{err_prefix}: {latest_err}\n")
                return 1
            now_iso = datetime.now(timezone.utc).isoformat()
            new_ledger = dict(latest_ledger) if isinstance(latest_ledger, dict) else {}
            new_ledger["schema_version"] = 1
            new_ledger["updated_at"] = now_iso
            records = dict(new_ledger.get("records")) if isinstance(new_ledger.get("records"), dict) else {}
            u_rec = dict(records.get(uid)) if isinstance(records.get(uid), dict) else {}

            entry: dict[str, object] = {
                "content_sha256": fp,
                "reason": reason_clean,
                "confirmed_at": now_iso,
            }
            if kind == "user_stat":
                # Re-merge against latest ledger under lock.
                old_entry = u_rec.get("user_stat") if isinstance(u_rec.get("user_stat"), dict) else {}
                base_locked: list[str] = []
                if (
                    not args.replace
                    and old_entry.get("content_sha256") == fp
                    and isinstance(old_entry.get("stats"), list)
                ):
                    base_locked = [s.strip() for s in old_entry["stats"] if isinstance(s, str) and s.strip()]
                merged_locked: list[str] = []
                seen_locked: set[str] = set()
                for expr in base_locked + cleaned_stats:
                    key = normalize_text(expr)
                    if key and key not in seen_locked:
                        seen_locked.add(key)
                        merged_locked.append(expr)
                if len(merged_locked) > 20:
                    _sys.stderr.write(f"{err_prefix}: too_many_stats (max 20 per unit)\n")
                    return 2
                entry["stats"] = merged_locked
                stats_col = ";".join(merged_locked)
            else:
                stats_col = "-"

            u_rec[kind] = entry
            records[uid] = u_rec
            new_ledger["records"] = records

            audit_line = (
                f"{now_iso}\taction=record\tunit={uid}\tkind={kind}\t"
                f"content_sha256={fp}\treason={reason_clean}\tstats={stats_col}\n"
            )
            rc = _write_ledger_and_audit(root, new_ledger, audit_line, err_prefix)
            if rc != 0:
                return rc
    except OSError as exc:
        _sys.stderr.write(f"{err_prefix}: write_failed ({exc})\n")
        return 2

    print("RECORD_EXCEPTION: PASS")
    print(f"- unit: {uid}")
    print(f"- kind: {kind}")
    print(f"- content_sha256: {fp}")
    print(f"- ledger: {_ledger_path(root)}")
    return 0


def cmd_revoke_exception(args) -> int:
    err_prefix = "REVOKE_EXCEPTION_ERROR"
    if not _sys.stdin.isatty():
        _sys.stderr.write(f"{err_prefix}: interactive_tty_required\n")
        return 2

    kind = str(args.kind or "").strip()
    if kind not in VALID_EXCEPTION_KINDS:
        _sys.stderr.write(f"{err_prefix}: invalid_kind\n")
        return 2

    reason_clean, reason_err = _validate_reason_text(args.reason)
    if reason_err is not None or reason_clean is None:
        _sys.stderr.write(f"{err_prefix}: {reason_err}\n")
        return 2

    root = Path(args.project_root)
    uid = str(args.unit_id or "").strip()
    ledger, ledger_err = load_user_confirmations(root)
    if ledger_err is not None:
        print("REVOKE_EXCEPTION: FAIL")
        _sys.stderr.write(f"{err_prefix}: {ledger_err}\n")
        return 1

    records_pre = ledger.get("records") if isinstance(ledger.get("records"), dict) else {}
    u_rec_pre = records_pre.get(uid) if isinstance(records_pre.get(uid), dict) else {}
    if kind not in u_rec_pre:
        print("REVOKE_EXCEPTION: FAIL")
        _sys.stderr.write(f"{err_prefix}: record_not_found ({uid}, {kind})\n")
        return 1

    expected_phrase = f"REVOKE {uid} {kind}"
    print(f"Unit: {uid}")
    print(f"Kind: {kind}")
    print(f"Revoke Reason: {reason_clean}")
    print(f"Type exact phrase to revoke: {expected_phrase}")
    _sys.stdout.flush()

    try:
        entered = _sys.stdin.readline()
    except OSError as exc:
        _sys.stderr.write(f"{err_prefix}: user_aborted ({exc})\n")
        return 2
    if not entered or entered.strip() != expected_phrase:
        _sys.stderr.write(f"{err_prefix}: user_aborted\n")
        return 2

    try:
        with _lock(root):
            latest_ledger, latest_err = load_user_confirmations(root)
            if latest_err is not None:
                print("REVOKE_EXCEPTION: FAIL")
                _sys.stderr.write(f"{err_prefix}: {latest_err}\n")
                return 1
            records = dict(latest_ledger.get("records")) if isinstance(latest_ledger.get("records"), dict) else {}
            u_rec = dict(records.get(uid)) if isinstance(records.get(uid), dict) else {}
            if kind not in u_rec:
                print("REVOKE_EXCEPTION: FAIL")
                _sys.stderr.write(f"{err_prefix}: record_not_found ({uid}, {kind})\n")
                return 1
            old_entry = u_rec.pop(kind)
            old_fp = old_entry.get("content_sha256", "-") if isinstance(old_entry, dict) else "-"
            if u_rec:
                records[uid] = u_rec
            else:
                records.pop(uid, None)
            now_iso = datetime.now(timezone.utc).isoformat()
            new_ledger = dict(latest_ledger)
            new_ledger["schema_version"] = 1
            new_ledger["updated_at"] = now_iso
            new_ledger["records"] = records

            audit_line = (
                f"{now_iso}\taction=revoke\tunit={uid}\tkind={kind}\t"
                f"content_sha256={old_fp}\treason={reason_clean}\tstats=-\n"
            )
            rc = _write_ledger_and_audit(root, new_ledger, audit_line, err_prefix)
            if rc != 0:
                return rc
    except OSError as exc:
        _sys.stderr.write(f"{err_prefix}: write_failed ({exc})\n")
        return 2

    print("REVOKE_EXCEPTION: PASS")
    print(f"- unit: {uid}")
    print(f"- kind: {kind}")
    print(f"- ledger: {_ledger_path(root)}")
    return 0


def cmd_aggregate_edit_plan(args) -> int:
    """Back-fill manuscript_edit_plan.md [PENDING Step 7] placeholders from unit JSONs."""
    root = Path(args.project_root)
    plan_path = root / "manuscript_edit_plan.md"

    ledger, ledger_err = load_user_confirmations(root)
    if ledger_err is not None:
        print("AGGREGATE_EDIT_PLAN: FAIL")
        _sys.stderr.write(f"ERROR: {ledger_err}\n")
        return 1

    if not plan_path.exists() or not plan_path.is_file():
        print("AGGREGATE_EDIT_PLAN: FAIL")
        _sys.stderr.write(f"ERROR: manuscript_edit_plan.md not found: {plan_path}\n")
        return 1

    # Load all non-email comment units with their paths so valid cross_ref targets can be resolved.
    comment_entries: list[tuple[Path, dict]] = []
    for fp in _unit_files(root):
        u = _read_json(fp, {})
        if not isinstance(u, dict):
            continue
        uid = u.get("unit_id")
        if not uid:
            continue
        if u.get("section") == "email":
            continue
        comment_entries.append((fp, u))

    if not comment_entries:
        print("AGGREGATE_EDIT_PLAN: FAIL")
        print("- no unit JSON files found under units/")
        return 1

    comment_units = [u for _, u in comment_entries]
    valid_unit_ids: set[str] = set()
    for fp, u in comment_entries:
        if fp.stem:
            valid_unit_ids.add(fp.stem)
        raw_uid = u.get("unit_id")
        if isinstance(raw_uid, str) and raw_uid.strip():
            valid_unit_ids.add(raw_uid.strip())

    try:
        lines = plan_path.read_text(encoding="utf-8").splitlines(keepends=True)
    except OSError as exc:
        print("AGGREGATE_EDIT_PLAN: FAIL")
        _sys.stderr.write(f"ERROR: failed to read manuscript_edit_plan.md: {exc}\n")
        return 1

    filled: list[str] = []
    pending: list[str] = []
    skipped_no_change: list[str] = []

    for fp, unit in sorted(comment_entries, key=lambda item: str(item[1].get("unit_id", ""))):
        uid = str(unit.get("unit_id", ""))
        content = unit.get("content") if isinstance(unit.get("content"), dict) else {}
        revised = content.get("revised_excerpt_en", "")
        if not isinstance(revised, str):
            revised = ""
        revised_zh = content.get("revised_excerpt_zh", "")
        if not isinstance(revised_zh, str):
            revised_zh = ""

        _, xref_status = resolve_cross_ref_target(
            unit,
            comment_units,
            valid_unit_ids=valid_unit_ids,
            self_aliases={fp.stem},
            require_atomic_location=False,
            require_modification_landing=False,
            ledger=ledger,
        )
        valid_xref = xref_status == "ok"
        confirmed_deferred = has_valid_user_confirmation(unit, "deferred", ledger=ledger)
        pure_rebuttal_nc = is_pure_rebuttal_no_change(content)
        is_no_change_row = False

        # 1. Valid cross_ref unit with empty/no-change revised excerpt -> exempt from pending
        if (
            valid_xref
            and not _is_explicit_ai_placeholder(revised)
            and (_is_placeholder(revised, allow_not_provided=confirmed_deferred) or _is_no_change(revised))
        ):
            ref_label = _extract_cross_ref_label(content)
            replacement = f"无改动（见呼应条目 {ref_label}）" if ref_label else "无改动（呼应条目）"
            is_no_change_row = True
        # 2. Pure rebuttal / no-change words (full NO_CHANGE_WORDS) -> normalized to "无改动"
        elif pure_rebuttal_nc or _is_no_change(revised):
            replacement = "无改动"
            is_no_change_row = True
        # 3. Ledger-confirmed deferred unit ("Not provided by user" or empty, non-AI-placeholder) -> explicit mark
        elif (
            confirmed_deferred
            and not _is_explicit_ai_placeholder(revised)
            and (not revised.strip() or normalize_text(revised) == "not provided by user")
        ):
            exc_info = get_valid_unit_exceptions(unit, ledger=ledger).get("deferred", {})
            reason_txt = str(exc_info.get("reason", "")).strip().replace("|", r"\|")
            replacement = f"Not provided by user [DEFERRED, 用户已确认待补, 理由: {reason_txt}]"
        # 4. Unfilled placeholder -> still PENDING
        elif _is_placeholder(revised, allow_not_provided=False):
            pending.append(uid)
            continue
        # 5. Concrete revised text
        else:
            if (
                revised_zh
                and not _is_no_change(revised_zh)
                and not _is_placeholder(revised_zh, allow_not_provided=confirmed_deferred)
            ):
                replacement = f"{revised} ／ {revised_zh}"
            else:
                replacement = revised

        replaced_on_this_uid = 0
        for i, line in enumerate(lines):
            if uid in line and _PLACEHOLDER in line:
                lines[i] = line.replace(_PLACEHOLDER, replacement, 1)
                replaced_on_this_uid += 1

        if replaced_on_this_uid:
            if is_no_change_row:
                skipped_no_change.append(uid)
            else:
                filled.append(uid)

    try:
        _atomic_write_text(plan_path, "".join(lines))
    except OSError as exc:
        print("AGGREGATE_EDIT_PLAN: FAIL")
        _sys.stderr.write(f"ERROR: failed to write manuscript_edit_plan.md: {exc}\n")
        return 1

    # Summary
    status = "PASS" if not pending else "WARN"
    print(f"AGGREGATE_EDIT_PLAN: {status}")
    print(f"- filled: {len(filled)}")
    if filled:
        for uid in filled:
            print(f"  ✓ {uid}")
    print(f"- no-change (无改动): {len(skipped_no_change)}")
    if skipped_no_change:
        for uid in skipped_no_change:
            print(f"  - {uid}")
    print(f"- still PENDING: {len(pending)}")
    if pending:
        print("  WARNING: the following units have no revised_excerpt_en yet:")
        for uid in pending:
            print(f"  ✗ {uid}")
        print("  -> Fill revised_excerpt_en in these unit JSONs, then re-run aggregate-edit-plan.")
        return 2

    return 0


def cmd_show(args) -> int:
    root = Path(args.project_root)
    state = _load_state(root)
    if args.unit_id:
        unit = state.get("units", {}).get(args.unit_id)
        if unit is None:
            print("STATE_SHOW: FAIL")
            print(f"- unknown unit_id: {args.unit_id}")
            return 1
        print(json.dumps({args.unit_id: unit}, ensure_ascii=False, indent=2))
        return 0
    print(json.dumps(state, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="State manager for reviewer-response atomic project")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init")
    p_init.add_argument("--project-root", required=True)
    p_init.set_defaults(func=cmd_init)

    p_sync = sub.add_parser("sync")
    p_sync.add_argument("--project-root", required=True)
    p_sync.add_argument("--pipeline-status", default="")
    p_sync.set_defaults(func=cmd_sync)

    p_set = sub.add_parser("set")
    p_set.add_argument("--project-root", required=True)
    p_set.add_argument("--unit-id", required=True)
    p_set.add_argument("--state", required=True)
    p_set.add_argument("--note", default="")
    p_set.set_defaults(func=cmd_set)

    p_show = sub.add_parser("show")
    p_show.add_argument("--project-root", required=True)
    p_show.add_argument("--unit-id", default="")
    p_show.set_defaults(func=cmd_show)

    p_snap = sub.add_parser("snapshot")
    p_snap.add_argument("--project-root", required=True)
    p_snap.set_defaults(func=cmd_snapshot)

    p_roll = sub.add_parser("rollback")
    p_roll.add_argument("--project-root", required=True)
    p_roll.add_argument("--snapshot", default="", help="Snapshot dir name or path; default = most recent")
    p_roll.set_defaults(func=cmd_rollback)

    p_agg = sub.add_parser("aggregate-edit-plan")
    p_agg.add_argument("--project-root", required=True)
    p_agg.set_defaults(func=cmd_aggregate_edit_plan)

    p_rec = sub.add_parser("record-exception")
    p_rec.add_argument("--project-root", required=True)
    p_rec.add_argument("--unit-id", required=True)
    p_rec.add_argument("--kind", required=True, choices=["deferred", "manual", "user_stat"])
    p_rec.add_argument("--reason", required=True)
    p_rec.add_argument("--stat", action="append", default=[])
    p_rec.add_argument("--replace", action="store_true")
    p_rec.set_defaults(func=cmd_record_exception)

    p_rev = sub.add_parser("revoke-exception")
    p_rev.add_argument("--project-root", required=True)
    p_rev.add_argument("--unit-id", required=True)
    p_rev.add_argument("--kind", required=True, choices=["deferred", "manual", "user_stat"])
    p_rev.add_argument("--reason", required=True)
    p_rev.set_defaults(func=cmd_revoke_exception)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
