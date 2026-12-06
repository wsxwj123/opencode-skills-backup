#!/usr/bin/env python3
"""prewrite_gate.py: general-sci-writing 开写前置闸门。

在 Stage 5 撰写某节之前运行，对流程前置条件执行脚本级硬拦截（任一失败退出码 1）。
CLI: python3 prewrite_gate.py --section <section_id> --root <project_root> [--allow-manual-review "<理由>"]

硬检查（失败返回退出码 1）：
1. 故事线就位：storyline.json 存在且包含目标节。
2. 上一节完成：writing_progress.json 中有效上一节最新状态为 done/completed/finalized。
3. 上一节盲检通过：核验 <root>/.review_pass/<上一节>.json 的阶段、稿件路径归属与内容指纹。
4. 上一节承重引文核证：调用 section_gate.check_section_claim_evidence 核验。
5. 占位符清零：manuscripts/*.md 无 CITE_PENDING、DATA_PENDING 或 【待 残留。
6. 缩略词一致：调用 abbreviation_consistency.py 核验。
7. 文献硬地板与新引用并表核验。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

PLACEHOLDER_TOKENS = ("CITE_PENDING", "DATA_PENDING", "【待")
DONE_STATUSES = ("done", "completed", "finalized")
# 残留未映射新引用键：[@new:slug]（主会话并表后进 .newref_map.json；未在其中 = 未映射）
NEW_KEY_RE = re.compile(r"\[@(new:[A-Za-z0-9:_\-]+)\]")
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

# 按 section 角色的软文献门：只有 Intro / Discussion 设低地板，其余（Methods /
# Results / 其它）一律不设篇数门（研究论文引用数学科差异大，硬门只在 Intro /
# Discussion 兜底）。(hard_floor, soft_target)：hard 不达→failures 硬拦；
# soft 不达→warnings 提醒。
ROLE_LIT_FLOORS = {
    "introduction": (6, 10),
    "discussion": (8, 12),
}

# 复用同目录 state_manager 与 section_gate 的公共函数（非受保护文件）。
sys.path.insert(0, SCRIPT_DIR)
try:
    from state_manager import load_literature_matrix, sanitize_section_id
except Exception:  # pragma: no cover - 降级路径
    load_literature_matrix = None
    sanitize_section_id = None

from section_gate import (
    GateEnvError,
    check_section_claim_evidence,
    compute_file_sha256,
    locate_section_drafts,
    validate_marker_draft_path,
    write_manual_release_marker_and_audit,
)


def infer_section_role(section_dict, section_id):
    """判定 section 角色：优先读显式 role 字段，否则从 id 关键词推断。

    gsw storyline 无强制 role 字段（模板只有 id/type），故 id 兜底：含 intro→
    introduction、含 discuss→discussion，其余（含 results/methods/conclusion）→
    other（不设文献门）。gsw 融合 Results+Discussion，results_* 归 results 无门。
    """
    raw = ""
    if isinstance(section_dict, dict):
        raw = str(section_dict.get("role") or "").strip().lower()
    if not raw:
        raw = str(section_id or "").lower()
    # results_/methods_ 前置判定：gsw 融合 Results+Discussion，results_* 一律归 other 无门，
    # 即使 id 含 intro/discuss 子串（如 results_reintroduction / results_discussion），
    # 避免结果节被误套 Intro/Discussion 硬地板而 false block（与本函数 docstring 一致）。
    if raw.startswith(("results", "result_", "method", "conclusion")):
        return "other"
    if "intro" in raw:
        return "introduction"
    if "discuss" in raw:
        return "discussion"
    return "other"


def load_storyline_sections(root):
    """返回 storyline.json 的 sections 列表（dict 元素），无则 []。"""
    payload = _load_json(os.path.join(root, "storyline.json"))
    if not isinstance(payload, dict):
        return []
    sections = payload.get("sections")
    return [s for s in sections if isinstance(s, dict)] if isinstance(sections, list) else []


def count_section_literature(root, section):
    """统计矩阵里归属该 section 的文献条数（合并 literature_matrix.json + storyline 内嵌）。"""
    if load_literature_matrix is None:
        return None
    try:
        matrix, _ = load_literature_matrix(
            matrix_file=os.path.join(root, "literature_matrix.json"),
            storyline_file=os.path.join(root, "storyline.json"),
        )
    except Exception:
        return None
    key = sanitize_section_id(str(section)) if sanitize_section_id else str(section)
    refs = matrix.get(key)
    return len(refs) if isinstance(refs, list) else 0


def _load_json(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def load_storyline_order(root):
    """返回 storyline.json 的 section id 顺序列表，无则 []。"""
    payload = _load_json(os.path.join(root, "storyline.json"))
    if not isinstance(payload, dict):
        return []
    sections = payload.get("sections")
    order = []
    if isinstance(sections, list):
        for item in sections:
            if isinstance(item, dict):
                sid = item.get("id") or item.get("section_id")
                if sid:
                    order.append(str(sid))
    return order


def section_status_from_progress(root, section):
    """从 writing_progress.json 的 update_history 取该 section 最新 status。"""
    payload = _load_json(os.path.join(root, "writing_progress.json"))
    if not isinstance(payload, dict):
        return None
    history = payload.get("update_history")
    last = None
    if isinstance(history, list):
        for entry in history:
            # 无 status 键的条目（figure_analyzed 等事件）不是状态记录，跳过——
            # 否则事件会把该节已读到的 done 盖成 None，硬拦下一节开写。
            if not isinstance(entry, dict) or "status" not in entry:
                continue
            if str(entry.get("section")) == str(section):
                last = entry.get("status")
    # 兜底：last_section 直读
    if last is None and str(payload.get("last_section")) == str(section):
        last = payload.get("status")
    return last


def _is_done_status(status):
    return str(status).lower() in DONE_STATUSES


def _is_methods_section(section_id):
    return str(section_id or "").strip().lower().startswith("methods")


def _is_results_section(section_id):
    return str(section_id or "").strip().lower().startswith("results")


def resolve_effective_prev(root, order, section):
    """解析当前节的有效前序节，返回 (prev_id_or_None, skipped_methods)。

    兼容 IMRaD 期刊在 storyline.json 中将 methods* 排在 results* 之前的情形：
    当正在开启 results* 且紧邻前序节是尚未完成的 methods* 时，向上回溯跳过
    这些未撰写的 methods* 节，改为严格校验再之前的有效前序节（如 introduction）。
    对非 results* 节、已完成 methods* 节，或前方无更早有效节的情形，保持原紧邻序。
    """
    idx = order.index(section)
    if idx == 0:
        return None, []
    prev_idx = idx - 1
    if _is_results_section(section):
        skipped = []
        probe = prev_idx
        while probe >= 0 and _is_methods_section(order[probe]):
            if _is_done_status(section_status_from_progress(root, order[probe])):
                break
            skipped.append(order[probe])
            probe -= 1
        if skipped and probe >= 0:
            return order[probe], skipped
    return order[prev_idx], []


def manuscript_files_for_section(root, section):
    """猜测本 section 对应的 manuscript 文件（用于占位符扫描）。

    gsw manuscript 文件名不强绑 section_id，故扫所有 manuscripts/*.md 中
    内容含该 section_id 的文件；找不到则返回全部（保守扫描）。
    """
    md_dir = os.path.join(root, "manuscripts")
    if not os.path.isdir(md_dir):
        return []
    files = [os.path.join(md_dir, f) for f in os.listdir(md_dir)
             if f.endswith(".md") and f != "Full_Manuscript.md"
             and not f.startswith("Draft_Round")]
    return sorted(files)


def _load_newref_map(root):
    m = _load_json(os.path.join(root, ".newref_map.json"))
    return m if isinstance(m, dict) else {}


def scan_placeholders(files):
    hits = []
    for fp in files:
        try:
            # errors="replace"：GBK 稿混入不崩（except OSError 接不住 UnicodeDecodeError）。
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
        except OSError:
            continue
        for token in PLACEHOLDER_TOKENS:
            if token in content:
                hits.append((os.path.basename(fp), token))
    return hits


def run_subprocess_gate(script_name, extra_args, root):
    """复用既有 gate 脚本（subprocess），返回 (ok, output, returncode)。

    returncode 原样带出，调用方才分得清"检查发现问题(1)"与"检查器自身坏了(2)"
    （round16 T3 起 abbreviation_consistency 用 exit 2 表示依赖断裂）。
    跑不起来（脚本缺失 / subprocess 异常）时 returncode 为 None。
    """
    script_path = os.path.join(SCRIPT_DIR, script_name)
    if not os.path.exists(script_path):
        return None, f"{script_name} not found (skip)", None
    cmd = [sys.executable, script_path] + extra_args + ["--root", root]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    except (subprocess.SubprocessError, OSError) as exc:
        return False, f"{script_name} run error: {exc}", None
    out = (proc.stdout or "").strip() + (("\n" + proc.stderr.strip()) if proc.stderr.strip() else "")
    return proc.returncode == 0, out, proc.returncode


def _resolve_prev_draft_for_marker(root_path: Path, prev: str, marker: dict, all_sections: list[str]):
    """定位用于核对指纹的上一节合法稿件。"""
    if "file" in marker and marker.get("file") is not None:
        return validate_marker_draft_path(root_path, marker.get("file"), prev, all_sections)
    candidates = locate_section_drafts(root_path, prev, all_sections)
    if len(candidates) == 1:
        return candidates[0]
    return None


def _hint_draft_rel(root_path: Path, prev: str, resolved_draft, all_sections: list[str]) -> str:
    if resolved_draft is not None:
        try:
            return resolved_draft.relative_to(root_path).as_posix()
        except ValueError:
            pass
    candidates = locate_section_drafts(root_path, prev, all_sections)
    if len(candidates) == 1:
        try:
            return candidates[0].relative_to(root_path).as_posix()
        except ValueError:
            pass
    return "manuscripts/<节文件>.md"


def _evaluate_prev_blind_review(root_path: Path, prev: str, all_sections: list[str]):
    """按六步顺序判定上一节盲检标记，返回 (ok, reason, draft_path_or_None, marker_or_None)。"""
    pass_path = root_path / ".review_pass" / f"{prev}.json"
    marker = _load_json(str(pass_path))
    if not isinstance(marker, dict):
        return False, "gate_missing", None, None

    passed = marker.get("passed") is True
    manual = marker.get("manual") is True
    stage = marker.get("stage")
    sha = marker.get("file_sha256")
    has_valid_sha = isinstance(sha, str) and sha.startswith("sha256:") and len(sha) > 7

    # 第 2 步：人工放行标记
    if passed and manual:
        if not has_valid_sha:
            return False, "legacy_marker", None, marker
        draft = _resolve_prev_draft_for_marker(root_path, prev, marker, all_sections)
        if draft is not None:
            try:
                if compute_file_sha256(draft) == sha:
                    return True, None, draft, marker
            except OSError:
                pass
        return False, "draft_changed", draft, marker

    # 第 3 步：盲检签发第三态
    if passed and stage == "reviewed" and isinstance(marker.get("review"), dict):
        draft = _resolve_prev_draft_for_marker(root_path, prev, marker, all_sections)
        if has_valid_sha and draft is not None:
            try:
                if compute_file_sha256(draft) == sha:
                    return True, None, draft, marker
            except OSError:
                pass
        return False, "draft_changed", draft, marker

    # 第 4 步：确定性门禁通过待盲检第二态
    if stage == "gate_passed":
        draft = _resolve_prev_draft_for_marker(root_path, prev, marker, all_sections)
        if has_valid_sha and draft is not None:
            try:
                if compute_file_sha256(draft) == sha:
                    return False, "review_pending", draft, marker
            except OSError:
                pass
        return False, "draft_changed", draft, marker

    # 第 5 步：其余 passed=true 旧形态
    if passed:
        return False, "legacy_marker", None, marker

    # 第 6 步：其余情形
    return False, "gate_missing", None, marker


def _format_blind_review_failure(prev: str, reason: str, draft_rel: str) -> str:
    prefix = f"previous section {prev!r} blind review not passed ({reason})."
    if reason == "review_pending":
        return (
            f"{prefix} Run blind review via "
            f'delegate_review.py pack --checklist "[DOD_CHECKLIST]" --gate section-dod '
            f"--workdir .review_return/{prev} --files {draft_rel} storyline.json literature_index.json "
            f'and then python3 scripts/section_gate.py --root . --section {prev} --file {draft_rel} '
            f'--finalize --checklist "[DOD_CHECKLIST]". '
            f'If the user explicitly ruled to skip blind review, pass --allow-manual-review "<reason>".'
        )
    return (
        f"{prefix} Pass check mode first: "
        f"python3 scripts/section_gate.py --root . --section {prev} --file {draft_rel} --json "
        f"(manual override is unavailable until check mode passes)."
    )


def main():
    parser = argparse.ArgumentParser(
        description="general-sci-writing 开写前置闸门：上一节完成、盲检、承重引文、故事线、占位符与缩略词硬检查。"
    )
    parser.add_argument("--section", required=True, help="storyline section_id，例如 results_3.2")
    parser.add_argument("--root", required=True, help="project root")
    parser.add_argument(
        "--allow-manual-review",
        default=None,
        metavar="REASON",
        help="用户明确授权跳过上一节盲检时使用，仅对 review_pending 状态有效",
    )
    args = parser.parse_args()

    root = os.path.abspath(args.root)
    root_path = Path(root).resolve()
    section = args.section
    checks = []
    warnings = []
    failures = []

    if not os.path.isdir(root):
        print(json.dumps({"ok": False, "section": section, "checks": [],
                          "warnings": []}, ensure_ascii=False))
        print(f"PREWRITE_GATE: FAIL root not a directory: {root}")
        return 1

    # ---- check 2 (先判故事线，因 check1 依赖其顺序) ----
    order = load_storyline_order(root)
    sections_list = load_storyline_sections(root)
    if not order:
        failures.append("storyline.json missing or has no sections")
        checks.append({"name": "storyline", "ok": False})
    elif section not in order:
        failures.append(f"section {section!r} not found in storyline.json")
        checks.append({"name": "storyline", "ok": False})
    else:
        checks.append({"name": "storyline", "ok": True})

    # ---- check 1: 上一节完成（IMRaD 下开启 results* 时自动回溯跳过未撰写的 methods*） ----
    effective_prev = None
    skipped_methods = []
    if order and section in order:
        effective_prev, skipped_methods = resolve_effective_prev(root, order, section)
        if effective_prev is None:
            checks.append({"name": "prev_section_done", "ok": True, "note": "first section, skip"})
        else:
            status = section_status_from_progress(root, effective_prev)
            done = _is_done_status(status)
            entry = {"name": "prev_section_done", "ok": done, "prev": effective_prev}
            if skipped_methods:
                entry["skipped_methods"] = skipped_methods
            if done:
                checks.append(entry)
            else:
                failures.append(f"previous section {effective_prev!r} status={status!r} (need done/completed)")
                checks.append(entry)
    else:
        checks.append({"name": "prev_section_done", "ok": False, "note": "no storyline order"})

    # ---- check (硬): 上一节盲检通过并落盘 ----
    if effective_prev is not None:
        blind_ok, blind_reason, prev_draft, _ = _evaluate_prev_blind_review(
            root_path, effective_prev, order
        )
        if blind_ok:
            checks.append({"name": "blind_review", "ok": True, "prev": effective_prev})
        else:
            draft_rel = _hint_draft_rel(root_path, effective_prev, prev_draft, order)
            if args.allow_manual_review is not None:
                manual_reason = args.allow_manual_review.strip()
                if not manual_reason:
                    failures.append(
                        f"previous section {effective_prev!r} blind review not passed ({blind_reason}). "
                        "--allow-manual-review requires a non-empty reason."
                    )
                    checks.append({
                        "name": "blind_review",
                        "ok": False,
                        "prev": effective_prev,
                        "reason": blind_reason,
                    })
                elif blind_reason != "review_pending" or prev_draft is None:
                    failures.append(
                        _format_blind_review_failure(effective_prev, blind_reason, draft_rel)
                    )
                    checks.append({
                        "name": "blind_review",
                        "ok": False,
                        "prev": effective_prev,
                        "reason": blind_reason,
                    })
                else:
                    try:
                        file_sha256 = compute_file_sha256(prev_draft)
                        write_manual_release_marker_and_audit(
                            root=root_path,
                            section=effective_prev,
                            file_rel=draft_rel,
                            file_sha256=file_sha256,
                            reason=manual_reason,
                        )
                    except (OSError, GateEnvError) as exc:
                        err_code = exc.code if isinstance(exc, GateEnvError) else "audit_log_unwritable"
                        failures.append(
                            f"previous section {effective_prev!r} blind review manual release failed "
                            f"({err_code}): {exc}"
                        )
                        checks.append({
                            "name": "blind_review",
                            "ok": False,
                            "prev": effective_prev,
                            "reason": err_code,
                        })
                    else:
                        checks.append({
                            "name": "blind_review",
                            "ok": True,
                            "prev": effective_prev,
                            "manual": True,
                        })
                        warnings.append(
                            f"previous section {effective_prev!r} bypassed independent blind review "
                            f"via manual release ({manual_reason})."
                        )
            else:
                failures.append(
                    _format_blind_review_failure(effective_prev, blind_reason, draft_rel)
                )
                checks.append({
                    "name": "blind_review",
                    "ok": False,
                    "prev": effective_prev,
                    "reason": blind_reason,
                })
    else:
        checks.append({"name": "blind_review", "ok": True, "note": "first section, N/A"})

    # ---- check (硬): 上一节承重引文核证 ----
    if effective_prev is not None:
        claim_res = check_section_claim_evidence(root_path, effective_prev, sections_list)
        if claim_res.get("ok"):
            claim_entry = {"name": "claim_evidence", "ok": True, "prev": effective_prev}
            if claim_res.get("skipped"):
                claim_entry["skipped"] = True
            checks.append(claim_entry)
        else:
            claim_code = str(claim_res.get("code") or "claim_evidence_blocked")
            claim_msg = str(claim_res.get("message") or claim_code)
            failures.append(
                f"previous section {effective_prev!r} claim_evidence check failed ({claim_code}): {claim_msg}"
            )
            checks.append({
                "name": "claim_evidence",
                "ok": False,
                "prev": effective_prev,
                "reason": claim_code,
            })
    else:
        checks.append({"name": "claim_evidence", "ok": True, "note": "first section, N/A"})

    # ---- check 3: 素材就位（figure_analysis，仅信息，硬判定交给 step0b figure_analysis_gate.py） ----
    # 只跑一次探查并记录，绝不阻断——避免与 step0b 的硬门 figure_analysis_gate 双跑同一 gate。
    fig_ok, fig_out, _ = run_subprocess_gate("figure_analysis_gate.py", ["--section", section], root)
    if fig_ok is None:
        warnings.append(f"figure_analysis_gate.py unavailable: {fig_out}")
        checks.append({"name": "figure_analysis", "ok": None, "note": fig_out})
    elif fig_ok:
        checks.append({"name": "figure_analysis", "ok": True})
    else:
        warnings.append(f"figure_analysis not ready (info only, enforced by step0b): {fig_out}")
        checks.append({"name": "figure_analysis", "ok": False, "info_only": True, "detail": fig_out})

    # ---- check 4: 占位符清零（上一节文件） ----
    placeholder_hits = scan_placeholders(manuscript_files_for_section(root, section))
    if placeholder_hits:
        detail = ", ".join(f"{fn}:{tok}" for fn, tok in placeholder_hits)
        failures.append(f"unresolved placeholders: {detail}")
        checks.append({"name": "placeholders", "ok": False, "detail": detail})
    else:
        checks.append({"name": "placeholders", "ok": True})

    # ---- check 5: 缩略词一致（subprocess abbreviation_consistency.py，复用） ----
    abbr_ok, abbr_out, abbr_rc = run_subprocess_gate("abbreviation_consistency.py", [], root)
    if abbr_ok is None:
        warnings.append(f"abbreviation_consistency.py unavailable: {abbr_out}")
        checks.append({"name": "abbreviation", "ok": None, "note": abbr_out})
    elif abbr_ok:
        checks.append({"name": "abbreviation", "ok": True})
    elif abbr_rc == 2:
        # exit 2 = 检查器自身坏了（依赖断裂等，round16 T3 起的约定），不是稿子有问题。
        # 照旧阻断（本项在 gsw 是硬检查，判定拿不到就不许开写），但文案必须分开：
        # 说成"缩写检查没过"会把人推去改稿，真正该做的是修安装。
        failures.append(
            "abbreviation checker error（检查器自身故障，非稿件问题：依赖缺失/安装不全，"
            f"修好本技能 scripts/ 后重跑，不要改稿）: {abbr_out}")
        checks.append({"name": "abbreviation", "ok": False,
                       "reason": "checker_error", "detail": abbr_out})
    else:
        failures.append(f"abbreviation_consistency failed: {abbr_out}")
        checks.append({"name": "abbreviation", "ok": False, "detail": abbr_out})

    # ---- check 6: 按 section 角色的软文献门（Intro/Discussion 低地板，余不设门） ----
    if order and section in order:
        sections = load_storyline_sections(root)
        sec_dict = next((s for s in sections
                         if str(s.get("id") or s.get("section_id") or "") == str(section)), None)
        role = infer_section_role(sec_dict, section)
        floor = ROLE_LIT_FLOORS.get(role)
        n = count_section_literature(root, section)
        if n is None:
            warnings.append("literature matrix unreadable (state_manager unavailable), skip literature floor")
            checks.append({"name": "literature_role", "ok": None, "role": role})
        elif floor is None:
            checks.append({"name": "literature_role", "ok": True, "role": role, "count": n, "note": "no floor"})
        else:
            hard, soft = floor
            if n < hard:
                failures.append(f"{role} literature count {n} < hard floor {hard}")
                checks.append({"name": "literature_role", "ok": False, "role": role, "count": n, "hard": hard})
            else:
                checks.append({"name": "literature_role", "ok": True, "role": role, "count": n, "hard": hard})
                if n < soft:
                    warnings.append(f"{role} literature count {n} < soft target {soft} (info only)")

    # ---- check（§4.1-A 新增）：上一节 new_refs 已并表核验 + 全稿无残留未映射新键 ----
    # 撰写子代理写 [@new:slug]，主会话并表后把 slug→已并表 id 落 .newref_map.json。忘并表/
    # 忘核验 → exit≠0（硬要求10 节边界机械兜底）。prev 按 storyline 顺序取（gsw 无 chapter.sub
    # 算术）；gsw manuscript 文件名不绑 section_id，故 A2 残留扫描对全部 manuscripts/*.md 做
    # （"任何残留未映射新键 = 有节忘并表"，保守 fail-closed，不漏）。
    if effective_prev is not None:
        prev = effective_prev
        keymap = _load_newref_map(root)
        lit = _load_json(os.path.join(root, "literature_index.json"))
        verified_ids = ({str(e.get("id")) for e in lit
                         if isinstance(e, dict) and e.get("id") and e.get("verified", True)}
                        if isinstance(lit, list) else set())
        all_md = manuscript_files_for_section(root, section)
        # A2 先扫全稿残留未映射 [@new: 键（用于判定 A1 缺失是否致命）。
        residual = []
        for fp in all_md:
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    residual += [k for k in NEW_KEY_RE.findall(f.read()) if k not in keymap]
            except OSError:
                continue
        # A1：上一节 .write_return 的 new_refs 每条都并表到 verified 文献。
        #  - 坏 JSON → 账本损坏，一律 FAIL。
        #  - 文件缺失 + 全稿确有未映射新键 → 无从审计 → FAIL；否则（白名单节主会话就地写、
        #    天然无 return）合法缺失，放行。
        ret_path = os.path.join(root, f".write_return_{prev}.json")
        unmerged, ret_broken = [], False
        if os.path.exists(ret_path):
            ret = _load_json(ret_path)
            if ret is None:
                ret_broken = True
            elif isinstance(ret, dict):
                for nr in (ret.get("new_refs") or []):
                    key = nr.get("key", "")
                    resolved = keymap.get(key)
                    if not resolved or str(resolved) not in verified_ids:
                        unmerged.append(key)
        elif residual:
            ret_broken = True
        if ret_broken:
            failures.append(
                f"上一节 new_refs 未并表/未核验: {prev} 的 .write_return 缺失或损坏，无法核验并表")
            checks.append({"name": "prev_new_refs_merged", "ok": False, "prev": prev})
        elif unmerged:
            for k in unmerged:
                failures.append(f"上一节 new_refs 未并表/未核验: {k}")
            checks.append({"name": "prev_new_refs_merged", "ok": False, "prev": prev})
        else:
            checks.append({"name": "prev_new_refs_merged", "ok": True, "prev": prev})
        if residual:
            for k in sorted(set(residual)):
                failures.append(f"上一节残留未并表新键: {k}")
            checks.append({"name": "prev_residual_new_key", "ok": False})
        else:
            checks.append({"name": "prev_residual_new_key", "ok": True})
    else:
        checks.append({"name": "prev_new_refs_merged", "ok": True, "note": "first section; N/A"})

    ok = not failures
    print(json.dumps({"ok": ok, "section": section, "checks": checks,
                      "warnings": warnings}, ensure_ascii=False))
    if not ok:
        for reason in failures:
            print(f"PREWRITE_GATE: FAIL {reason}")
        return 1
    print("PREWRITE_GATE: PASS 仅覆盖流程前置条件（上一节完成、盲检标记、承重核证、故事线、素材就位、占位清零与缩略词一致），"
          "科学价值与目标刊契合度仍须依靠盲检与作者判断。",
          file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
