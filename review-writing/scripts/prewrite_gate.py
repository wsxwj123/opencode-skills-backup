#!/usr/bin/env python3
"""prewrite_gate.py — review-writing 统一「开写前置闸门」。

在 Phase 3 撰写某个 section 之前运行（Per-Section Cycle 最前），把机械合规
自检升级为脚本级硬拦截（exit≠0 阻断）。只做机械可判定检查，不替代委托盲检。

CLI：python3 prewrite_gate.py --section <section_id> --root <project_root>

硬检查（FAIL → exit 1）：
1. 上一节完成：outline.md 顺序里本节的上一节 ∈ state.json.completed_sections
2. 大纲就位：outline.md 存在且本 section 有对应标题条目
3. 素材就位：synthesis_matrix.json（本 section 文献矩阵非空）
4. 占位符清零：上一节 drafts 文件无 CITE_PENDING/DATA_PENDING/【待 残留
5. 上一节盲检通过：<root>/.review_pass/<上一节>.json 为有效标记，且标记里的 file_sha256
   等于上一节稿件当前的指纹。有效标记只有两种来源：section_gate.py --finalize 签发
   （passed:true + stage:"reviewed" + review 对象），或本脚本的人工放行（manual:true）。
   未通过时 checks 里 blind_review 项带 reason，按固定顺序取值：
   gate_missing（没有标记）、draft_changed（稿件在通过后被改动）、
   review_pending（只过了节门禁，盲检未完成）、legacy_marker（旧版流程留下的标记，不含指纹）
6. 本节系统主检索做过（section_search_done）：Phase 2 的逐节主检索有没有跑过。
   只判「做没做」，**不判「够不够」**——数量归 check3 管，同一根轴不设第二个数字。
   两条证据取 OR：tmp/papers_<节号>.json（合法 JSON 数组且非空）或
   data/search_log.json 里有一条 section == 本节。容器父节自动跳过。

逃生口（--allow-no-search "<理由>"）：本节确实无需系统主检索（引言/展望等）时显式声明。
   仅放行 section_search_done 这一项，其余硬检查照常；理由为空即拒绝放行。放行必留痕：
   往 data/search_log.json 追加一条 waived:true 记录（不新开文件——"这节没做检索、理由是 X"
   天生属于检索台账）。留痕写不进去就不放行。写完之后判据 B 自然命中 → 该节此后永久放行。

逃生口（--allow-manual-review "<理由>"，门禁默认行为不变）：
   盲检子代理不可用（平台无 academic-blind-reviewer / 子代理反复失败）时，才用
   此显式人工放行。仅放行「上一节盲检」这一项，其余硬检查照常。放行必留痕：写
   <root>/.review_pass/<上一节>.json（manual:true+reason+timestamp，能定位稿件时加
   file+file_sha256）并追加 <root>/.review_pass/MANUAL_REVIEW_AUDIT.log；不是静默跳过。
   理由为空即拒绝放行。放行标记带指纹时，稿件再被改动即失效，需再次放行或重新盲检。

降级 warning（不阻断）：
- 缩略词一致：跑 abbreviation_consistency.py 扫 drafts/（重复定义 / 未定义就用 /
  Title 含缩写）。命中只进 warnings 不阻断——这是全稿口径问题，Phase 4 合并前清零即可，
  开写前硬拦会把人堵在门口。脚本缺失/执行失败才 skip(ok=None)，note 写真实原因。

输出：stdout 一行 JSON {"ok":bool,"section":...,"checks":[...],"warnings":[...]}
任一硬检查失败额外打印 PREWRITE_GATE: FAIL + 原因 并 exit 1。
通过时打印 PREWRITE_GATE: PASS（附一句：PASS 仅覆盖形式层，语义正确性未自动核验）。
"""

from __future__ import annotations

import sys as _sys
try:  # Windows GBK 控制台/管道捕获下 UTF-8 防 UnicodeEncodeError
    _sys.stdout.reconfigure(encoding="utf-8")
    _sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PLACEHOLDER_TOKENS = ("CITE_PENDING", "DATA_PENDING", "【待")

# 撰写子代理认键：[@key]（key=gid 或 new:slug）。翻号（state_manager resolve-keys）后草稿里
# 不应再有任何 [@key]——残留即"忘翻号/忘并表"。§4.1-A 节边界机械兜底。
ATKEY_RE = re.compile(r"\[@([A-Za-z0-9:_\-]+)\]")


