#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""正向语义统一事实核查脚本（reviewer-simulator Stage 4）。

用途：
  替代原先四次反极性 delegate_review 核查（xref/numeric/methods/term），
  以正向三态裁决（confirmed / refuted / uncertain）统一完成一次独立盲检事实核查：
  1. pack：校验待核疑点清单（claims.json），严格执行盲检字段白名单隔离
     （强制剥离 severity / reasoning / finding / recommendation 等带节奏字段），
     生成独立子代理盲检任务包 <workdir>/.fact_verify_pack.md。
  2. verify：校验独立子代理返回数组（默认 <workdir>/.fact_verify_return.json），
     强制要求正向小写三态 verdict（confirmed / refuted / uncertain，拒绝大写与旧
     反极性 pass/fail/na）与非空原文证据。结构全合规则恒返回 exit 0；存在漏裁、
     重复 id、多余 id、非对象条目、非法 verdict 或空证据则返回 exit 1（fail-closed）
     并写出排障报告；坏输入/畸形文件返回 exit 2。

CLI:
  python3 scripts/fact_verify.py pack \
    --claims <claims.json> --manuscript <main.(md|txt|docx)> --workdir <dir> \
    [--supplementary <si.(md|txt|docx)>] [--anchors <a1.json> ...] [--out <pack.md>]

  python3 scripts/fact_verify.py verify \
    --claims <claims.json> [--return <return.json>] --workdir <dir> [--out <report.json>]
