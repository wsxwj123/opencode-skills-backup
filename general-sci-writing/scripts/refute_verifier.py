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
import subprocess
import sys
from pathlib import Path
from typing import Any

VALID_VERDICTS = {"pass", "fail", "na"}


def _load_json(path: str) -> Any:
    p = Path(path)
    if not p.exists():
        sys.stderr.write(f"[refute_verifier] 文件不存在: {path}\n")
        sys.exit(2)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        sys.stderr.write(f"[refute_verifier] JSON 解析失败 {path}: {exc}\n")
        sys.exit(2)


def cmd_pack(args: argparse.Namespace) -> int:
    """包装 delegate_review.py pack 生成任务包"""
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
        args.workdir,
    ]
    res = subprocess.run(cmd)
    return res.returncode


def cmd_verify(args: argparse.Namespace) -> int:
    """校验反向验证子代理返回。"""
    checklist_data = _load_json(args.checklist)
    if not isinstance(checklist_data, dict):
        sys.stderr.write("[refute_verifier] checklist 顶层必须是 JSON 对象(dict)\n")
        return 2
    gates = checklist_data.get("gates", {})
    if not isinstance(gates, dict):
        sys.stderr.write(f"[refute_verifier] checklist 'gates' 必须是对象(dict)，实际为 {type(gates).__name__}\n")
        return 2
    if args.gate not in gates:
        sys.stderr.write(f"[refute_verifier] gate '{args.gate}' 未在 checklist 中定义\n")
        return 2

    gate_def = gates[args.gate]
    if not isinstance(gate_def, dict):
        sys.stderr.write(f"[refute_verifier] gate '{args.gate}' 必须是对象(dict)\n")
        return 2
    items = gate_def.get("items")
    if not isinstance(items, list):
        sys.stderr.write(f"[refute_verifier] gate '{args.gate}' 的 'items' 必须是数组(list)\n")
        return 2
    expected_ids: list[str] = []
    for idx, it in enumerate(items):
        if not isinstance(it, dict) or not isinstance(it.get("id"), str) or not it["id"]:
            sys.stderr.write(f"[refute_verifier] gate '{args.gate}' 第 {idx} 项畸形: 缺少合法字符串 'id'\n")
            return 2
        expected_ids.append(it["id"])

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
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry.get("id"):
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
