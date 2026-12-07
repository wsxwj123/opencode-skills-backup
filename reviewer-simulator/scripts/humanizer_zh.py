#!/usr/bin/env python3
"""Anti-AI Chinese style checks for nsfc-proposal."""

from __future__ import annotations

import sys as _sys

try:
    _sys.stdout.reconfigure(encoding="utf-8")
    _sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import argparse
import json
import re
from pathlib import Path

# round25 起共用正则条目收编进共享真源 scripts/ai_cliche_terms.py（vendored，开发
# 真源 _shared/，契约 .devflow/INTERFACE-round25.md）。rsim 不消费 EFFECTIVE_* 词表
# （本家没有套话字符串表），只取具名正则条目与 VAGUE_TABLE。
from ai_cliche_terms import (VAGUE_TABLE,  # noqa: E402
                             P_NOT_BUT, P_NOT_ONLY_BUT_ALSO, P_FILLER_NOTE, P_FILLER_POINT,
                             P_OVERSTATEMENT, P_GENERIC_SIGNIFICANCE, P_NEWS_STYLE,
                             P_HOLLOW_VERB, P_HYPERBOLE, P_PARALLELISM,
                             P_RHETORICAL_Q, P_LEADING_Q,
                             RSIM_TEMPLATE_TRANSITION, RSIM_AI_TRANSITION,
                             RSIM_METAPHOR_NOUN4)

# 条目改由共享真源具名常量拼装（内容逐字节同前）。🔴 排列顺序是本家口径：
# issues 数组顺序可观测，与 nsfc-proposal 的排列**不同是有意的**，不许对齐。
# 机械过渡两条在本家 1 次即 ERROR；nsfc 同正则走 OVERUSE ≥3 阈值（PLAN D10 有意差异）。
BANNED_PATTERNS = [
    # 禁用句式（AI模板句）
    P_NOT_BUT, P_NOT_ONLY_BUT_ALSO, P_FILLER_NOTE, P_FILLER_POINT,
    # 空洞修饰词
    P_OVERSTATEMENT, P_GENERIC_SIGNIFICANCE,
    # 新闻体/套话；空洞动词
    P_NEWS_STYLE, P_HOLLOW_VERB,
    # 机械过渡（本家 1 次即 ERROR）
    RSIM_TEMPLATE_TRANSITION, RSIM_AI_TRANSITION,
    # 禁用修辞：比喻（本家只 4 词名词式；nsfc 是动词式 8 词 + 名词式 12 词，D11 未裁决）
    RSIM_METAPHOR_NOUN4,
    # 禁用修辞：夸张；排比（"...是A，是B，更是C"）
    P_HYPERBOLE, P_PARALLELISM,
    # 禁用修辞：反问；设问
    P_RHETORICAL_Q, P_LEADING_Q,
]

# 6 条与 nsfc-proposal 逐字节共用，改由共享真源 VAGUE_TABLE 取。
VAGUE_PATTERNS = list(VAGUE_TABLE)

BULLET_PATTERNS = [
    (r"^\s*[\-\*•]\s", "bullet_list", "改为段落叙述"),
    (r"^\s*\d+[\.)]\s", "numbered_list", "改为段落叙述"),
    (r"^\s*[（\(][一二三四五六七八九十\d]+[）\)]", "cn_numbered_list", "改为段落叙述"),
]

# ── 新增三项检查 ──────────────────────────────────────────────────────────

# B1：装饰性破折号（——用于停顿/补充/强调，而非化学名称连字符）
# 匹配中文"——"前后有文字内容（即不是列表/标题边界），排除行首破折号（标题装饰）。
# 检测策略：——前面有中文字符，视为装饰性停顿
DASH_PATTERN = (
    r"[一-鿿\w][^。！？\n]{0,40}——[^。！？\n]{1,}",
    "decorative_dash",
    "删除——，改写为完整句子或分号连接",
)