def _paper_identity(item):
    """与 state_manager._paper_identity 同口径：doi→pmid→title 归一，供 new_refs 并表核验。"""
    doi = str(item.get("doi", "")).strip().lower()
    pmid = str(item.get("pmid", "")).strip()
    title = str(item.get("title", "")).strip().lower()
    if doi:
        return f"doi:{doi}"
    if pmid:
        return f"pmid:{pmid}"
    if title:
        return f"title:{title}"
    return None


DRAFT_NAME_RE = re.compile(r"section_([0-9]+(?:_[0-9]+)*)\.md", re.IGNORECASE)


def _draft_sha256(path):
    """稿件指纹："sha256:" + 稿件字节的 SHA-256 十六进制。读不到返回 None。"""
    try:
        return "sha256:" + hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _locate_prev_draft(root, section, marker):
    """定位某一节的稿件，返回解析后的 Path；定位不到返回 None。

    优先用标记的 file 字段（相对项目根），解析后须在 <root>/drafts/ 内。
    标记没有 file 字段时，在 drafts/ 下找文件名数字段与节号相等的唯一 section_*.md。
    """
    drafts_dir = (Path(root) / "drafts").resolve()
    recorded = marker.get("file") if isinstance(marker, dict) else None
    if isinstance(recorded, str) and recorded.strip():
        candidate = (Path(root) / recorded).resolve()
        try:
            candidate.relative_to(drafts_dir)
        except ValueError:
            return None
        return candidate if candidate.is_file() else None
    try:
        target = [int(part) for part in str(section).split(".")]
    except ValueError:
        return None
    matches = []
    if drafts_dir.is_dir():
        for item in sorted(drafts_dir.iterdir()):
            name_match = DRAFT_NAME_RE.fullmatch(item.name)
            if name_match and item.is_file() \
                    and [int(part) for part in name_match.group(1).split("_")] == target:
                matches.append(item)
    return matches[0] if len(matches) == 1 else None


def _draft_rel(root, draft):
    """稿件相对项目根的正斜杠路径，例如 drafts/section_01_01.md。"""
    return "drafts/" + draft.relative_to((Path(root) / "drafts").resolve()).as_posix()


def _judge_prev_marker(root, prev, marker):
    """按固定顺序判定上一节的通过标记，返回 (是否通过, 未通过原因)。

    通过标记必须与稿件当前内容绑定。标记只写 passed:true 而不带指纹的旧形态不再放行，
    否则稿件在通过后被改动，下一节仍会被放行。
    """
    if not isinstance(marker, dict):
        return False, "gate_missing"
    passed = marker.get("passed") is True
    recorded = marker.get("file_sha256")

    def fingerprint_matches():
        draft = _locate_prev_draft(root, prev, marker)
        return bool(recorded) and draft is not None and _draft_sha256(draft) == recorded

    if passed and marker.get("manual"):
        # 不带指纹的人工放行标记按旧行为放行。
        if not recorded or fingerprint_matches():
            return True, None
        return False, "draft_changed"
    if passed and marker.get("stage") == "reviewed" and isinstance(marker.get("review"), dict):
        return (True, None) if fingerprint_matches() else (False, "draft_changed")
    if marker.get("stage") == "gate_passed":
        return False, "review_pending" if fingerprint_matches() else "draft_changed"
    if passed:
        return False, "legacy_marker"
    return False, "gate_missing"


def _blind_review_hint(prev, reason, draft_rel):
    """上一节盲检未通过时的提示：固定开头，后接原因与下一步命令，末尾是人工放行说明。"""
    draft_arg = draft_rel or "drafts/section_XX_XX.md"
    check_cmd = f"python3 scripts/section_gate.py --section {prev} --file {draft_arg} --root ."
    if reason == "review_pending":
        body = (
            "上一节已过节门禁，盲检未完成。run: python3 scripts/delegate_review.py pack "
            f"--checklist \"[DOD_CHECKLIST]\" --gate section-dod --workdir .review_return/{prev} "
            f"--files {draft_arg} outline.md data/literature_index.json data/synthesis_matrix.json"
            f"，派一个子代理写回裁决后 run: {check_cmd} --finalize --checklist \"[DOD_CHECKLIST]\""
        )
    elif reason == "draft_changed":
        body = f"上一节稿件在通过后被改动，需重跑检查模式与盲检。run: {check_cmd}"
    elif reason == "legacy_marker":
        body = f"上一节的标记来自旧版流程，不含稿件指纹，需重跑检查模式与盲检。run: {check_cmd}"
    else:
        body = f"上一节没有通过标记。run: {check_cmd}"
    return (
        f"previous section {prev!r} blind review not passed ({reason}). {body}"
        "。盲检子代理不可用时由用户裁决后人工放行，加 --allow-manual-review \"<理由>\""
    )


