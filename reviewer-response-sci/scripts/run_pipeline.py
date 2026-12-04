#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from rebuttal_rules import configure_utf8_stdio  # noqa: E402

try:
    import fcntl
except Exception:  # pragma: no cover
    fcntl = None


def run(cmd: list[str]) -> tuple[int, float]:
    t0 = time.time()
    print("RUN:", " ".join(cmd))
    p = subprocess.run(cmd)
    dt = time.time() - t0
    return p.returncode, dt


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _input_sha256_or_sentinel(path_str: str) -> str:
    """签名阶段绝不 traceback：缺失/不可读输入用稳定 sentinel，
    结构化报错交给 preflight。"""
    if not path_str:
        return "absent:v1"
    path = Path(path_str)
    try:
        if not path.is_file():
            return "missing:v1" if not path.exists() else "unreadable:v1"
        return _sha256_file(path)
    except OSError:
        return "unreadable:v1"


# Two-tier resume signature v3:
# Tier 1 (build_signature): inputs + 5 build/core contract files.
# Tier 2 (downstream_signature): build_signature + downstream CLI switches +
#   units/*.json content digests + project metadata digests + 11 downstream files.
_BUILD_CONTRACT_FILES = (
    "scripts/preflight.py",
    "scripts/build_full_package.py",
    "scripts/strict_gate.py",
    "scripts/render_from_atomic_json.py",
    "references/atomic-unit-schema.json",
)
_DOWNSTREAM_CONTRACT_FILES = (
    "scripts/rebuttal_rules.py",
    "scripts/final_content_gate.py",
    "scripts/consistency_check.py",
    "scripts/final_consistency_report.py",
    "scripts/html_format_check.py",
    "scripts/risk_check.py",
    "scripts/citation_guard.py",
    "scripts/citation_ref_tracker.py",
    "scripts/state_manager.py",
    "scripts/render_docx.py",
    "references/consistency-rules.json",
)
_UPSTREAM_STEPS = {"preflight", "build"}


def _files_contract_sha256(rel_paths: tuple[str, ...]) -> str:
    skill_root = Path(__file__).resolve().parent.parent
    digest = hashlib.sha256()
    for rel in rel_paths:
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        try:
            digest.update((skill_root / rel).read_bytes())
        except OSError:
            digest.update(b"missing:v1")
        digest.update(b"\0")
    return digest.hexdigest()


def _units_dir_sha256(project_root: Path) -> str:
    units_dir = project_root / "units"
    digest = hashlib.sha256()
    if not units_dir.exists() or not units_dir.is_dir():
        return "missing:v1"
    try:
        files = sorted(units_dir.glob("*.json"))
    except OSError:
        return "unreadable:v1"
    for fp in files:
        digest.update(fp.name.encode("utf-8"))
        digest.update(b"\0")
        try:
            digest.update(fp.read_bytes())
        except OSError:
            digest.update(b"unreadable:v1")
        digest.update(b"\0")
    return digest.hexdigest()