# B2：scare quotes（引号包裹非术语短语暗示新概念或反讽）
# 使用纯 ASCII 码点转义常量定义中文弯引号，防止编辑期被意外替换为半角引号。
_CN_LQUOTE = "\u201c"
_CN_RQUOTE = "\u201d"
SCARE_QUOTE_PATTERN = (
    rf'(?<!即)(?<!称为)(?<!叫做)(?:"[\u4e00-\u9fff]{{2,8}}"|{_CN_LQUOTE}[\u4e00-\u9fff]{{2,8}}{_CN_RQUOTE})',
    "scare_quotes",
    "直接使用术语，或用 X（英文 Y）格式首次定义。反讽表达请改用直陈句。若属引用原文，请将引号紧接在原文写道、作者称、图1标注为等回引词之后",
)

# B3：解释性冒号（"概念：解释"装饰句式）
# 合法冒号：比例（3:1）、列表引导（以下几点：）、标题后（结论：）、时间（08:00）
# 检测：冒号前有2-10个中文字（非数字），冒号后紧跟中文正文（非换行/列表）
# 排除：行尾冒号（列表引导）、数字前（时间/比例）
EXPLANATORY_COLON_PATTERN = (
    r"[一-鿿]{2,10}：[一-鿿][^：\n]{5,}",
    "explanatory_colon",
    "将'概念：解释'改为'概念是指X'或融入句子，冒号仅用于列表引导/标题/比例",
)

# 审稿报告明确规定的结构化标签前缀（命中这些标签前缀的冒号豁免 explanatory_colon）
REVIEW_LABEL_PREFIXES = frozenset(
    {
        "位置",
        "问题描述",
        "证据锚点",
        "根源质询",
        "作者应对方案",
        "修改建议",
        "致命问题",
        "核心问题",
        "次要建议",
        "综合建议",
        "审稿结论",
    }
)

_SENTENCE_BREAK_RE = re.compile(r"[。！？!?]")
_TRAILING_CN_RE = re.compile(r"([\u4e00-\u9fff]+)$")

# 紧邻左引号前允许的间隔字符（可选单个冒号加零至多个水平空白）
_QUOTE_GAP = r"(?:[：:])?[ \t]*"

# 四类精确紧邻回引前缀
_SUBJECT_DIRECT_QUOTE_RE = re.compile(
    r"(?:原文|稿件|正文|文中|作者|摘要|引言|方法|结果|讨论|图注|表注|脚注|标题|结论)"
    r"(?:中|里|处|仅|明确|直接)?"
    r"(?:写到|写道|写为|写作|写着|写明|称|标注为|标示为|表述为|定义为|标为|标注|标示|记为|记作|列为)"
    + _QUOTE_GAP
    + r"$"
)
_BARE_DIRECT_QUOTE_RE = re.compile(
    r"(?:引自|摘自|原话为|原文为|原句为|原词为|字样为|写作|写为|写到|写道|记为|标注为|表述为|定义为|标为)"
    + _QUOTE_GAP
    + r"$"
)
_FIG_TABLE_DIRECT_QUOTE_RE = re.compile(
    r"(?:[主附]?[图表]\s*(?:[SＳ]?\d+|[一二三四五六七八九十]+)|图注|表注|图例|表头)"
    r"(?:中|里|内|标题|注)?"
    r"(?:标注为|标示为|显示为|标为|标注|标示|写为|写到|写道|称|记为|列为)"
    + _QUOTE_GAP
    + r"$"
)
_EVIDENCE_HEAD_DIRECT_QUOTE_RE = re.compile(
    r"^\s*(?:[\-\*•\d\.、（）\(\)【】\[\]]+\s*)*证据锚点" + _QUOTE_GAP + r"$"
)
_COORDINATED_PREV_QUOTE_RE = re.compile(
    rf'(?:"[^"\n]+"|{_CN_LQUOTE}[^{_CN_RQUOTE}\n]+{_CN_RQUOTE})'
    r"[ \t]*(?:与|和|及|或|、|改为|混用为|替换为)[ \t]*$"
)


def _is_review_label_colon(before_colon: str) -> bool:
    """判断冒号前紧邻的完整中文词段是否属于审稿报告规定的结构化标签前缀。"""
    m = _TRAILING_CN_RE.search(before_colon)
    return bool(m and m.group(1) in REVIEW_LABEL_PREFIXES)


