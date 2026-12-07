#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""审稿报告交付封口脚本（reviewer-simulator Stage 5）。

用途：
  分离审稿报告草稿与正式交付路径，不修改共享 delegate_review.py。
  1. pack-dod：清理工作目录旧 .review_return_report-dod.json，计算草稿与清单哈希，
     调用 delegate_review.py pack 输出盲检任务包，并原子写出 .report_dod_meta.json。
  2. deliver：核验元数据、返回文件路径绑定与时间戳、草稿指纹一致性，
     依次执行 validate_report_html.py、scan_report_humanize.py 与 delegate_review.py verify。
     三道硬门禁全通过后以二进制原子写出正式交付 HTML。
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
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

SCHEMA_VERSION = "1.0"
GATE_NAME = "report-dod"
DEFAULT_RETURN_FILENAME = ".review_return_report-dod.json"
DEFAULT_META_FILENAME = ".report_dod_meta.json"
SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_CHECKLIST_PATH = SCRIPT_DIR.parent / "references" / "dod_checklist.json"


def _die_error(message: str) -> None:
    print(f"错误：{message}", file=sys.stderr)
    sys.exit(2)


def _norm_real(path: Path) -> str:
    return os.path.normcase(os.path.realpath(str(path)))


def _same_target(a: Path, b: Path) -> bool:
    if _norm_real(a) == _norm_real(b):
        return True
    try:
        if a.exists() and b.exists():
            return os.path.samefile(a, b)
    except OSError:
        return False
    return False


def _require_file(raw_path: str, label: str) -> Path:
    p = Path(raw_path)
    if not p.exists():
        _die_error(f"{label} 不存在（{p}）")
    if not p.is_file():
        _die_error(f"{label} 不是普通文件（{p}）")
    return p.resolve()


def _check_readable_file(path: Path, label: str) -> None:
    try:
        with path.open("rb") as fh:
            fh.read(1)
    except OSError as exc:
        _die_error(f"无法读取 {label}（{path}），原因如下：{exc}")

def _read_draft_bytes(draft_path: Path) -> tuple[bytes, str]:
    try:
        raw = draft_path.read_bytes()
    except OSError as exc:
        _die_error(f"无法读取草稿文件（{draft_path}），原因如下：{exc}")
    if len(raw) == 0:
        _die_error(f"草稿文件为空（{draft_path}）")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        _die_error(f"草稿文件不是合法 UTF-8 编码（{draft_path}），原因如下：{exc}")
    if not text.strip():
        _die_error(f"草稿文件仅含空白字符（{draft_path}）")
    return raw, hashlib.sha256(raw).hexdigest()


def _load_json_and_sha256(path: Path, label: str) -> tuple[Any, str]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        _die_error(f"无法读取 {label}（{path}），原因如下：{exc}")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        _die_error(f"{label} 不是合法 UTF-8 编码（{path}），原因如下：{exc}")
    try:
        data = json.loads(text)
    except ValueError as exc:
        _die_error(f"{label} JSON 语法损坏（{path}），原因如下：{exc}")
    return data, hashlib.sha256(raw).hexdigest()


def _validate_checklist(path: Path) -> str:
    data, sha = _load_json_and_sha256(path, "--checklist")
    if not isinstance(data, dict):
        _die_error(f"--checklist 顶层必须为 JSON 对象（{path}）")
    gates = data.get("gates")
    if not isinstance(gates, dict) or GATE_NAME not in gates:
        _die_error(f"--checklist 缺少 {GATE_NAME} 门禁定义（{path}）")
    gate_obj = gates[GATE_NAME]
    if not isinstance(gate_obj, dict) or not isinstance(gate_obj.get("items"), list):
        _die_error(f"--checklist 中 {GATE_NAME} 缺少有效 items 列表（{path}）")
    return sha


def _check_dir_writable(dir_path: Path, label: str) -> None:
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(dir_path),
            prefix=".fr_probe_",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
    except OSError as exc:
        _die_error(f"{label} 不可写（{dir_path}），原因如下：{exc}")
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _remove_stale_return(return_path: Path) -> bool:
    if return_path.is_symlink():
        try:
            return_path.unlink()
        except OSError as exc:
            _die_error(f"无法删除旧返回符号链接（{return_path}），原因如下：{exc}")
        return True
    if not return_path.exists():
        return False
    if return_path.is_dir():
        _die_error(f"旧返回路径是目录而非文件，无法清理（{return_path}）")
    try:
        return_path.unlink()
    except OSError as exc:
        _die_error(f"无法删除旧返回文件（{return_path}），原因如下：{exc}")
    return True