def _build_signature(args: argparse.Namespace) -> str:
    payload = {
        "signature_version": 3,
        "comments": str(Path(args.comments).resolve()),
        "manuscript": str(Path(args.manuscript).resolve()),
        "si": str(Path(args.si).resolve()) if args.si else "",
        "project_root": str(Path(args.project_root).resolve()),
        "output_html": str(Path(args.output_html).resolve()),
        "title": args.title,
        "force_shared": bool(args.force_shared),
        "input_sha256": {
            "comments": _input_sha256_or_sentinel(args.comments),
            "manuscript": _input_sha256_or_sentinel(args.manuscript),
            "si": _input_sha256_or_sentinel(args.si) if args.si else "absent:v1",
        },
        "build_contract_sha256": _files_contract_sha256(_BUILD_CONTRACT_FILES),
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _downstream_signature(args: argparse.Namespace, build_sig: str) -> str:
    project_root = Path(args.project_root)
    payload = {
        "signature_version": 3,
        "build_signature": build_sig,
        "require_links": bool(args.require_links),
        "allow_placeholder": bool(args.allow_placeholder),
        "fail_on_conflict": bool(args.fail_on_conflict),
        "fail_on_gap": bool(args.fail_on_gap),
        "output_docx": str(Path(args.output_docx).resolve()) if args.output_docx else "",
        "internal_draft": bool(args.internal_draft),
        "allow_deferred": bool(args.allow_deferred),
        "downstream_contract_sha256": _files_contract_sha256(_DOWNSTREAM_CONTRACT_FILES),
        "units_sha256": _units_dir_sha256(project_root),
        "project_files_sha256": {
            "index.json": _input_sha256_or_sentinel(str(project_root / "index.json")),
            "citation_registry.json": _input_sha256_or_sentinel(str(project_root / "citation_registry.json")),
            "logs/user_confirmations.json": _input_sha256_or_sentinel(
                str(project_root / "logs" / "user_confirmations.json")
            ),
        },
    }
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


@contextmanager
def _pipeline_lock(project_root: Path):
    lock_path = project_root / "logs" / ".pipeline.lock"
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


def _load_checkpoint(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"WARNING: corrupt pipeline checkpoint ignored ({path}): {exc}\n")
        return {}
    if not isinstance(data, dict):
        sys.stderr.write(f"WARNING: non-object pipeline checkpoint ignored ({path})\n")
        return {}
    return data


def _save_checkpoint(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{os.getpid()}.tmp"
    try:
        tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp_path, path)
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        raise


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="One-shot pipeline: preflight + build + gates + report + html gate")
    parser.add_argument("--comments", required=True)
    parser.add_argument("--manuscript", required=True)
    parser.add_argument("--si", default="")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--output-html", required=True)
    parser.add_argument("--output-docx", default="", help="Optional formal Word response letter output path")
    parser.add_argument("--internal-draft", action="store_true", help="Pass --internal-draft to render_docx when --output-docx is specified")
    parser.add_argument("--allow-deferred", action="store_true", help="Pass --allow-deferred to render_docx (requires --internal-draft and --output-docx)")
    parser.add_argument("--title", default="Reviewer Response Full Package")
    parser.add_argument("--require-links", action="store_true")
    parser.add_argument("--allow-placeholder", action="store_true", help="Allow placeholder revised text in strict gate")
    parser.add_argument("--fail-on-conflict", action="store_true", help="Fail pipeline if consistency conflicts found")
    parser.add_argument("--fail-on-gap", action="store_true", help="Fail pipeline if final consistency report has gaps")
    parser.add_argument("--resume", action="store_true", help="Resume from last successful checkpoint if signature matches")
    parser.add_argument("--force-shared", action="store_true", help="Allow running on a PROJECT_ROOT owned by another skill (skip ownership conflict check)")
    args = parser.parse_args()

    if args.allow_deferred and not (args.internal_draft and args.output_docx):
        sys.stderr.write("ERROR: --allow-deferred requires both --internal-draft and --output-docx\n")
        return 2

    script_dir = Path(__file__).resolve().parent
    project_root = Path(args.project_root)

    preflight = script_dir / "preflight.py"
    build = script_dir / "build_full_package.py"
    gate = script_dir / "strict_gate.py"
    consistency = script_dir / "consistency_check.py"
    final_report = script_dir / "final_consistency_report.py"
    html_gate = script_dir / "html_format_check.py"
    final_content_gate = script_dir / "final_content_gate.py"
    risk_check = script_dir / "risk_check.py"
    citation_guard = script_dir / "citation_guard.py"
    citation_tracker = script_dir / "citation_ref_tracker.py"
    state_mgr = script_dir / "state_manager.py"
    render_html_script = script_dir / "render_from_atomic_json.py"

    preflight_cmd = [sys.executable, str(preflight), "--comments", args.comments, "--manuscript", args.manuscript, "--project-root", args.project_root, "--output-html", args.output_html]
    if args.si:
        preflight_cmd.extend(["--si", args.si])
    if args.force_shared:
        preflight_cmd.append("--force-shared")

    build_cmd = [sys.executable, str(build), "--comments", args.comments, "--manuscript", args.manuscript, "--project-root", args.project_root, "--output-html", args.output_html, "--title", args.title]
    if args.si:
        build_cmd.extend(["--si", args.si])

    gate_cmd = [sys.executable, str(gate), "--project-root", args.project_root]
    if args.require_links:
        gate_cmd.append("--require-links")
    if args.allow_placeholder:
        gate_cmd.append("--allow-placeholder")

    consistency_cmd = [sys.executable, str(consistency), "--project-root", args.project_root]
    if args.fail_on_conflict:
        consistency_cmd.append("--fail-on-conflict")

    report_cmd = [sys.executable, str(final_report), "--project-root", args.project_root]
    if args.fail_on_gap:
        report_cmd.append("--fail-on-gap")

    final_content_cmd = [sys.executable, str(final_content_gate), "--project-root", args.project_root]
    if args.allow_placeholder:
        final_content_cmd.append("--allow-placeholder")

    html_cmd = [sys.executable, str(html_gate), args.output_html]
    render_html_cmd = [sys.executable, str(render_html_script), "--project-root", args.project_root, "--output-html", args.output_html, "--title", args.title]
    risk_cmd = [sys.executable, str(risk_check), "--project-root", args.project_root]
    citation_guard_cmd = [sys.executable, str(citation_guard), "--project-root", args.project_root]
    citation_tracker_cmd = [sys.executable, str(citation_tracker), "--project-root", args.project_root]
    state_sync_cmd = [sys.executable, str(state_mgr), "sync", "--project-root", args.project_root, "--pipeline-status", "pass"]

    # Steps marked as always_run are never skipped by --resume (re-run every time).
    # render_html must always run so the HTML reflects the latest filled units.
    ALWAYS_RUN_STEPS = {"render_html"}

    steps = [
        ("preflight", preflight_cmd),
        ("build", build_cmd),
        ("strict_gate", gate_cmd),
        ("final_content_gate", final_content_cmd),
        ("consistency", consistency_cmd),
        ("final_report", report_cmd),
        # Always re-render HTML from the current units JSON before gate validation.
        # This ensures filled units are reflected even when --resume skips build.
        ("render_html", render_html_cmd),
        ("html_gate", html_cmd),
        ("risk_check", risk_cmd),
        ("citation_guard", citation_guard_cmd),
        ("citation_ref_tracker", citation_tracker_cmd),
        ("state_sync", state_sync_cmd),
    ]

    if args.output_docx:
        render_docx_script = script_dir / "render_docx.py"
        render_docx_cmd = [
            sys.executable,
            str(render_docx_script),
            "--project-root",
            args.project_root,
            "--output-docx",
            args.output_docx,
            "--title",
            args.title,
        ]
        if args.internal_draft:
            render_docx_cmd.append("--internal-draft")
        if args.allow_deferred:
            render_docx_cmd.append("--allow-deferred")
        if args.allow_placeholder and args.internal_draft:
            render_docx_cmd.append("--allow-undrafted-email")
            render_docx_cmd.append("--allow-placeholder")
        elif args.allow_placeholder:
            render_docx_cmd.append("--allow-placeholder")
        ALWAYS_RUN_STEPS.add("render_docx")
        steps.append(("render_docx", render_docx_cmd))

    tx_dir = project_root / "logs" / "transactions"
    ckpt_path = project_root / "logs" / "checkpoints" / "pipeline_checkpoint.json"

    try:
        with _pipeline_lock(project_root):
            build_sig = _build_signature(args)
            downstream_sig = _downstream_signature(args, build_sig)

            expected_raw = {}
            for label, value in (("comments", args.comments), ("manuscript", args.manuscript), ("si", args.si)):
                if not value:
                    continue
                digest = _input_sha256_or_sentinel(value)
                if ":" not in digest:
                    expected_raw[label] = digest
            if expected_raw:
                build_cmd.extend(["--expected-raw-sha256-json", json.dumps(expected_raw, ensure_ascii=False)])

            checkpoint = _load_checkpoint(ckpt_path)
            completed: set[str] = set()
            if args.resume and checkpoint.get("build_signature") == build_sig:
                prev_completed = set(checkpoint.get("completed_steps", []))
                if checkpoint.get("downstream_signature") == downstream_sig:
                    completed = prev_completed
                else:
                    completed = prev_completed & _UPSTREAM_STEPS

            tx_steps: list[dict] = []

            checkpoint_state = {
                "signature_version": 3,
                "signature": downstream_sig,
                "build_signature": build_sig,
                "downstream_signature": downstream_sig,
                "updated_at": datetime.now(timezone.utc).isoformat(),
                "completed_steps": sorted(completed),
                "steps": tx_steps,
            }
            _save_checkpoint(ckpt_path, checkpoint_state)

            pipeline_status = "pass"
            failed_step = ""
            failed_code = 0

            for step, cmd in steps:
                if step in completed and step not in ALWAYS_RUN_STEPS:
                    print(f"SKIP (resume): {step}")
                    tx_steps.append(
                        {
                            "step": step,
                            "cmd": cmd,
                            "duration_sec": 0.0,
                            "status": "skipped",
                            "return_code": 0,
                        }
                    )
                    continue
                rc, dt = run(cmd)
                status = "pass" if rc == 0 else "fail"
                tx_steps.append(
                    {
                        "step": step,
                        "cmd": cmd,
                        "duration_sec": round(dt, 3),
                        "status": status,
                        "return_code": rc,
                    }
                )
                if rc != 0:
                    pipeline_status = "fail"
                    failed_step = step
                    failed_code = rc
                    checkpoint_state = {
                        "signature_version": 3,
                        "signature": downstream_sig,
                        "build_signature": build_sig,
                        "downstream_signature": downstream_sig,
                        "updated_at": datetime.now(timezone.utc).isoformat(),
                        "completed_steps": sorted(completed),
                        "steps": tx_steps,
                        "pipeline_status": pipeline_status,
                        "failed_step": failed_step,
                        "failed_code": failed_code,
                    }
                    _save_checkpoint(ckpt_path, checkpoint_state)
                    break
                completed.add(step)
                if step == "build":
                    downstream_sig = _downstream_signature(args, build_sig)
                checkpoint_state = {
                    "signature_version": 3,
                    "signature": downstream_sig,
                    "build_signature": build_sig,
                    "downstream_signature": downstream_sig,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "completed_steps": sorted(completed),
                    "steps": tx_steps,
                    "pipeline_status": pipeline_status,
                }
                _save_checkpoint(ckpt_path, checkpoint_state)

            tx_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
            tx_file = tx_dir / f"tx_{ts}.json"
            tx_payload = {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "project_root": str(project_root.resolve()),
                "output_html": str(Path(args.output_html).resolve()),
                "output_docx": str(Path(args.output_docx).resolve()) if args.output_docx else "",
                "internal_draft": bool(args.internal_draft),
                "allow_deferred": bool(args.allow_deferred),
                "title": args.title,
                "require_links": args.require_links,
                "allow_placeholder": args.allow_placeholder,
                "fail_on_conflict": args.fail_on_conflict,
                "fail_on_gap": args.fail_on_gap,
                "resume": args.resume,
                "build_signature": build_sig,
                "downstream_signature": downstream_sig,
                "pipeline_status": pipeline_status,
                "failed_step": failed_step,
                "failed_code": failed_code,
                "steps": tx_steps,
            }
            tx_file.write_text(json.dumps(tx_payload, ensure_ascii=False, indent=2), encoding="utf-8")
            print("TRANSACTION_LOG:", tx_file)

            tracked_files = [
                script_dir / "build_full_package.py",
                script_dir / "strict_gate.py",
                script_dir / "html_format_check.py",
                script_dir / "render_from_atomic_json.py",
                script_dir.parent / "SKILL.md",
                project_root / "index.json",
                project_root / "project_state.json",
                Path(args.output_html),
            ]
            snapshot = {
                "generated_at_utc": datetime.now(timezone.utc).isoformat(),
                "project_root": str(project_root.resolve()),
                "output_html": str(Path(args.output_html).resolve()),
                "inputs": {
                    "comments": str(Path(args.comments).resolve()),
                    "manuscript": str(Path(args.manuscript).resolve()),
                    "si": str(Path(args.si).resolve()) if args.si else "",
                },
                "files": [],
            }
            for p in tracked_files:
                if p.exists():
                    snapshot["files"].append(
                        {
                            "path": str(p.resolve()),
                            "sha256": _sha256_file(p),
                            "size": p.stat().st_size,
                        }
                    )
                else:
                    snapshot["files"].append({"path": str(p.resolve()), "missing": True})

            snapshot_path = project_root / "logs" / "version_snapshot.json"
            snapshot_path.parent.mkdir(parents=True, exist_ok=True)
            snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
            print("VERSION_SNAPSHOT:", snapshot_path)
    except OSError as exc:
        sys.stderr.write(f"PIPELINE_ERROR: write_failed ({exc})\n")
        return 2

    if pipeline_status == "pass":
        print("PIPELINE: PASS")
        return 0
    print(f"PIPELINE: FAIL (step={failed_step}, code={failed_code})")
    return failed_code or 1


if __name__ == "__main__":
    raise SystemExit(main())