def _is_direct_citation_prefix(line: str, sent_start: int, rel_start: int) -> bool:
    """递归判断单句内紧邻左引号之前是否命中四类精确回引前缀或并列回引链。"""
    if rel_start <= 0:
        return False
    if sent_start == 0 and _EVIDENCE_HEAD_DIRECT_QUOTE_RE.match(line[:rel_start]):
        return True
    before_in_sent = line[sent_start:rel_start]
    if (
        _SUBJECT_DIRECT_QUOTE_RE.search(before_in_sent)
        or _BARE_DIRECT_QUOTE_RE.search(before_in_sent)
        or _FIG_TABLE_DIRECT_QUOTE_RE.search(before_in_sent)
    ):
        return True
    m_prev = _COORDINATED_PREV_QUOTE_RE.search(before_in_sent)
    if m_prev:
        prev_rel_start = sent_start + m_prev.start()
        if prev_rel_start < rel_start:
            return _is_direct_citation_prefix(line, sent_start, prev_rel_start)
    return False


def _is_quote_citation_context(text: str, start: int, end: int) -> bool:
    """判断引号命中是否处于同一单句内的紧邻原文回引语境。"""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end == -1:
        line_end = len(text)
    line = text[line_start:line_end]
    rel_start = start - line_start

    sent_start = 0
    for sep in _SENTENCE_BREAK_RE.finditer(line, 0, rel_start):
        sent_start = sep.end()
    return _is_direct_citation_prefix(line, sent_start, rel_start)


def scan_text(text: str, allow_lists: bool = False) -> dict:
    issues = []

    for pattern, code, suggestion in BANNED_PATTERNS:
        for m in re.finditer(pattern, text):
            issues.append(
                {
                    "severity": "ERROR",
                    "code": code,
                    "span": [m.start(), m.end()],
                    "text": m.group(0),
                    "suggestion": suggestion,
                }
            )

    for pattern, code, suggestion in VAGUE_PATTERNS:
        for m in re.finditer(pattern, text):
            issues.append(
                {
                    "severity": "WARNING",
                    "code": code,
                    "span": [m.start(), m.end()],
                    "text": m.group(0),
                    "suggestion": suggestion,
                }
            )

    if not allow_lists:
        for i, line in enumerate(text.splitlines(), 1):
            for pattern, code, suggestion in BULLET_PATTERNS:
                if re.search(pattern, line):
                    issues.append(
                        {
                            "severity": "WARNING",
                            "code": code,
                            "line": i,
                            "text": line.strip(),
                            "suggestion": suggestion,
                        }
                    )

    # B1：装饰性破折号（硬门禁，禁止使用：severity=ERROR，命中即阻断）
    for m in re.finditer(DASH_PATTERN[0], text):
        issues.append(
            {
                "severity": "ERROR",
                "code": DASH_PATTERN[1],
                "span": [m.start(), m.end()],
                "text": m.group(0),
                "suggestion": DASH_PATTERN[2],
            }
        )

    # B2：scare quotes（硬门禁，禁止使用：severity=ERROR，命中即阻断；豁免明确原文回引语境短引）
    for m in re.finditer(SCARE_QUOTE_PATTERN[0], text):
        if _is_quote_citation_context(text, m.start(), m.end()):
            continue
        issues.append(
            {
                "severity": "ERROR",
                "code": SCARE_QUOTE_PATTERN[1],
                "span": [m.start(), m.end()],
                "text": m.group(0),
                "suggestion": SCARE_QUOTE_PATTERN[2],
            }
        )

    # B3：解释性冒号（跳过行首标题、数字比例与审稿报告结构化标签前缀）
    colon_rx = re.compile(EXPLANATORY_COLON_PATTERN[0])
    for i, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        # 排除：标题行（以#开头）、纯列表/表格行、行尾冒号（列表引导）
        if stripped.startswith("#") or stripped.endswith("：") or stripped.endswith(":"):
            continue
        pos = 0
        while pos < len(stripped):
            m = colon_rx.search(stripped, pos)
            if not m:
                break
            colon_idx = m.start() + m.group(0).index("：")
            before_colon = stripped[:colon_idx]
            # 排除数字比例（如 3：1）、时间格式及审稿报告结构化标签前缀
            if re.search(r"\d$", before_colon) or _is_review_label_colon(before_colon):
                pos = colon_idx + 1
                continue
            issues.append(
                {
                    "severity": "ERROR",
                    "code": EXPLANATORY_COLON_PATTERN[1],
                    "line": i,
                    "span": [m.start(), m.end()],
                    "text": m.group(0),
                    "suggestion": EXPLANATORY_COLON_PATTERN[2],
                }
            )
            pos = m.end()

    return {"count": len(issues), "issues": issues}


