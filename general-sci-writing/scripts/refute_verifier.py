#!/usr/bin/env python3
"""Refute verification helper for academic writing skills (reverse verification).

用于 Phase 10 反向验证 (numeric-verify, xref-verify, methods-verify 等)。
"""

from __future__ import annotations

import sys as _sys
try:  # Windows GBK 控制台/管道捕获下防 UnicodeEncodeError
    _sys.stdout.reconfigure(encoding="utf-8")
    _sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

VALID_VERDICTS = {"pass", "fail", "na"}
GATE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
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


def _validate_gate_name(gate: str) -> bool:
    if not isinstance(gate, str) or not gate:
        return False
    if "/" in gate or "\\" in gate or ".." in gate or ":" in gate or gate.endswith("."):
        return False
    if not GATE_ID_RE.fullmatch(gate):
        return False
    upper_full = gate.upper()
    first_stem = gate.split(".", 1)[0].upper()
    if upper_full in WINDOWS_RESERVED_NAMES or first_stem in WINDOWS_RESERVED_NAMES:
        return False
    return True


def _load_json(path: str) -> Any:
    p = Path(path)
    if not p.exists():
        sys.stderr.write(f"[refute_verifier] 文件不存在: {path}\n")
        sys.exit(2)
    if not p.is_file():
        sys.stderr.write(f"[refute_verifier] 路径不是普通文件: {path}\n")
        sys.exit(2)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        sys.stderr.write(f"[refute_verifier] JSON 解析失败 {path}: {exc}\n")
        sys.exit(2)


def _load_gate_expected_ids(checklist_path: str, gate: str) -> list[str]:
    """校验 checklist 结构并返回指定 gate 的预期 id 列表；异常直接 exit 2。"""
    checklist_data = _load_json(checklist_path)
    if not isinstance(checklist_data, dict):
        sys.stderr.write("[refute_verifier] checklist 顶层必须是 JSON 对象(dict)\n")
        sys.exit(2)
    gates = checklist_data.get("gates")
    if not isinstance(gates, dict):
        sys.stderr.write(f"[refute_verifier] checklist 'gates' 必须是对象(dict)，实际为 {type(gates).__name__}\n")
        sys.exit(2)
    if gate not in gates:
        sys.stderr.write(f"[refute_verifier] gate '{gate}' 未在 checklist 中定义\n")
        sys.exit(2)
    gate_def = gates[gate]
    if not isinstance(gate_def, dict):
        sys.stderr.write(f"[refute_verifier] gate '{gate}' 必须是对象(dict)\n")
        sys.exit(2)
    items = gate_def.get("items")
    if not isinstance(items, list):
        sys.stderr.write(f"[refute_verifier] gate '{gate}' 的 'items' 必须是数组(list)\n")
        sys.exit(2)
    expected_ids: list[str] = []
    seen: set[str] = set()
    for idx, it in enumerate(items):
        if not isinstance(it, dict) or not isinstance(it.get("id"), str) or not it["id"].strip():
            sys.stderr.write(f"[refute_verifier] gate '{gate}' 第 {idx} 项畸形: 缺少合法字符串 'id'\n")
            sys.exit(2)
        item_id = it["id"]
        if item_id in seen:
            sys.stderr.write(f"[refute_verifier] gate '{gate}' 存在重复清单 id: {item_id}\n")
            sys.exit(2)
        seen.add(item_id)
        expected_ids.append(item_id)
    return expected_ids