def record_manual_review(root, section, reason, draft=None):
    """逃生口留痕：盲检子代理不可用时对上一节盲检做显式人工放行。

    写 <root>/.review_pass/<section>.json（manual:true）+ 追加审计日志，
    使后续 prewrite_gate 天然通过且全程可追溯。绝非静默跳过。
    能定位稿件时记下 file 与 file_sha256，放行只对这一版稿件有效。
    """
    pass_dir = os.path.join(root, ".review_pass")
    os.makedirs(pass_dir, exist_ok=True)
    ts = datetime.now(timezone.utc).isoformat()
    marker = {"passed": True, "manual": True, "section": section,
              "reason": reason, "timestamp": ts}
    fingerprint = _draft_sha256(draft) if draft is not None else None
    if fingerprint is not None:
        marker["file"] = _draft_rel(root, draft)
        marker["file_sha256"] = fingerprint
    with open(os.path.join(pass_dir, f"{section}.json"), "w", encoding="utf-8") as f:
        json.dump(marker, f, ensure_ascii=False, indent=2)
    with open(os.path.join(pass_dir, "MANUAL_REVIEW_AUDIT.log"), "a", encoding="utf-8") as f:
        f.write(f"{ts}\tsection={section}\tmanual_review_override\treason={reason}\n")


SEARCH_LOG_REL = "data/search_log.json"


def papers_rel(section):
    """判据 A 的相对落点：tmp/papers_<节号点号换下划线>.json（对齐 SKILL.md Phase 2）。"""
    return "tmp/papers_%s.json" % str(section).replace(".", "_")


def _read_text(path):
    """存在且读得出 → 文本；不存在 → None；读不出（权限/IO）→ 抛 OSError。

    errors="replace"：GBK 等非 UTF-8 稿混入时坏字节替换为 U+FFFD 而非抛
    UnicodeDecodeError（ValueError 子类，下游 except OSError 接不住，会裸崩逃逸）。
    """
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def _load_json_array(root, rel, warnings, **loads_kw):
    """读 <root>/<rel> 并要求顶层是 JSON 数组。

    不存在 → None（静默，缺席是常态）；读不出 / 坏 JSON / 顶层不是数组 → None
    且在 warnings 里**指名该文件**（坏文件与不存在必须可区分，静默会让人查不出问题在哪）。
    """
    path = os.path.join(root, rel)
    try:
        text = _read_text(path)
    except OSError as exc:
        warnings.append(f"{rel} 读不出（{exc.strerror or exc}），不计入检索证据")
        return None
    if text is None:
        return None
    try:
        payload = json.loads(text, **loads_kw)
    except json.JSONDecodeError:
        warnings.append(f"{rel} 不是合法 JSON，不计入检索证据（请重跑本节检索或修复该文件）")
        return None
    if not isinstance(payload, list):
        warnings.append(f"{rel} 顶层不是数组，不计入检索证据（逐节检索产物与检索台账都是纯数组）")
        return None
    return payload


def section_search_evidence(root, section, warnings):
    """本节的系统主检索做过没有。返回命中的证据（相对路径字符串）或 None。

    两条判据取 OR（不是 AND，要求两个齐全只会平添误伤），都是既有流程的既有产物、零新落盘：
      A. tmp/papers_<节号>.json：合法 JSON 数组且 len>=1
         （空数组不算——分不清"搜了没留"与"占位存根"，前者该由判据 B 的 n_hits 表达）
      B. data/search_log.json：至少一条 section 等于本节（两侧 strip 后按字符串比）
    只判"做没做"，不判"够不够"：条数多少、条目长什么样一概不看，那是 check3 的轴。
    """
    rows = _load_json_array(root, papers_rel(section), warnings)
    if rows:
        return papers_rel(section)

    # 节号**只认字符串形态**。台账的唯一写入口是 state_manager.py 的 append-search-log
    # （:1352/:1612/:1746），它的 --section 是 argparse 参数、无 type=，落盘必为字符串；
    # 所以 JSON 数字形态只可能来自有人手改这个文件 —— 手改检索日志本身就是绕过流程，
    # 拦掉是对的，不是误伤。
    # ponytail: 若将来真要放宽认数字，别走 float（float("2.10") == 2.1，会把 2.10 串到
    # 2.1 上），只能用 json.loads(..., parse_float=str, parse_int=str) 保 JSON 原文。
    log = _load_json_array(root, SEARCH_LOG_REL, warnings)
    target = str(section).strip()
    for row in log or []:
        # 单条坏数据不该废掉整份台账：不是对象 / section 不是字符串的条目跳过即可。
        if isinstance(row, dict) and isinstance(row.get("section"), str) \
                and row["section"].strip() == target:
            return SEARCH_LOG_REL
    return None