def _count_cn_chars(s: str) -> int:
    """计算字符串中中文字符数（用于句长硬上限判断）。"""
    return sum(1 for c in s if "一" <= c <= "鿿")


def rhythm_check(text: str) -> dict:
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    issues = []
    openers = []

    for idx, para in enumerate(paragraphs, 1):
        sents = [s for s in re.split(r"[。！？!?]", para) if s.strip()]
        lens = [len(s.strip()) for s in sents]

        # ── 中文句长硬上限（≤50 中文字符）────────────────────────────────
        for sent_idx, sent in enumerate(sents, 1):
            cn_len = _count_cn_chars(sent)
            if cn_len > 50:
                issues.append(
                    {
                        "paragraph": idx,
                        "sentence": sent_idx,
                        "type": "cn_sentence_too_long",
                        "cn_chars": cn_len,
                        "text": sent.strip()[:60] + ("…" if len(sent.strip()) > 60 else ""),
                        "suggestion": "中文单句超50字，拆分为两句或精简从句（目标≤50中文字符）",
                    }
                )

        # ── 连续3句长度差异 <5字（节奏单调）────────────────────────────
        for j in range(len(lens) - 2):
            window = lens[j : j + 3]
            if max(window) - min(window) < 5:
                issues.append({"paragraph": idx, "type": "flat_rhythm", "window": [j + 1, j + 3]})
        openers.append(para[:12])

    for i in range(len(openers) - 1):
        if openers[i] and openers[i] == openers[i + 1]:
            issues.append({"paragraph": i + 1, "type": "repeated_opener", "next_paragraph": i + 2, "text": openers[i]})

    return {"count": len(issues), "issues": issues}


def fix_suggest(text: str, allow_lists: bool = False) -> dict:
    scan = scan_text(text, allow_lists=allow_lists)
    suggestions = []
    for i in scan["issues"]:
        suggestions.append(
            {
                "code": i["code"],
                "original": i.get("text", ""),
                "suggestion": i.get("suggestion", ""),
            }
        )
    return {"count": len(suggestions), "suggestions": suggestions}


def scan_file(path: Path, allow_lists: bool = False) -> dict:
    text = path.read_text(encoding="utf-8")
    return {
        "path": str(path),
        "scan": scan_text(text, allow_lists=allow_lists),
        "rhythm": rhythm_check(text),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan")
    p_scan.add_argument("path")
    p_scan.add_argument("--allow-lists", action="store_true")

    p_scan_all = sub.add_parser("scan-all")
    p_scan_all.add_argument("sections_dir", nargs="?", default="sections")
    p_scan_all.add_argument("--allow-lists", action="store_true")

    p_fix = sub.add_parser("fix-suggest")
    p_fix.add_argument("path")
    p_fix.add_argument("--allow-lists", action="store_true")

    p_rhythm = sub.add_parser("rhythm-check")
    p_rhythm.add_argument("path")

    args = parser.parse_args()

    if args.cmd == "scan":
        print(json.dumps(scan_file(Path(args.path), allow_lists=args.allow_lists), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "scan-all":
        out = []
        for p in sorted(Path(args.sections_dir).glob("*.md")):
            allow = args.allow_lists or p.name.startswith("P3_3") or p.name.startswith("P3_4") or p.name.startswith("P4_")
            out.append(scan_file(p, allow_lists=allow))
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "fix-suggest":
        text = Path(args.path).read_text(encoding="utf-8")
        print(json.dumps(fix_suggest(text, allow_lists=args.allow_lists), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "rhythm-check":
        text = Path(args.path).read_text(encoding="utf-8")
        print(json.dumps(rhythm_check(text), ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