"""
from __future__ import annotations

import sys as _sys

try:  # Windows GBK 控制台/管道捕获下防 UnicodeEncodeError（W2 兼容硬要求）
    _sys.stdout.reconfigure(encoding="utf-8")
    _sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

SCHEMA_VERSION = "1.0"
ALLOWED_CATEGORIES = frozenset({"xref", "numeric", "methods", "si", "term", "science"})
ALLOWED_VERDICTS = frozenset({"confirmed", "refuted", "uncertain"})
DEFAULT_PACK_FILENAME = ".fact_verify_pack.md"
DEFAULT_RETURN_FILENAME = ".fact_verify_return.json"


def _die_invalid(message: str) -> None:
    print(f"错误：{message}", file=sys.stderr)
    sys.exit(2)


def _require_file(raw_path: str, label: str) -> Path:
    p = Path(raw_path)
    if not p.exists():
        _die_invalid(f"{label} 不存在：{p}")
    if not p.is_file():
        _die_invalid(f"{label} 不是普通文件：{p}")
    return p.resolve()


def _load_json_file(path: Path, label: str) -> Any:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        _die_invalid(f"无法读取 {label}（{path}）：{exc}")
    try:
        return json.loads(raw)
    except ValueError as exc:
        _die_invalid(f"{label} JSON 语法损坏（{path}）：{exc}")


def _load_and_validate_claims(claims_path: Path) -> list[dict[str, str]]:
    """读取并严格校验 claims.json，同时执行盲检字段白名单隔离。"""
    data = _load_json_file(claims_path, "--claims")
    if not isinstance(data, dict):
        _die_invalid(f"--claims 顶层必须为 JSON 对象：{claims_path}")

    version = data.get("schema_version")
    if version != SCHEMA_VERSION:
        _die_invalid(
            f"--claims 的 schema_version 必须为 {SCHEMA_VERSION!r}，实得 {version!r}"
        )

    raw_items = data.get("items")
    if not isinstance(raw_items, list) or len(raw_items) == 0:
        _die_invalid("--claims 的 items 必须为非空数组（零疑点时应直接跳过 fact_verify.py）")

    sanitized: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            _die_invalid(f"--claims items[{idx}] 必须为 JSON 对象")

        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id.strip():
            _die_invalid(f"--claims items[{idx}] 缺少非空字符串 id")
        if item_id in seen_ids:
            _die_invalid(f"--claims 存在重复条目 id：{item_id!r}")
        seen_ids.add(item_id)

        category = item.get("category")
        if not isinstance(category, str) or category not in ALLOWED_CATEGORIES:
            _die_invalid(
                f"--claims 条目 {item_id!r} 的 category 非法：{category!r}，"
                f"仅允许：{', '.join(sorted(ALLOWED_CATEGORIES))}"
            )

        claim_text = item.get("claim")
        if not isinstance(claim_text, str) or not claim_text.strip():
            _die_invalid(f"--claims 条目 {item_id!r} 缺少非空字符串 claim")

        source_location = item.get("source_location", "")
        if source_location is None:
            source_location = ""
        elif not isinstance(source_location, str):
            _die_invalid(f"--claims 条目 {item_id!r} 的 source_location 必须为字符串")

        evidence_needed = item.get("evidence_needed", "")
        if evidence_needed is None:
            evidence_needed = ""
        elif not isinstance(evidence_needed, str):
            _die_invalid(f"--claims 条目 {item_id!r} 的 evidence_needed 必须为字符串")

        # 盲检字段白名单隔离：仅保留以下 5 个中性字段，
        # 强制剥离 severity / reasoning / finding / recommendation 等带节奏字段。
        sanitized.append(
            {
                "id": item_id,
                "category": category,
                "claim": claim_text.strip(),
                "source_location": source_location.strip(),
                "evidence_needed": evidence_needed.strip(),
            }
        )

    return sanitized


def _ensure_workdir(raw_workdir: str, create: bool) -> Path:
    wd = Path(raw_workdir)
    if wd.exists() and not wd.is_dir():
        _die_invalid(f"--workdir 指向的不是目录：{wd}")
    if create:
        try:
            wd.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            _die_invalid(f"无法创建 --workdir 目录 {wd}：{exc}")
    return wd.resolve()


def _write_text_safe(path: Path, content: str, label: str) -> None:
    if path.exists() and path.is_dir():
        _die_invalid(f"{label} 不能指向目录：{path}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        _die_invalid(f"无法写入 {label}（{path}）：{exc}")


def _render_pack_markdown(
    items: list[dict[str, str]],
    manuscript_path: Path,
    supplementary_path: Optional[Path],
    anchor_paths: list[Path],
    return_path: Path,
) -> str:
    lines: list[str] = [
        "# 独立事实核查盲检任务包（fact_verify）",
        "",
        "你是独立的事实核查员。你不接触审稿人的推理过程、严重度定级或修改建议，只依据下述原始材料逐条查证事实陈述是否属实。",
        "",
        "## 一、正向三态裁决规则（严禁旧反极性值）",
        "",
        "每条待核实陈述必须给出以下三种**严格小写** `verdict` 之一：",
        "- `confirmed`：待核实的疑点/问题在原稿、补充材料或静态锚中**确有实据**（问题属实，应保留进入审稿报告）。",
        "- `refuted`：原稿、补充材料或静态锚中的原文证据**推翻**了该疑点（例如定义处真实存在、数值并非同一测量、SI 中已有对应图/方法小节，应剔除）。",
        "- `uncertain`：原文证据不足以独立证伪或证实，需交作者或人工进一步核实。",
        "",
        "硬约束：",
        "1. 禁止使用大写变体（如 `CONFIRMED`）或旧反极性值（`pass` / `fail` / `na`），否则将被校验器 fail-closed 拦截。",
        "2. 每条裁决的 `evidence` 字段必须为**非空字符串**，逐字摘录原稿、SI 或静态锚中的关键定位与证据。",
        "3. `si` 类与 `methods` 类条目若提供了补充材料或 `supplementary_index.json`，须同步跨文件核对 `missing_in_si` 与 `si_methods_missing`，禁止仅因主文提及补充材料就无条件判 `refuted`。",
        f"4. 请将结果以 JSON 数组写入：`{return_path}`",
        "",
        "返回 JSON 数组精确格式：",
        "```json",
        "[",
        '  {"id": "fv-001", "verdict": "confirmed", "evidence": "逐字原文或 SI 证据"}',
        "]",
        "```",
        "",
        "## 二、核查依据文件清单",
        "",
        f"- 主稿件（Manuscript）：`{manuscript_path}`",
    ]
    if supplementary_path is not None:
        lines.append(f"- 补充材料（Supplementary Information）：`{supplementary_path}`")
    else:
        lines.append("- 补充材料（Supplementary Information）：未提供（若疑点依赖 SI 内部内容，请按未提供 SI 实情判 `uncertain` 或依据主文核查）")

    if anchor_paths:
        lines.append("- 确定性静态锚（Anchors）：")
        for ap in anchor_paths:
            lines.append(f"  - `{ap}`")

    lines.extend(["", f"## 三、待核实条目清单（共 {len(items)} 条）", ""])
    for idx, it in enumerate(items, start=1):
        lines.append(f"### {idx}. [{it['id']}] ({it['category']})")
        lines.append(f"- **待核陈述（claim）**：{it['claim']}")
        if it["source_location"]:
            lines.append(f"- **涉及位置（source_location）**：{it['source_location']}")
        if it["evidence_needed"]:
            lines.append(f"- **核查指引（evidence_needed）**：{it['evidence_needed']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def cmd_pack(args: argparse.Namespace) -> int:
    claims_path = _require_file(args.claims, "--claims")
    manuscript_path = _require_file(args.manuscript, "--manuscript")
    supplementary_path = (
        _require_file(args.supplementary, "--supplementary")
        if args.supplementary
        else None
    )

    anchor_paths: list[Path] = []
    for raw_anchor in args.anchors or []:
        ap = _require_file(raw_anchor, "--anchors")
        _load_json_file(ap, f"--anchors ({ap.name})")
        anchor_paths.append(ap)

    items = _load_and_validate_claims(claims_path)
    workdir = _ensure_workdir(args.workdir, create=True)

    pack_path = (
        Path(args.out).resolve()
        if args.out
        else (workdir / DEFAULT_PACK_FILENAME).resolve()
    )
    return_path = (workdir / DEFAULT_RETURN_FILENAME).resolve()

    pack_md = _render_pack_markdown(
        items=items,
        manuscript_path=manuscript_path,
        supplementary_path=supplementary_path,
        anchor_paths=anchor_paths,
        return_path=return_path,
    )
    _write_text_safe(pack_path, pack_md, "任务包文件")

    out_payload = {
        "ok": True,
        "pack_file": str(pack_path),
        "return_file": str(return_path),
        "item_count": len(items),
        "has_si": supplementary_path is not None,
    }
    print(json.dumps(out_payload, ensure_ascii=False))
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    claims_path = _require_file(args.claims, "--claims")
    items = _load_and_validate_claims(claims_path)
    workdir = _ensure_workdir(args.workdir, create=False)

    if args.return_file:
        return_path = _require_file(args.return_file, "--return")
    else:
        return_path = _require_file(
            str(workdir / DEFAULT_RETURN_FILENAME),
            "默认返回文件",
        )

    raw_returns = _load_json_file(return_path, "返回文件")
    if not isinstance(raw_returns, list):
        _die_invalid(f"返回文件顶层必须为 JSON 数组：{return_path}")

    expected_by_id = {it["id"]: it for it in items}
    seen_ids: set[str] = set()
    problems: list[dict[str, Any]] = []
    confirmed: list[dict[str, str]] = []
    refuted: list[dict[str, str]] = []
    uncertain: list[dict[str, str]] = []

    for idx, entry in enumerate(raw_returns, start=1):
        if not isinstance(entry, dict):
            problems.append(
                {
                    "id": None,
                    "code": "invalid_item",
                    "message": f"第 {idx} 条返回记录不是 JSON 对象",
                }
            )
            continue

        item_id = entry.get("id")
        if not isinstance(item_id, str) or not item_id.strip():
            problems.append(
                {
                    "id": None,
                    "code": "invalid_item",
                    "message": f"第 {idx} 条返回记录缺少合法非空字符串 id",
                }
            )
            continue

        if item_id not in expected_by_id:
            problems.append(
                {
                    "id": item_id,
                    "code": "extra_id",
                    "message": f"返回记录包含清单外多余条目 id：{item_id}",
                }
            )
            continue

        if item_id in seen_ids:
            problems.append(
                {
                    "id": item_id,
                    "code": "duplicate_id",
                    "message": f"条目 {item_id} 存在重复裁决",
                }
            )
            continue

        seen_ids.add(item_id)
        item_ok = True

        verdict = entry.get("verdict")
        if not isinstance(verdict, str) or verdict not in ALLOWED_VERDICTS:
            problems.append(
                {
                    "id": item_id,
                    "code": "invalid_verdict",
                    "message": (
                        f"条目 {item_id} 的 verdict 非法（{verdict!r}），"
                        "仅允许严格小写 confirmed / refuted / uncertain"
                    ),
                }
            )
            item_ok = False

        evidence = entry.get("evidence")
        if not isinstance(evidence, str) or not evidence.strip():
            problems.append(
                {
                    "id": item_id,
                    "code": "empty_evidence",
                    "message": f"条目 {item_id} 缺少非空原文/SI 证据",
                }
            )
            item_ok = False

        if item_ok:
            record = {
                "id": item_id,
                "category": expected_by_id[item_id]["category"],
                "verdict": verdict,
                "evidence": evidence.strip(),
            }
            if verdict == "confirmed":
                confirmed.append(record)
            elif verdict == "refuted":
                refuted.append(record)
            else:
                uncertain.append(record)

    for it in items:
        if it["id"] not in seen_ids:
            problems.append(
                {
                    "id": it["id"],
                    "code": "missing_verdict",
                    "message": f"条目 {it['id']} 缺失裁决",
                }
            )

    ok = len(problems) == 0
    report = {
        "ok": ok,
        "mode": "fact_verify",
        "checked": len(items),
        "confirmed_count": len(confirmed),
        "refuted_count": len(refuted),
        "uncertain_count": len(uncertain),
        "confirmed": confirmed,
        "refuted": refuted,
        "uncertain": uncertain,
        "problems": problems,
    }

    report_json = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        _write_text_safe(Path(args.out).resolve(), report_json + "\n", "--out 报告文件")

    print(report_json)
    if not ok:
        print(
            f"FACT_VERIFY_FAILED: 发现 {len(problems)} 项结构或证据违规，已 fail-closed 拦截。",
            file=sys.stderr,
        )
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="正向语义统一事实核查脚本（confirmed / refuted / uncertain）。"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_pack = sub.add_parser("pack", help="生成盲检事实核查任务包（强制剥离带节奏字段）")
    p_pack.add_argument("--claims", required=True, help="待核实疑点清单 JSON 路径")
    p_pack.add_argument("--manuscript", required=True, help="主稿件文件路径")
    p_pack.add_argument("--workdir", required=True, help="工作目录（不存在时自动创建）")
    p_pack.add_argument("--supplementary", default=None, help="可选：补充材料 SI 文件路径")
    p_pack.add_argument(
        "--anchors",
        nargs="+",
        default=None,
        help="可选：静态锚 JSON 文件路径列表（如 outline.json / supplementary_index.json）",
    )
    p_pack.add_argument("--out", default=None, help="可选：任务包输出路径（默认 <workdir>/.fact_verify_pack.md）")
    p_pack.set_defaults(func=cmd_pack)

    p_verify = sub.add_parser("verify", help="校验正向三态核查结果（结构合规恒 exit 0）")
    p_verify.add_argument("--claims", required=True, help="待核实疑点清单 JSON 路径")
    p_verify.add_argument(
        "--return",
        dest="return_file",
        default=None,
        help="可选：独立子代理返回的 JSON 数组路径（默认 <workdir>/.fact_verify_return.json）",
    )
    p_verify.add_argument("--workdir", required=True, help="工作目录")
    p_verify.add_argument("--out", default=None, help="可选：核查报告 JSON 输出路径（失败时仍落盘供排障）")
    p_verify.set_defaults(func=cmd_verify)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