def record_search_waiver(root, section, reason):
    """--allow-no-search 的留痕：往 data/search_log.json 追一条 waived 记录。

    写不进去就抛异常（调用方据此拒绝放行）——放行必留痕，痕留不下就不放行。
    台账损坏时宁可失败也不覆盖重建，避免把用户的检索记录抹掉。
    """
    log_path = os.path.join(root, SEARCH_LOG_REL)
    text = _read_text(log_path)
    if text is None or not text.strip():
        rows = []
    else:
        rows = json.loads(text)          # 坏 JSON → 抛 JSONDecodeError，不覆盖
        if not isinstance(rows, list):
            raise ValueError(f"{SEARCH_LOG_REL} 顶层不是数组，拒绝覆盖重建")
    rows.append({
        "section": str(section),
        "search_query": None,
        "database": None,
        "search_date": datetime.now(timezone.utc).date().isoformat(),
        "n_hits": 0,
        "n_screened": 0,
        "waived": True,
        "waive_reason": reason,
    })
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    tmp = os.path.join(os.path.dirname(log_path), ".search_log.json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=2)
    os.replace(tmp, log_path)


def _load_json(path):
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def load_outline_order(root):
    """从 outline.md 解析「可写小节」id 顺序。

    只纳入真正可写的小节（带子编号，如 1.1 / 2.3）。其余标题一律不计入顺序链：
    - 章级标题（纯 `1`/`2`，来自 `### 1. Introduction`）——否则第一个小节 1.1
      的「上一节」会被误判成章标题 `1`，而 `1` 永不进 completed_sections → 1.1 卡死；
    - 配置段标题（`## Parameters`/`## Outline (...)` 等模板里的非小节标题）——
      否则它们会混进顺序链，同样污染第一个可写小节的「上一节」判定。
    这样 outline 模板下 order = ['1.1','1.2','2.1',...]，1.1 即第一个、idx==0 放行。
    正则兼容三级 X.Y 与四级 X.Y.Z（`2.1.1` 不被截成 `2.1`）。层级由 section_id 段数
    推得：level = section_id.count('.')+2（`2.1`=三级、`2.1.1`=四级）。
    """
    path = os.path.join(root, "outline.md")
    if not os.path.exists(path):
        return []
    subsection_pattern = re.compile(r"^(\d+(?:\.\d+)+)\b")
    order = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    for line in lines:
        m = re.match(r"^(##+)\s+(.*)$", line)
        if not m:
            continue
        title = m.group(2).strip()
        if not title:
            continue
        sub_match = subsection_pattern.match(title)
        if sub_match:
            order.append(sub_match.group(1))
    return order


def load_project_state(root):
    """读取 <root>/state.json；缺失或非对象返回空 dict。"""
    payload = _load_json(os.path.join(root, "state.json"))
    return payload if isinstance(payload, dict) else {}


def is_polish_mode(state):
    """当且仅当 state.json['mode'] == 'polish' 时返回 True。"""
    if not isinstance(state, dict):
        return False
    return str(state.get("mode", "")).strip().lower() == "polish"


def is_keep_section(state, section):
    """判断 section 在 state.json 中是否标记为原稿保留节（keep）。

    兼容合法状态表示：
    - keep_sections: ["1.1", ...]
    - section_status / section_actions: {"1.1": "keep"} 或 {"1.1": {"status"|"action": "keep"}}
    - sections: dict 或 list([{"id"|"section"|"section_id": "1.1", "status"|"action": "keep"}])
    """
    if not isinstance(state, dict):
        return False
    target = str(section).strip()
    if not target:
        return False

    def _entry_is_keep(val):
        if isinstance(val, str):
            return val.strip().lower() == "keep"
        if isinstance(val, dict):
            return (
                str(val.get("status", "")).strip().lower() == "keep"
                or str(val.get("action", "")).strip().lower() == "keep"
            )
        return False

    keep_list = state.get("keep_sections")
    if isinstance(keep_list, list) and _section_matches(target, keep_list):
        return True

    for map_key in ("section_status", "section_actions"):
        mapping = state.get(map_key)
        if isinstance(mapping, dict):
            for k, v in mapping.items():
                if str(k).strip() == target and _entry_is_keep(v):
                    return True

    sections_field = state.get("sections")
    if isinstance(sections_field, dict):
        for k, v in sections_field.items():
            if str(k).strip() == target and _entry_is_keep(v):
                return True
    elif isinstance(sections_field, list):
        for item in sections_field:
            if not isinstance(item, dict):
                continue
            sid = str(
                item.get("id") or item.get("section") or item.get("section_id") or ""
            ).strip()
            if sid == target and _entry_is_keep(item):
                return True

    return False


def completed_sections(root):
    payload = load_project_state(root)
    done = payload.get("completed_sections")
    if isinstance(done, list):
        return [str(s) for s in done]
    return []


def _section_matches(section, section_list):
    if not isinstance(section_list, list):
        return False
    target = str(section).strip()
    for s in section_list:
        if str(s).strip() == target:
            return True
    return False


def matrix_rows_for_section(root, section):
    """统计 synthesis_matrix.json 中归属本 section 的条目数。"""
    for rel in ("data/synthesis_matrix.json", "data/literature_matrix.json"):
        payload = _load_json(os.path.join(root, rel))
        rows = payload if isinstance(payload, list) else None
        if rows is None and isinstance(payload, dict):
            for key in ("synthesis_matrix", "literature_matrix", "matrix", "rows"):
                if isinstance(payload.get(key), list):
                    rows = payload[key]
                    break
        if not rows:
            continue
        count = 0
        for row in rows:
            if not isinstance(row, dict):
                continue
            if (_section_matches(section, row.get("related_sections"))
                    or _section_matches(section, row.get("sections"))
                    or str(row.get("section_id", "")).strip() == str(section).strip()
                    or str(row.get("section", "")).strip() == str(section).strip()):
                count += 1
        if count > 0:
            return count
    return 0


def draft_files(root):
    d = os.path.join(root, "drafts")
    if not os.path.isdir(d):
        return []
    return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".md"))