def cmd_pack(args: argparse.Namespace) -> int:
    """包装 delegate_review.py pack 生成任务包并落盘到 <workdir>/.review_pack_<gate>.md"""
    if not _validate_gate_name(args.gate):
        sys.stderr.write(f"[refute_verifier] gate 名称非法: {args.gate}\n")
        return 2

    _load_gate_expected_ids(args.checklist, args.gate)

    if not args.files:
        sys.stderr.write("[refute_verifier] --files 不能为空\n")
        return 2
    for fpath in args.files:
        p = Path(fpath)
        if not p.exists() or not p.is_file():
            sys.stderr.write(f"[refute_verifier] 待检文件不存在或非普通文件: {fpath}\n")
            return 2

    workdir = Path(args.workdir)
    if workdir.exists() and not workdir.is_dir():
        sys.stderr.write(f"[refute_verifier] --workdir 指向非目录路径: {args.workdir}\n")
        return 2
    try:
        workdir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        sys.stderr.write(f"[refute_verifier] 无法创建工作目录 {args.workdir}: {exc}\n")
        return 2

    script_dir = Path(__file__).resolve().parent
    delegate_script = script_dir / "delegate_review.py"
    if not delegate_script.exists():
        sys.stderr.write(f"[refute_verifier] delegate_review.py 不存在: {delegate_script}\n")
        return 2

    cmd = [
        sys.executable,
        str(delegate_script),
        "pack",
        "--checklist",
        args.checklist,
        "--gate",
        args.gate,
        "--files",
        *args.files,
        "--workdir",
        str(workdir),
    ]
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if res.returncode != 0:
        if res.stderr:
            sys.stderr.write(res.stderr)
        return res.returncode

    pack_path = workdir / f".review_pack_{args.gate}.md"
    return_path = workdir / f".review_return_{args.gate}.json"
    if os.path.lexists(str(return_path)):
        if return_path.is_dir() and not return_path.is_symlink():
            sys.stderr.write(
                f"[refute_verifier] 无法清理旧返回路径（指向目录）: {return_path}\n"
            )
            return 2
        try:
            return_path.unlink()
        except OSError as exc:
            sys.stderr.write(
                f"[refute_verifier] 清理旧返回文件失败 {return_path}: {exc}\n"
            )
            return 2
    try:
        pack_path.write_text(res.stdout, encoding="utf-8")
    except OSError as exc:
        sys.stderr.write(f"[refute_verifier] 任务包写盘失败 {pack_path}: {exc}\n")
        return 2

    print(f"PACK_PATH={pack_path}")
    print(f"RETURN_PATH={return_path}")
    if res.stderr:
        sys.stderr.write(res.stderr)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    """校验反向验证子代理返回。"""
    if not _validate_gate_name(args.gate):
        sys.stderr.write(f"[refute_verifier] gate 名称非法: {args.gate}\n")
        return 2
    expected_ids = _load_gate_expected_ids(args.checklist, args.gate)

    return_path = args.return_path
    if not return_path:
        workdir = Path(args.workdir)
        return_path = str(workdir / f".review_return_{args.gate}.json")

    returned = _load_json(return_path)
    if not isinstance(returned, list):
        sys.stderr.write("[refute_verifier] 子代理返回必须是 JSON 数组（结构性畸形，无法裁决）\n")
        return 2

    by_id: dict[str, dict] = {}
    problems: list[str] = []

    for entry in returned:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry["id"].strip():
            problems.append(f"返回项格式非法: {entry!r}")
            continue
        eid = entry["id"]
        if eid in by_id:
            problems.append(f"重复 id: {eid}（返回数组同 id 出现多次）")
            continue
        by_id[eid] = entry

    confirmed: list[dict] = []
    refuted: list[dict] = []

    for eid in expected_ids:
        entry = by_id.get(eid)
        if entry is None:
            problems.append(f"缺漏未裁决: {eid}")
            continue
        verdict = entry.get("verdict")
        if not isinstance(verdict, str) or verdict not in VALID_VERDICTS:
            problems.append(f"{eid}: verdict 非法 ({verdict!r})")
            continue
        raw_ev = entry.get("evidence")
        evidence = raw_ev.strip() if isinstance(raw_ev, str) else ""
        if not evidence:
            problems.append(f"{eid}: verdict={verdict} 但 evidence 为空（反向验证亦须附逐字证据）")
            continue

        item_res = {
            "id": eid,
            "verdict": verdict,
            "evidence": evidence,
        }
        if verdict == "pass":
            confirmed.append(item_res)
        else:
            refuted.append(item_res)

    extra = [k for k in by_id if k not in set(expected_ids)]
    if extra:
        problems.append(f"返回了清单外的 id: {', '.join(extra)}")

    is_valid = len(problems) == 0

    summary = {
        "gate": args.gate,
        "mode": "refute_verify",
        "valid": is_valid,
        "checked": len(expected_ids),
        "confirmed_count": len(confirmed),
        "refuted_count": len(refuted),
        "confirmed": confirmed,
        "refuted": refuted,
        "problems": problems,
    }

    print(json.dumps(summary, ensure_ascii=False, indent=2))

    if not is_valid:
        sys.stderr.write("[refute_verifier] 反向验证结构校验未通过(fail-closed): 存在未裁决项或缺失证据，需重跑或核实。\n")
        return 1

    msg = f"[refute_verifier] 反向验证成功执行: 共 {len(expected_ids)} 项，成功反驳/剔除(refuted) {len(refuted)} 项，确认属实/保留交人工(confirmed) {len(confirmed)} 项。\n"
    sys.stderr.write(msg)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="反向验证委托工具: 为 Phase 10 反向验证提供规范化 exit 0 / exit 1 语义")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_pack = sub.add_parser("pack", help="生成反向验证任务包")
    p_pack.add_argument("--checklist", required=True, help="DoD 清单 JSON 路径")
    p_pack.add_argument("--gate", required=True, help="清单内的 gate id")
    p_pack.add_argument("--files", nargs="+", required=True, help="待检文件路径")
    p_pack.add_argument("--workdir", default=".", help="项目工作目录")
    p_pack.set_defaults(func=cmd_pack)

    p_ver = sub.add_parser("verify", help="校验反向验证子代理返回并输出裁决分组")
    p_ver.add_argument("--checklist", required=True, help="DoD 清单 JSON 路径")
    p_ver.add_argument("--gate", required=True, help="清单内的 gate id")
    p_ver.add_argument("--return", dest="return_path", default=None, help="子代理返回 JSON 路径")
    p_ver.add_argument("--workdir", default=".", help="项目工作目录")
    p_ver.add_argument("--expect-refute", action="store_true", default=True, help="反向验证模式：fail/na 为成功反驳，只要结构合规即 exit 0")
    p_ver.set_defaults(func=cmd_verify)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