def _atomic_write_bytes(path: Path, payload: bytes, label: str) -> None:
    if path.exists() and path.is_dir():
        _die_error(f"{label} 不能指向目录（{path}）")
    tmp_path: Optional[Path] = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(path.parent),
            prefix=f".{path.name}.tmp.",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp_path), str(path))
        tmp_path = None
    except OSError as exc:
        _die_error(f"无法写出 {label}（{path}），原因如下：{exc}")
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

def _pack_dod_recovery_hint(draft_path: Path, workdir: Path) -> str:
    script_path = Path(__file__).resolve()
    return (
        f'请先重新执行 finalize_report.py pack-dod 并派独立盲检子代理写出新返回，恢复命令为 '
        f'python3 "{script_path}" pack-dod --draft "{draft_path}" '
        f'--manuscript <原稿路径> --workdir "{workdir}" '
        f"[--supplementary <SI路径>] [--literature-index <literature_index.json>]"
    )


def _write_meta_with_timestamp(meta_path: Path, meta_payload: dict[str, Any]) -> None:
    tmp_path: Optional[Path] = None
    try:
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        now_ns = time.time_ns()
        meta_payload["pack_finished_at_ns"] = now_ns
        raw = (json.dumps(meta_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(meta_path.parent),
            prefix=f".{meta_path.name}.tmp.",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())

        fs_mtime_ns = tmp_path.stat().st_mtime_ns
        if fs_mtime_ns < now_ns:
            meta_payload["pack_finished_at_ns"] = min(now_ns, fs_mtime_ns)
            raw_aligned = (json.dumps(meta_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            with tmp_path.open("wb") as fh:
                fh.write(raw_aligned)
                fh.flush()
                os.fsync(fh.fileno())

        os.replace(str(tmp_path), str(meta_path))
        tmp_path = None
    except OSError as exc:
        _die_error(f"无法写出元数据文件（{meta_path}），原因如下：{exc}")
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def cmd_pack_dod(args: argparse.Namespace) -> int:
    draft_path = _require_file(args.draft, "--draft")
    manuscript_path = _require_file(args.manuscript, "--manuscript")
    _check_readable_file(manuscript_path, "--manuscript")

    supplementary_path: Optional[Path] = None
    if args.supplementary:
        supplementary_path = _require_file(args.supplementary, "--supplementary")
        _check_readable_file(supplementary_path, "--supplementary")

    literature_path: Optional[Path] = None
    if args.literature_index:
        literature_path = _require_file(args.literature_index, "--literature-index")
        _load_json_and_sha256(literature_path, "--literature-index")

    checklist_raw = args.checklist if args.checklist else str(DEFAULT_CHECKLIST_PATH)
    checklist_path = _require_file(checklist_raw, "--checklist")
    checklist_sha = _validate_checklist(checklist_path)

    draft_bytes, draft_sha = _read_draft_bytes(draft_path)

    workdir = Path(args.workdir)
    if workdir.exists() and not workdir.is_dir():
        _die_error(f"--workdir 指向的不是目录（{workdir}）")
    try:
        workdir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _die_error(f"无法创建 --workdir 目录（{workdir}），原因如下：{exc}")
    workdir = workdir.resolve()
    _check_dir_writable(workdir, "--workdir")

    raw_return_path = workdir / DEFAULT_RETURN_FILENAME
    meta_path = workdir / DEFAULT_META_FILENAME

    delegate_script = SCRIPT_DIR / "delegate_review.py"
    if not delegate_script.is_file():
        _die_error(f"缺少共享脚本 delegate_review.py（{delegate_script}）")

    _remove_stale_return(raw_return_path)

    files_arg = [str(draft_path), str(manuscript_path)]
    if supplementary_path is not None:
        files_arg.append(str(supplementary_path))
    if literature_path is not None:
        files_arg.append(str(literature_path))

    cmd = [
        sys.executable or "python3",
        str(delegate_script),
        "pack",
        "--checklist",
        str(checklist_path),
        "--gate",
        GATE_NAME,
        "--workdir",
        str(workdir),
        "--files",
        *files_arg,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _die_error(f"调用 delegate_review.py pack 失败，原因如下：{exc}")

    if proc.returncode != 0 or not (proc.stdout or "").strip():
        detail = (proc.stderr or proc.stdout or "").strip()
        _die_error(f"delegate_review.py pack 执行失败（退出码 {proc.returncode}），详情如下：{detail}")

    meta_payload = {
        "schema_version": SCHEMA_VERSION,
        "gate": GATE_NAME,
        "draft_file": str(draft_path),
        "draft_sha256": draft_sha,
        "draft_bytes": len(draft_bytes),
        "manuscript_file": str(manuscript_path),
        "checklist_file": str(checklist_path),
        "checklist_sha256": checklist_sha,
        "return_file": str(raw_return_path),
    }
    _write_meta_with_timestamp(meta_path, meta_payload)

    sys.stdout.write(proc.stdout)
    err_out = proc.stderr or ""
    if err_out and not err_out.endswith("\n"):
        err_out += "\n"
    sys.stderr.write(f"{err_out}DRAFT_SHA256={draft_sha}\n")
    return 0

def _run_subprocess(cmd: list[str], label: str) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _die_error(f"执行 {label} 子进程失败，原因如下：{exc}")


def _load_dod_meta(meta_path: Path, draft_path: Path, workdir: Path, checklist_sha: str) -> dict[str, Any]:
    hint = _pack_dod_recovery_hint(draft_path, workdir)
    if not meta_path.exists():
        _die_error(f"缺少交付封口元数据文件（{meta_path}）。{hint}")
    if not meta_path.is_file():
        _die_error(f"元数据路径不是普通文件（{meta_path}）。{hint}")
    try:
        raw = meta_path.read_bytes()
        meta = json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        _die_error(f"元数据文件不可读或 JSON 损坏（{meta_path}），原因如下：{exc}。{hint}")

    required = (
        "schema_version",
        "gate",
        "draft_sha256",
        "checklist_sha256",
        "return_file",
        "pack_finished_at_ns",
        "manuscript_file",
    )
    if not isinstance(meta, dict) or any(k not in meta for k in required):
        _die_error(f"元数据文件缺少必需字段（{meta_path}）。{hint}")
    if meta.get("schema_version") != SCHEMA_VERSION or meta.get("gate") != GATE_NAME:
        _die_error(f"元数据版本或门禁标识不匹配（{meta_path}）。{hint}")
    if not isinstance(meta.get("pack_finished_at_ns"), int) or isinstance(meta.get("pack_finished_at_ns"), bool):
        _die_error(f"元数据 pack_finished_at_ns 字段非法（{meta_path}）。{hint}")
    if not isinstance(meta.get("return_file"), str) or not meta["return_file"].strip():
        _die_error(f"元数据 return_file 字段非法（{meta_path}）。{hint}")
    if not isinstance(meta.get("manuscript_file"), str) or not meta["manuscript_file"].strip():
        _die_error(f"元数据 manuscript_file 字段非法（{meta_path}）。{hint}")
    if meta.get("checklist_sha256") != checklist_sha:
        _die_error(f"当前清单哈希与 pack-dod 记录不一致，请重新打包。{hint}")
    return meta


def _emit_blocked(
    output_path: Path,
    draft_sha: str,
    gates: dict[str, str],
    failed_gates: list[str],
    as_json: bool,
    extra_hint: str = "",
) -> int:
    if as_json:
        payload = {
            "ok": False,
            "output_file": str(output_path),
            "draft_sha256": draft_sha,
            "gates": gates,
            "failed_gates": failed_gates,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    hint_tail = f"。{extra_hint}" if extra_hint else ""
    print(
        f"DELIVERY_BLOCKED: 硬门禁未通过（{', '.join(failed_gates)}），未写出正式报告{hint_tail}",
        file=sys.stderr,
    )
    return 1

def cmd_deliver(args: argparse.Namespace) -> int:
    workdir = Path(args.workdir)
    if not workdir.exists() or not workdir.is_dir():
        _die_error(f"--workdir 目录不存在或不是目录（{workdir}）")
    workdir = workdir.resolve()

    draft_path = _require_file(args.draft, "--draft")
    draft_bytes, actual_draft_sha = _read_draft_bytes(draft_path)

    checklist_raw = args.checklist if args.checklist else str(DEFAULT_CHECKLIST_PATH)
    checklist_path = _require_file(checklist_raw, "--checklist")
    checklist_sha = _validate_checklist(checklist_path)

    return_raw = args.return_file if args.return_file else str(workdir / DEFAULT_RETURN_FILENAME)
    return_path = _require_file(return_raw, "--return" if args.return_file else "默认返回文件")
    return_data, _ = _load_json_and_sha256(return_path, "返回文件")
    if not isinstance(return_data, list):
        _die_error(f"返回文件顶层必须为 JSON 数组（{return_path}）")

    meta_path = workdir / DEFAULT_META_FILENAME
    output_path = Path(args.output).resolve()
    if output_path.exists() and output_path.is_dir():
        _die_error(f"--output 不能指向已存在目录（{output_path}）")

    for label, target in (
        ("--draft", draft_path),
        ("--checklist", checklist_path),
        ("--return", return_path),
        ("元数据文件", meta_path),
    ):
        if _same_target(output_path, target):
            _die_error(f"--output 与 {label} 指向同一路径（{output_path}）")

    meta = _load_dod_meta(meta_path, draft_path, workdir, checklist_sha)
    hint = _pack_dod_recovery_hint(draft_path, workdir)

    if _same_target(output_path, Path(meta["manuscript_file"])):
        _die_error(f"--output 与绑定原稿指向同一路径（{output_path}）")

    if _norm_real(return_path) != _norm_real(Path(meta["return_file"])):
        _die_error(f"--return 路径与 pack-dod 绑定路径不一致（{return_path}）。{hint}")

    try:
        ret_mtime_ns = return_path.stat().st_mtime_ns
    except OSError as exc:
        _die_error(f"无法读取返回文件时间属性（{return_path}），原因如下：{exc}")
    if ret_mtime_ns < meta["pack_finished_at_ns"]:
        _die_error(f"返回文件修改时间早于本次 pack-dod，疑似陈旧产物（{return_path}）。{hint}")

    validate_script = SCRIPT_DIR / "validate_report_html.py"
    humanize_script = SCRIPT_DIR / "scan_report_humanize.py"
    delegate_script = SCRIPT_DIR / "delegate_review.py"
    for name, sp in (
        ("validate_report_html.py", validate_script),
        ("scan_report_humanize.py", humanize_script),
        ("delegate_review.py", delegate_script),
    ):
        if not sp.is_file():
            _die_error(f"缺少门禁脚本 {name}（{sp}）")

    gates: dict[str, str] = {}
    failed_gates: list[str] = []

    if actual_draft_sha != meta.get("draft_sha256"):
        gates["draft_fingerprint"] = "fail"
        failed_gates.append("DRAFT_MODIFIED_AFTER_PACK")
    else:
        gates["draft_fingerprint"] = "pass"

    py = sys.executable or "python3"

    p_val = _run_subprocess([py, str(validate_script), str(draft_path)], "validate_report_html.py")
    if p_val.returncode == 0 and "VALIDATION_OK" in (p_val.stdout or ""):
        gates["validate_report_html"] = "pass"
    elif p_val.returncode == 1 and "VALIDATION_FAILED" in (p_val.stdout or ""):
        gates["validate_report_html"] = "fail"
        failed_gates.append("validate_report_html")
    else:
        detail = (p_val.stderr or p_val.stdout or "").strip()
        _die_error(f"validate_report_html.py 运行异常（退出码 {p_val.returncode}），详情如下：{detail}")

    p_hum = _run_subprocess([py, str(humanize_script), str(draft_path)], "scan_report_humanize.py")
    if p_hum.returncode == 0 and "HUMANIZE_OK" in (p_hum.stdout or ""):
        gates["scan_report_humanize"] = "pass"
    elif p_hum.returncode == 1 and "HUMANIZE_FAILED" in (p_hum.stdout or ""):
        gates["scan_report_humanize"] = "fail"
        failed_gates.append("scan_report_humanize")
    else:
        detail = (p_hum.stderr or p_hum.stdout or "").strip()
        _die_error(f"scan_report_humanize.py 运行异常（退出码 {p_hum.returncode}），详情如下：{detail}")

    p_dod = _run_subprocess(
        [
            py,
            str(delegate_script),
            "verify",
            "--checklist",
            str(checklist_path),
            "--gate",
            GATE_NAME,
            "--return",
            str(return_path),
            "--workdir",
            str(workdir),
        ],
        "delegate_review.py verify",
    )
    if p_dod.returncode == 2:
        detail = (p_dod.stderr or p_dod.stdout or "").strip()
        _die_error(f"delegate_review.py verify 发现结构异常（退出码 2），详情如下：{detail}")
    try:
        dod_data = json.loads(p_dod.stdout or "")
    except ValueError as exc:
        _die_error(f"delegate_review.py verify 输出不是合法 JSON，原因如下：{exc}")
    if not isinstance(dod_data, dict) or not isinstance(dod_data.get("ok"), bool):
        _die_error("delegate_review.py verify 输出缺少合法 ok 布尔字段")

    if p_dod.returncode == 0 and dod_data["ok"] is True:
        gates["report_dod"] = "pass"
    elif p_dod.returncode == 1 and dod_data["ok"] is False:
        gates["report_dod"] = "fail"
        failed_gates.append("report_dod")
    else:
        _die_error(
            f"delegate_review.py verify 返回码与 ok 字段不一致（rc={p_dod.returncode}, ok={dod_data['ok']}）"
        )

    if failed_gates:
        extra = hint if "DRAFT_MODIFIED_AFTER_PACK" in failed_gates else ""
        return _emit_blocked(output_path, actual_draft_sha, gates, failed_gates, args.json, extra)

    try:
        recheck_bytes = draft_path.read_bytes()
    except OSError as exc:
        _die_error(f"落盘前复读草稿文件失败（{draft_path}），原因如下：{exc}")
    if recheck_bytes != draft_bytes:
        gates["draft_fingerprint"] = "fail"
        failed_gates.append("DRAFT_MODIFIED_AFTER_PACK")
        return _emit_blocked(output_path, actual_draft_sha, gates, failed_gates, args.json, hint)

    _atomic_write_bytes(output_path, draft_bytes, "正式报告文件")

    if args.json:
        payload = {
            "ok": True,
            "output_file": str(output_path),
            "draft_sha256": actual_draft_sha,
            "gates": gates,
            "failed_gates": [],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("DELIVERY_OK")
        print(f"- output_file: {output_path}")
        print(f"- draft_sha256: {actual_draft_sha}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="审稿报告交付封口脚本。")
    sub = parser.add_subparsers(dest="command", required=True)

    p_pack = sub.add_parser("pack-dod", help="清理旧返回并生成绑定草稿指纹的 report-dod 盲检任务包")
    p_pack.add_argument("--draft", required=True, help="待审草稿 HTML 路径")
    p_pack.add_argument("--manuscript", required=True, help="原稿路径")
    p_pack.add_argument("--workdir", required=True, help="工作目录")
    p_pack.add_argument("--supplementary", default=None, help="可选补充材料路径")
    p_pack.add_argument("--literature-index", default=None, help="可选文献索引 JSON 路径")
    p_pack.add_argument("--checklist", default=None, help="可选 DoD 清单 JSON 路径")
    p_pack.set_defaults(func=cmd_pack_dod)

    p_deliv = sub.add_parser("deliver", help="复核全部硬门禁并以二进制原子写出正式审稿报告")
    p_deliv.add_argument("--draft", required=True, help="待审草稿 HTML 路径")
    p_deliv.add_argument("--output", required=True, help="正式交付 HTML 路径")
    p_deliv.add_argument("--workdir", required=True, help="工作目录")
    p_deliv.add_argument("--return", dest="return_file", default=None, help="可选盲检返回 JSON 路径")
    p_deliv.add_argument("--checklist", default=None, help="可选 DoD 清单 JSON 路径")
    p_deliv.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    p_deliv.set_defaults(func=cmd_deliver)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