def abbreviation_check(root, warnings):
    """跑同目录的 abbreviation_consistency.py 扫 drafts/，结果落进 checks 的一项。

    降级 warning 档（不进 failures）：缩略语一致性是全稿口径（B3 全文统一），
    到 Phase 4 统一清零即可；开写前硬拦会把人堵在门口，而问题多半出在别的节。
    "本项没跑成"一律 ok=None 且 note 写真实原因：脚本缺失、subprocess 异常，
    以及检查器自身故障（exit 2，依赖断裂等）——都不是稿件问题，不能反着说成
    "未通过、必须清零"（SPEC-round17 P6b）。
    """
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "abbreviation_consistency.py")
    if not os.path.isfile(script):
        return {"name": "abbreviation", "ok": None,
                "note": f"abbreviation_consistency.py not found at {script}; skip"}
    drafts_dir = os.path.join(root, "drafts")
    try:
        proc = subprocess.run(
            [sys.executable or "python3", script, "--drafts-dir", drafts_dir],
            capture_output=True, text=True, timeout=120,
            encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as exc:
        return {"name": "abbreviation", "ok": None,
                "note": f"abbreviation_consistency.py 执行失败({exc.__class__.__name__}: {exc}); skip"}
    detail = (proc.stdout + proc.stderr).strip()
    if proc.returncode == 0:
        return {"name": "abbreviation", "ok": True, "detail": detail}
    if proc.returncode == 2:
        # exit 2 = 检查器自身坏了（依赖断裂等，见 abbreviation_consistency.py 头部约定）。
        # 这是"本项检查未执行"，不是"稿子没过检查"——说成"未通过、必须清零"会让用户
        # 去翻稿子找根本不存在的缩写问题。同 ok=None 档：可见但不阻断（检查器坏了
        # 不该比检查本身还严，本项发现真问题时也只是 warning）。
        note = (f"缩略语一致性本项检查未执行（检查器故障，非稿件问题）：{detail}")
        warnings.append(note)
        return {"name": "abbreviation", "ok": None, "note": note}
    warnings.append(
        f"缩略语一致性未通过（不阻断开写，Phase 4 合并前必须清零）：{detail}")
    return {"name": "abbreviation", "ok": False, "detail": detail}


def scan_placeholders(files):
    hits = []
    for fp in files:
        try:
            with open(fp, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()
        except OSError:
            continue
        for token in PLACEHOLDER_TOKENS:
            if token in content:
                hits.append((os.path.basename(fp), token))
    return hits


def main():
    parser = argparse.ArgumentParser(
        description="review-writing 开写前置闸门：上一节完成/大纲/文献矩阵/占位符硬检查。"
    )
    parser.add_argument("--section", required=True, help="section id，例如 2.1")
    parser.add_argument("--root", required=True, help="project root")
    parser.add_argument(
        "--allow-manual-review", default=None, metavar="REASON",
        help="逃生口：盲检子代理不可用时，对上一节盲检做显式人工放行（附非空理由）。"
             "仅放行盲检项，其余硬检查照常；会写 <root>/.review_pass/<prev>.json(manual) "
             "并追加 MANUAL_REVIEW_AUDIT.log 留痕。不传则门禁默认行为不变（缺盲检标记即硬拦）。")
    parser.add_argument(
        "--allow-no-search", default=None, metavar="REASON",
        help="逃生口：本节确实无需系统主检索（引言/展望等）时显式声明（附非空理由）。"
             "仅放行 section_search_done 这一项，其余硬检查照常；会往 data/search_log.json "
             "追加一条 waived 记录留痕，此后该节永久放行。留痕写不进去则不放行。")
    args = parser.parse_args()

    root = os.path.abspath(args.root)
    section = str(args.section)
    checks = []
    warnings = []
    failures = []

    if not os.path.isdir(root):
        print(f"PREWRITE_GATE: FAIL root not a directory: {root}")
        print(json.dumps({"ok": False, "section": section, "checks": [],
                          "warnings": []}, ensure_ascii=False))
        return 1

    state = load_project_state(root)
    polish_mode = is_polish_mode(state)

    # ---- check 2: 大纲就位 ----
    order = load_outline_order(root)
    if not order:
        failures.append("outline.md missing or has no section headings")
        checks.append({"name": "outline", "ok": False})
    elif section not in order:
        failures.append(f"section {section!r} not found in outline.md")
        checks.append({"name": "outline", "ok": False})
    else:
        checks.append({"name": "outline", "ok": True})

    # ---- check 1: 上一节完成 ----
    if order and section in order:
        idx = order.index(section)
        if idx == 0:
            checks.append({"name": "prev_section_done", "ok": True, "note": "first section, skip"})
        else:
            prev = order[idx - 1]
            done = prev in completed_sections(root)
            if done:
                checks.append({"name": "prev_section_done", "ok": True, "prev": prev})
            else:
                failures.append(f"previous section {prev!r} not in completed_sections")
                checks.append({"name": "prev_section_done", "ok": False, "prev": prev})
    else:
        checks.append({"name": "prev_section_done", "ok": False, "note": "no outline order"})

    # ---- check: 上一节盲检通过并落盘（硬） ----
    if order and section in order and order.index(section) > 0:
        prev = order[order.index(section) - 1]
        pass_path = os.path.join(root, ".review_pass", f"{prev}.json")
        marker = _load_json(pass_path)
        review_ok, review_reason = _judge_prev_marker(root, prev, marker)
        if review_ok:
            chk = {"name": "blind_review", "ok": True, "prev": prev}
            if marker.get("manual"):
                chk["manual"] = True
                warnings.append(
                    f"section {prev!r} 盲检为人工放行(manual override, reason={marker.get('reason', '')!r})；"
                    f"语义正确性未经独立盲检核验")
            checks.append(chk)
        elif polish_mode and is_keep_section(state, prev):
            checks.append({
                "name": "blind_review",
                "ok": True,
                "prev": prev,
                "skipped": True,
                "reason": "polish_mode",
                "note": "keep section exempt in polish mode",
            })
        elif args.allow_manual_review is not None:
            reason = (args.allow_manual_review or "").strip()
            if not reason:
                failures.append(
                    "--allow-manual-review 需附非空理由（谁放行、为何盲检子代理不可用）")
                checks.append({"name": "blind_review", "ok": False, "prev": prev,
                               "reason": review_reason})
            else:
                # 既有标记的 file 可能已失效（稿件改名等），定位不到时退回按节号查找。
                prev_draft = (_locate_prev_draft(root, prev, marker)
                              or _locate_prev_draft(root, prev, None))
                record_manual_review(root, prev, reason, prev_draft)
                warnings.append(
                    f"section {prev!r} 盲检由 --allow-manual-review 人工放行；已留痕 "
                    f".review_pass/{prev}.json + .review_pass/MANUAL_REVIEW_AUDIT.log；"
                    f"语义正确性未经独立盲检核验")
                checks.append({"name": "blind_review", "ok": True, "prev": prev, "manual": True})
        else:
            prev_draft = (_locate_prev_draft(root, prev, marker)
                          or _locate_prev_draft(root, prev, None))
            failures.append(_blind_review_hint(
                prev, review_reason, _draft_rel(root, prev_draft) if prev_draft else None))
            checks.append({"name": "blind_review", "ok": False, "prev": prev,
                           "reason": review_reason})
    else:
        checks.append({"name": "blind_review", "ok": True, "note": "first section, N/A"})

    # ---- check（§4.1-A 新增）：上一节 new_refs 已并表核验 + 全草稿无残留 [@key] ----
    # 忘并表/忘核验/忘翻号 → exit≠0。硬要求10 的节边界机械兜底，独立于其它检查照跑。
    #  A1：上一节 .write_return 的 new_refs 每条身份都能命中 verified 文献条目（0 未并表/未核验）；
    #      文件缺失+草稿无残留 [@ = 合法（白名单节主会话就地写、天然无 return）；坏 JSON=账本损坏一律 FAIL。
    #  A2：任意草稿残留 [@key] = 忘跑 resolve-keys → FAIL。
    if order and section in order and order.index(section) > 0:
        prev = order[order.index(section) - 1]
        lit = _load_json(os.path.join(root, "data", "literature_index.json"))
        verified_idents = ({_paper_identity(e) for e in lit
                            if isinstance(e, dict) and e.get("verified", True)}
                           if isinstance(lit, list) else set())
        verified_idents.discard(None)
        # A2：残留 [@key]（全草稿）
        residual = []
        for fp in draft_files(root):
            try:
                with open(fp, "r", encoding="utf-8", errors="replace") as f:
                    residual += [(os.path.basename(fp), k) for k in ATKEY_RE.findall(f.read())]
            except OSError:
                continue
        if residual:
            for fn, k in residual:
                failures.append(f"上一节残留未翻号新键: [@{k}] in {fn}（先跑 state_manager resolve-keys）")
            checks.append({"name": "prev_residual_new_key", "ok": False})
        else:
            checks.append({"name": "prev_residual_new_key", "ok": True})
        # A1：上一节 new_refs 并表核验
        ret_path = os.path.join(root, f".write_return_{prev}.json")
        if os.path.exists(ret_path):
            ret = _load_json(ret_path)
            if ret is None:
                failures.append(
                    f"上一节 new_refs 未并表/未核验: {prev} 的 .write_return 损坏，无法核验并表")
                checks.append({"name": "prev_new_refs_merged", "ok": False, "prev": prev})
            else:
                unmerged = [nr.get("key", "") for nr in (ret.get("new_refs") or [])
                            if _paper_identity(nr) not in verified_idents]
                if unmerged:
                    for k in unmerged:
                        failures.append(f"上一节 new_refs 未并表/未核验: {k}")
                    checks.append({"name": "prev_new_refs_merged", "ok": False, "prev": prev})
                else:
                    checks.append({"name": "prev_new_refs_merged", "ok": True, "prev": prev})
        else:
            # 缺 return + 无残留 [@ → 合法（白名单主会话就地写）；有残留已在 A2 拦。
            checks.append({"name": "prev_new_refs_merged", "ok": True, "prev": prev,
                           "note": "no .write_return (main-session-wrote); N/A"})
    else:
        checks.append({"name": "prev_new_refs_merged", "ok": True, "note": "first section; N/A"})

    # ---- check 3: 素材就位（本 section 文献矩阵按层级硬地板，只卡叶子） ----
    # 层级：level = section_id.count('.')+2（`2.1`=三级=3、`2.1.1`=四级=4）。
    # 硬地板 floor={3:6,4:3}，其余层级=1；容器父节（order 里有更深子节）放宽到 1。
    # 软目标 三级≥10 / 四级≥5，不达只进 warnings 不阻断（仅叶子节）。
    n_rows = matrix_rows_for_section(root, section)
    level = section.count(".") + 2
    is_container = any(s != section and s.startswith(section + ".") for s in order)
    floor = 1 if is_container else {3: 6, 4: 3}.get(level, 1)
    if n_rows >= floor:
        chk = {"name": "literature_matrix", "ok": True, "rows": n_rows,
               "level": level, "floor": floor}
        if is_container:
            chk["container"] = True
        soft_target = {3: 10, 4: 5}.get(level)
        if soft_target and not is_container and n_rows < soft_target:
            warnings.append(
                f"section {section!r}(level {level}) 文献 {n_rows} 条 < 软目标 {soft_target}；"
                f"建议补足以保证综述覆盖度（不阻断）")
        checks.append(chk)
    elif polish_mode:
        checks.append({
            "name": "literature_matrix",
            "ok": True,
            "rows": n_rows,
            "level": level,
            "floor": floor,
            "skipped": True,
            "reason": "polish_mode",
        })
    else:
        failures.append(
            f"section {section!r}(level {level}) 文献矩阵仅 {n_rows} 条 < 硬地板 {floor}")
        checks.append({"name": "literature_matrix", "ok": False, "rows": n_rows,
                       "level": level, "floor": floor})

    # ---- check 6: 本节系统主检索做过（section_search_done） ----
    # 只判"做没做"，数量归上面的 check3 —— 同一根轴两个数字，用户不知道该信哪个。
    if is_container:
        checks.append({"name": "section_search_done", "ok": True, "note": "container; N/A"})
    else:
        evidence = section_search_evidence(root, section, warnings)
        if evidence:
            checks.append({"name": "section_search_done", "ok": True, "evidence": evidence})
        elif polish_mode:
            checks.append({
                "name": "section_search_done",
                "ok": True,
                "skipped": True,
                "reason": "polish_mode",
            })
        elif args.allow_no_search is not None:
            reason = (args.allow_no_search or "").strip()
            if not reason:
                failures.append("--allow-no-search 需附非空理由（说明本节为何无需系统主检索）")
                checks.append({"name": "section_search_done", "ok": False})
            else:
                try:
                    record_search_waiver(root, section, reason)
                except (OSError, ValueError) as exc:
                    # 放行必留痕；痕留不下就不放行（与"审计失败不改变决策"方向相反，有意为之：
                    # 那边审计是旁证，这边留痕是放行的对价）。
                    failures.append(
                        f"本节系统主检索无证据，且 --allow-no-search 的留痕写不进 "
                        f"{SEARCH_LOG_REL}（{exc}）；留痕失败不放行")
                    checks.append({"name": "section_search_done", "ok": False})
                else:
                    warnings.append(
                        f"section {section!r} 本节按无需检索放行（理由：{reason}）；已留痕 "
                        f"{SEARCH_LOG_REL}（waived=true），此后该节不必再带本参数。"
                        f"本项只表示无需系统主检索，不代表文献充分性已核验")
                    checks.append({"name": "section_search_done", "ok": True, "waived": True})
        else:
            failures.append(
                f"本节系统主检索无证据：section {section!r} 既没有 {papers_rel(section)}，"
                f"{SEARCH_LOG_REL} 里也没有归属本节的检索记录。两条出路："
                f"①补跑 Phase 2 的逐节系统主检索（本节各落一份 {papers_rel(section)}，"
                f"并跑 state_manager.py append-search-log --section {section} … 记台账）；"
                f"②本节确实无需检索（引言/展望等）时加 --allow-no-search \"<理由>\" 显式声明"
                f"（一次声明、留痕后该节永久放行）")
            checks.append({"name": "section_search_done", "ok": False})

    # ---- check 4: 占位符清零（drafts） ----
    placeholder_hits = scan_placeholders(draft_files(root))
    if placeholder_hits:
        detail = ", ".join(f"{fn}:{tok}" for fn, tok in placeholder_hits)
        failures.append(f"unresolved placeholders: {detail}")
        checks.append({"name": "placeholders", "ok": False, "detail": detail})
    else:
        checks.append({"name": "placeholders", "ok": True})

    # ---- 缩略词一致（降级 warning，不阻断） ----
    checks.append(abbreviation_check(root, warnings))

    ok = not failures
    print(json.dumps({"ok": ok, "section": section, "checks": checks,
                      "warnings": warnings}, ensure_ascii=False))
    if not ok:
        for reason in failures:
            print(f"PREWRITE_GATE: FAIL {reason}")
        return 1
    print("PREWRITE_GATE: PASS — 仅覆盖形式层（上一节完成/大纲/文献矩阵/占位符/盲检标记存在），"
          "语义正确性未自动核验")
    return 0


if __name__ == "__main__":
    sys.exit(main())
