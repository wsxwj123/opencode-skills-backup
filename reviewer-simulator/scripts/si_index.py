#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""独立补充材料（Supplementary Information, SI）解析与主文交叉核验脚本。

用途：
  1. 解析 SI 文件（.md / .markdown / .txt / .docx），抽取：
     - 章节标题列表（sections，含 is_methods 布尔标记，识别 Supplementary Methods / 补充方法 / Protocol 等）；
     - 附图列表（figures，统一归一化为 Figure S{N}）；
     - 附表列表（tables，统一归一化为 Table S{N}）。
  2. 若同时传入 --manuscript，扫描主文对 SI 附图/附表与补充方法的引用，
     与 SI 实际清单做差集比对，输出：
     - missing_in_si：主文引用但 SI 中不存在的项（例如 Figure S99 / Table S5）；
     - si_methods_missing：主文指向补充方法但 SI 中未发现方法小节。
  3. 在 <project-root>/supplementary_index.json 写入结构化 JSON，
     并在 stdout 输出一行摘要 JSON。

依赖：
  仅依赖 Python 标准库；仅在输入 .docx 文件时惰性导入 python-docx。
  纯 .md / .txt 流程零第三方依赖，且不修改/不依赖共享文件 manuscript_index.py。

CLI:
  python3 scripts/si_index.py --supplementary <si.md|si.docx> --project-root <dir> [--manuscript <main.md|main.docx>]

输入要求：
  文本文件须为 UTF-8（带不带 BOM 都可以）；脚本不自动尝试 GBK 等其他编码。

退出码：
  0 = 正常完成
  2 = 失败。包括输入参数错误、文件缺失或格式不支持、解析失败、文本非 UTF-8、
      补充材料或主文无文字内容，以及单类零识别交人工核对。当主文引用补充图而补充材料识别出 0 张附图，
      或主文引用补充表而补充材料识别出 0 张附表时，均返回 2。
      单类零识别的标准错误会列出题注格式未覆盖、确无对应图表或该类图表位于另一文件三种可能原因，并提示合并后重跑。
      脚本开始处理前会先移除目录已有 supplementary_index.json。失败时标准错误以错误开头，标准输出为空且不残留旧索引文件。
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
import re
import sys
from pathlib import Path
from typing import Any, Optional

SUPPORTED_SUFFIXES = {".md", ".markdown", ".txt", ".docx"}
MAX_RANGE_EXPAND = 50


def normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def strip_md_inline(text: str) -> str:
    """去除行首尾常见 Markdown 强调或列表修饰，保留纯文本。"""
    s = normalize_ws(text)
    s = re.sub(r"^#{1,6}\s+", "", s)
    s = re.sub(r"^>\s*", "", s)
    s = re.sub(r"^[-*+•]\s+", "", s)
    # Markdown 图片 ![alt](url) -> 提取 alt
    m_img = re.match(r"^!\[([^\]]+)\]\([^)]*\)\s*$", s)
    if m_img:
        s = m_img.group(1).strip()
    # 表格首格 | Figure S1 | caption | -> Figure S1: caption
    if s.startswith("|") and "|" in s[1:]:
        cells = [c.strip() for c in s.strip("|").split("|")]
        cells = [c for c in cells if c and not re.fullmatch(r"[:\-\s]+", c)]
        if cells:
            s = " ".join(cells)
    # 剥去成对粗体/斜体标记
    s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
    s = re.sub(r"__([^_]+)__", r"\1", s)
    s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", s)
    return normalize_ws(s)


def _read_text_rows(path: Path) -> list[dict[str, Any]]:
    try:
        # 严格按 UTF-8 解码并剥离首部 BOM，非 UTF-8 编码直接报错退出
        raw = path.read_text(encoding="utf-8")
        if raw.startswith("\ufeff"):
            raw = raw[1:]
    except UnicodeDecodeError as exc:
        print(
            f"错误：文件 {path} 不是 UTF-8 编码，无法读取（{exc}）。"
            "请用文本编辑器把它另存为 UTF-8 后重跑；脚本不自动尝试 GBK 等其他编码。",
            file=sys.stderr,
        )
        sys.exit(2)
    except OSError as exc:
        print(f"错误：无法读取文件 {path}：{exc}", file=sys.stderr)
        sys.exit(2)

    rows: list[dict[str, Any]] = []
    in_fence = False
    for idx, raw_line in enumerate(raw.splitlines(), start=1):
        stripped = raw_line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue
        # 跳过纯 Markdown 表格分隔线
        if re.fullmatch(r"\|?[\s:\-|]+\|?", stripped) and "-" in stripped:
            continue
        md_heading_match = re.match(r"^(#{1,6})\s+(.+?)\s*#*\s*$", stripped)
        if md_heading_match:
            level = len(md_heading_match.group(1))
            clean_text = strip_md_inline(md_heading_match.group(2))
            rows.append(
                {
                    "line": idx,
                    "raw": stripped,
                    "text": clean_text,
                    "is_heading_style": True,
                    "heading_level": level,
                    "source": "markdown",
                }
            )
            continue

        # 独立整行加粗（如 **Supplementary Methods**）作为候选标题样式提示
        is_bold_line = bool(
            re.fullmatch(r"\*\*[^*]+\*\*", stripped)
            or re.fullmatch(r"__[^_]+__", stripped)
        )
        rows.append(
            {
                "line": idx,
                "raw": stripped,
                "text": strip_md_inline(stripped),
                "is_heading_style": False,
                "is_bold_line": is_bold_line,
                "heading_level": None,
                "source": "markdown",
            }
        )
    return rows


def _read_docx_rows(path: Path) -> list[dict[str, Any]]:
    try:
        from docx import Document  # 仅处理 .docx 时惰性导入
    except ImportError as exc:
        print(
            f"错误：读取 {path.name} 需要 python-docx，但当前环境未安装：{exc}。"
            "安装方式：pip install python-docx（纯 .md/.txt 流程不需要）。",
            file=sys.stderr,
        )
        sys.exit(2)

    try:
        doc = Document(str(path))
    except Exception as exc:
        print(f"错误：解析 docx 文件失败 {path}：{exc}", file=sys.stderr)
        sys.exit(2)

    rows: list[dict[str, Any]] = []
    line_no = 0
    for para in doc.paragraphs:
        text = normalize_ws(para.text)
        if not text:
            continue
        line_no += 1
        style_name = normalize_ws(getattr(getattr(para, "style", None), "name", "") or "")
        style_lower = style_name.lower()
        is_heading_style = style_lower.startswith("heading") or style_lower in {"title", "subtitle"}
        level: Optional[int] = None
        m_lvl = re.search(r"heading\s*(\d+)", style_lower)
        if m_lvl:
            level = int(m_lvl.group(1))
        elif style_lower == "title":
            level = 1
        rows.append(
            {
                "line": line_no,
                "raw": text,
                "text": strip_md_inline(text),
                "is_heading_style": is_heading_style,
                "is_bold_line": False,
                "heading_level": level,
                "source": "docx_paragraph",
            }
        )

    # 扫描表格内容（捕获写在表格首行/单元格中的 Table S1 / 附表 1 或图注目录）
    for tbl in doc.tables:
        for t_row in tbl.rows:
            cell_texts = [normalize_ws(c.text) for c in t_row.cells]
            non_empty = [c for c in cell_texts if c]
            if not non_empty:
                continue
            # 去重合并单元格导致的连续重复文本
            deduped: list[str] = []
            for c in non_empty:
                if not deduped or deduped[-1] != c:
                    deduped.append(c)
            joined = normalize_ws(" ".join(deduped))
            line_no += 1
            rows.append(
                {
                    "line": line_no,
                    "raw": joined,
                    "text": strip_md_inline(joined),
                    "is_heading_style": False,
                    "is_bold_line": False,
                    "heading_level": None,
                    "source": "docx_table",
                }
            )
    return rows


def load_document_rows(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        print(
            f"错误：不支持的文件格式 {suffix!r}（文件：{path}）。"
            f"仅支持：{', '.join(sorted(SUPPORTED_SUFFIXES))}",
            file=sys.stderr,
        )
        sys.exit(2)
    if suffix == ".docx":
        return _read_docx_rows(path)
    return _read_text_rows(path)


# ---------------------------------------------------------------------------
# SI 图表定义与引用正则
# ---------------------------------------------------------------------------

# 英文 SI 附图前缀（区分“带 Supplementary/Supplemental/Supporting/Suppl. 且 S 可选”与“普通 Fig./Figure 且必须带 S”）
_EN_SUPP_WORDS = r"(?:Supplementary|Supplemental|Supporting|Suppl\.?|Supp\.?)"

# 不带 Supplementary 前缀时，图表词必须先作为完整单词结束（后面有空白，或缩写带点），
# 其后另有 S 才算补充图表。这样复数词尾的 s 不会被忽略大小写的匹配当成 S 前缀：
# "Figures 2"、"FIGURES 4"、"Tables 1"、"Figs 5" 都是主文普通图表；
# "Figure S1"、"Figures S1"、"Figs. S2"、"Fig.S3"、"Table S5" 才是补充图表。
# 第三个分支只管无空格粘连写法 "FigureS1" / "TableS2"：这里区分大小写，
# 要求图表词是首字母大写的单数形式、后面紧跟大写 S，"Figures1"、"FIGURES1" 不算。
_EN_FIG_WORD_BEFORE_S = r"(?:(?:Figures?|Figs?)\s+|Figs?\.\s*|(?-i:Figure|Fig)(?=(?-i:S)\s*[-.]?\s*\d))"
_EN_TAB_WORD_BEFORE_S = r"(?:(?:Tables?|Tabs?)\s+|Tabs?\.\s*|(?-i:Table|Tab)(?=(?-i:S)\s*[-.]?\s*\d))"

# 行首定义（SI 文档中的附图/附表题注或条目）
_SI_FIG_DEF_RE = re.compile(
    r"^(?:"
    r"(?:(?:" + _EN_SUPP_WORDS + r")\s+(?:Figures?|Figs?\.?)\s*S?\s*[-.]?\s*(\d+))"
    r"|(?:" + _EN_FIG_WORD_BEFORE_S + r"S\s*[-.]?\s*(\d+))"
    r"|(?:(?:附图|补充图)\s*S?\s*[-.]?\s*(\d+))"
    r"|(?:图\s*S\s*[-.]?\s*(\d+))"
    r")(?:\s*[A-Za-z](?![A-Za-z]))?(?=$|[\s.:：,，;；\)\]）】\-–—])",
    re.IGNORECASE,
)

_SI_TAB_DEF_RE = re.compile(
    r"^(?:"
    r"(?:(?:" + _EN_SUPP_WORDS + r")\s+(?:Tables?|Tabs?\.?)\s*S?\s*[-.]?\s*(\d+))"
    r"|(?:" + _EN_TAB_WORD_BEFORE_S + r"S\s*[-.]?\s*(\d+))"
    r"|(?:(?:附表|补充表)\s*S?\s*[-.]?\s*(\d+))"
    r"|(?:表\s*S\s*[-.]?\s*(\d+))"
    r")(?:\s*[A-Za-z](?![A-Za-z]))?(?=$|[\s.:：,，;；\)\]）】\-–—])",
    re.IGNORECASE,
)

# 任意位置引用（主文中引用 SI 附图/附表，支持范围 S1-S3 / 1-3 与并列 S1, S2 and S3）
_SI_FIG_CITE_HEAD_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"(?:" + _EN_SUPP_WORDS + r")\s+(?:Figures?|Figs?\.?)\s*(S?\s*[-.]?\s*\d+)"
    r"|" + _EN_FIG_WORD_BEFORE_S + r"(S\s*[-.]?\s*\d+)"
    r")|(?:附图|补充图)\s*(S?\s*[-.]?\s*\d+)"
    r"|图\s*(S\s*[-.]?\s*\d+)",
    re.IGNORECASE,
)

_SI_TAB_CITE_HEAD_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:"
    r"(?:" + _EN_SUPP_WORDS + r")\s+(?:Tables?|Tabs?\.?)\s*(S?\s*[-.]?\s*\d+)"
    r"|" + _EN_TAB_WORD_BEFORE_S + r"(S\s*[-.]?\s*\d+)"
    r")|(?:附表|补充表)\s*(S?\s*[-.]?\s*\d+)"
    r"|表\s*(S\s*[-.]?\s*\d+)",
    re.IGNORECASE,
)

# 跟在首个编号后面的延续项（支持 panel 字母如 a / A-C、范围 -S3 / –3、并列 , S2 / and S3 / 、2 / 和 S2）
_PANEL_TAIL_RE = re.compile(r"^[A-Za-z](?:\s*[-–—~至]\s*[A-Za-z])?(?![A-Za-z0-9])")
_RANGE_NEXT_RE = re.compile(
    r"^\s*[-–—~至到]\s*(S?)\s*[-.]?\s*(\d+)(?![0-9])(?!\s*(?:-?fold|%|\b(?:mg|ml|kg|ug|μg|μl|μm|nm|mm|cm|h|hr|hrs|min|s|days?|weeks?|months?|years?|mice|rats|patients?|samples?|groups?)\b))",
    re.IGNORECASE,
)
_LIST_NEXT_WITH_S_RE = re.compile(
    r"^\s*(?:,|、|and|&|以及|和|与)\s*(?:and\s+)?S\s*[-.]?\s*(\d+)(?![0-9])",
    re.IGNORECASE,
)
_LIST_NEXT_BARE_NUM_RE = re.compile(
    r"^\s*(?:,|、|and|&|以及|和|与)\s*(?:and\s+)?(\d+)(?![0-9])(?!\s*(?:-?fold|%|\b(?:mg|ml|kg|ug|μg|μl|μm|nm|mm|cm|h|hr|hrs|min|s|days?|weeks?|months?|years?|mice|rats|patients?|samples?|groups?)\b))",
    re.IGNORECASE,
)
_PLURAL_OR_CN_HEAD_RE = re.compile(r"(?:Figures|Figs\.?|Tables|Tabs\.?|附图|附表|补充图|补充表)", re.IGNORECASE)


def _extract_first_int(token: str) -> int:
    m = re.search(r"(\d+)", token)
    if not m:
        raise ValueError(f"无法提取数字：{token!r}")
    return int(m.group(1))


def _extract_si_refs_from_text(text: str, kind: str) -> list[int]:
    """从一段文本中抽取全部 SI 图或表编号（返回去重升序整数列表）。"""
    head_re = _SI_FIG_CITE_HEAD_RE if kind == "figure" else _SI_TAB_CITE_HEAD_RE
    nums: set[int] = set()
    for match in head_re.finditer(text):
        first_token = next(g for g in match.groups() if g is not None)
        first_num = _extract_first_int(first_token)
        nums.add(first_num)
        allow_bare_list = bool(_PLURAL_OR_CN_HEAD_RE.search(match.group(0)))

        # 尝试继续解析范围与并列项（如 Figures S1-S3, S5 and S6）
        pos = match.end()
        last_num = first_num
        while pos < len(text):
            rest = text[pos:]
            # 跳过紧跟的 panel 字母（如 S1a 或 S1A-C）
            m_panel = _PANEL_TAIL_RE.match(rest)
            if m_panel:
                pos += m_panel.end()
                continue

            m_range = _RANGE_NEXT_RE.match(rest)
            if m_range:
                end_num = int(m_range.group(2))
                if last_num <= end_num and (end_num - last_num) <= MAX_RANGE_EXPAND:
                    for n in range(last_num, end_num + 1):
                        nums.add(n)
                    last_num = end_num
                else:
                    nums.add(end_num)
                    last_num = end_num
                pos += m_range.end()
                continue

            m_list_s = _LIST_NEXT_WITH_S_RE.match(rest)
            if m_list_s:
                next_num = int(m_list_s.group(1))
                nums.add(next_num)
                last_num = next_num
                pos += m_list_s.end()
                continue

            if allow_bare_list:
                m_list_bare = _LIST_NEXT_BARE_NUM_RE.match(rest)
                if m_list_bare:
                    next_num = int(m_list_bare.group(1))
                    nums.add(next_num)
                    last_num = next_num
                    pos += m_list_bare.end()
                    continue
            break

    return sorted(nums)


# ---------------------------------------------------------------------------
# SI 章节标题与方法学节判定
# ---------------------------------------------------------------------------

_METHODS_TITLE_EN_RE = re.compile(
    r"\b(?:(?:supplementary|supplemental|supporting|extended|additional)\s+)?"
    r"(?:materials?\s+and\s+methods?|methods?|experimental\s+(?:procedures?|details?|methods?|section)|"
    r"protocols?|methodology|statistical\s+analysis|bioinformatics?\s+analysis|assays?)\b",
    re.IGNORECASE,
)

_METHODS_TITLE_CN_RE = re.compile(
    r"(?:补充方法|补充材料与方法|补充实验方法|补充实验步骤|补充实验方案|材料与方法|"
    r"实验方法|实验步骤|实验方案|测定方法|分析方法|统计方法|实验流程|操作规程|方案)"
)

_NON_METHODS_CONTAINER_RE = re.compile(
    r"^(?:(?:supplementary|supplemental|supporting|extended)\s+)?"
    r"(?:figures?|tables?|references?|bibliography|legends?|file\s+list|contents?)$"
    r"|^(?:附图|附表|补充图|补充表|补充参考文献|参考文献|目录)$",
    re.IGNORECASE,
)

_PLAIN_SECTION_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:(?:Section|Part|Appendix|Note|Protocol)\s+S?\d+(?:\.\d+)*\s*[.:：\-–—]?\s+\S+)"
    r"|(?:S\d+(?:\.\d+)*\.?\s+\S+)"
    r"|(?:\d+(?:\.\d+)*\.?\s+(?:Supplementary|Supplemental|Supporting|Extended|Materials|Methods|Protocol|Experimental|Results|Discussion|Tables?|Figures?|补充|实验|材料|方法|结果|讨论|统计).+)"
    r"|(?:[一二三四五六七八九十]+[、.．]\s*\S+)"
    r"|(?:(?:Supplementary|Supplemental|Supporting|Extended)\s+"
    r"(?:Methods?|Materials?\s+and\s+Methods?|Experimental\s+(?:Procedures?|Details?)|"
    r"Protocols?|Results?|Discussion|Notes?|Information|Data|Figures?|Tables?|References?)\b.*)"
    r"|(?:补充方法|补充材料与方法|补充实验方法|补充实验步骤|补充方案|补充结果|补充讨论|附图|附表)\b.*"
    r")$",
    re.IGNORECASE,
)


def is_methods_heading(title: str) -> bool:
    cleaned = normalize_ws(title)
    if not cleaned:
        return False
    if _NON_METHODS_CONTAINER_RE.match(cleaned):
        return False
    return bool(_METHODS_TITLE_EN_RE.search(cleaned) or _METHODS_TITLE_CN_RE.search(cleaned))


def _is_candidate_si_section(row: dict[str, Any]) -> bool:
    text = row["text"]
    if not text or len(text) > 160:
        return False
    # 编号具体的图注/表注行归入 figures/tables，不混入 sections
    if _SI_FIG_DEF_RE.match(text) or _SI_TAB_DEF_RE.match(text):
        return False
    if row.get("is_heading_style"):
        return True
    if row.get("source") == "docx_table":
        return False
    if row.get("is_bold_line") and len(text) <= 120 and not text.endswith((".", "。", ";", "；")):
        return True
    if len(text) <= 100 and not text.endswith((".", "。", ";", "；")) and _PLAIN_SECTION_HEADING_RE.match(text):
        return True
    return False


def parse_supplementary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    sections: list[dict[str, Any]] = []
    figures_by_num: dict[int, dict[str, Any]] = {}
    tables_by_num: dict[int, dict[str, Any]] = {}

    for row in rows:
        text = row["text"]
        line = row["line"]
        if not text:
            continue

        # 1. 优先匹配行首附图定义
        m_fig = _SI_FIG_DEF_RE.match(text)
        if m_fig:
            num_str = next(g for g in m_fig.groups() if g is not None)
            num = int(num_str)
            fig_id = f"Figure S{num}"
            raw_label = normalize_ws(m_fig.group(0))
            caption = normalize_ws(text[m_fig.end():].lstrip(" .:：-–—"))
            existing = figures_by_num.get(num)
            # 若同一图出现多次（如目录 + 完整图注），优先保留更长的题注
            if existing is None or len(caption) > len(existing["caption"]):
                figures_by_num[num] = {
                    "id": fig_id,
                    "number": num,
                    "raw_label": raw_label,
                    "caption": caption,
                    "line": line,
                }
            continue

        # 2. 匹配行首附表定义
        m_tab = _SI_TAB_DEF_RE.match(text)
        if m_tab:
            num_str = next(g for g in m_tab.groups() if g is not None)
            num = int(num_str)
            tab_id = f"Table S{num}"
            raw_label = normalize_ws(m_tab.group(0))
            caption = normalize_ws(text[m_tab.end():].lstrip(" .:：-–—"))
            existing = tables_by_num.get(num)
            if existing is None or len(caption) > len(existing["caption"]):
                tables_by_num[num] = {
                    "id": tab_id,
                    "number": num,
                    "raw_label": raw_label,
                    "caption": caption,
                    "line": line,
                }
            continue

        # 3. 匹配章节标题
        if _is_candidate_si_section(row):
            sections.append(
                {
                    "title": text,
                    "level": row.get("heading_level"),
                    "line": line,
                    "is_methods": is_methods_heading(text),
                }
            )

    figure_details = [figures_by_num[k] for k in sorted(figures_by_num)]
    table_details = [tables_by_num[k] for k in sorted(tables_by_num)]
    return {
        "sections": sections,
        "has_methods_section": any(s["is_methods"] for s in sections),
        "figures": [f["id"] for f in figure_details],
        "tables": [t["id"] for t in table_details],
        "figure_details": figure_details,
        "table_details": table_details,
    }


# ---------------------------------------------------------------------------
# 主文扫描：引用 SI 图表与补充方法
# ---------------------------------------------------------------------------

_REF_HEADING_RE = re.compile(
    r"^(?:references?|bibliography|works?\s+cited|参考文献)$",
    re.IGNORECASE,
)

_MS_SI_METHODS_EN_RE = re.compile(
    r"(?:"
    r"\b(?:supplementary|supplemental|supporting|extended|additional)\s+"
    r"(?:materials?\s+and\s+methods?|methods?|experimental\s+(?:procedures?|details?|section)|protocols?)\b"
    r"|\b(?:methods?|protocols?|experimental\s+(?:procedures?|details?))\b[^.\n;]{0,60}"
    r"\b(?:supplementary|supplemental|supporting)\s+(?:information|materials?|files?|appendix|text|data|methods?)\b"
    r"|\b(?:described|detailed|outlined|provided)\s+in\s+(?:the\s+)?"
    r"(?:supplementary|supplemental|supporting)\s+(?:information|materials?|methods?|appendix|text|file)\b"
    r")",
    re.IGNORECASE,
)

_MS_SI_METHODS_CN_RE = re.compile(
    r"(?:"
    r"补充方法|补充材料与方法|补充实验方法|补充实验步骤|补充实验方案|补充方案|附录方法"
    r"|(?:方法|步骤|方案|实验细节|操作流程)[^。；\n]{0,16}(?:见|详见|参见|载于|位于|附于)(?:补充材料|附[录件]|支持信息)"
    r"|(?:见|详见|参见)(?:补充材料|附[录件]|支持信息)(?:中的?)?(?:方法|步骤|方案|实验部分|材料与方法)"
    r")"
)


def scan_manuscript_si_references(rows: list[dict[str, Any]]) -> dict[str, Any]:
    cited_fig_nums: set[int] = set()
    cited_tab_nums: set[int] = set()
    methods_evidence: list[dict[str, Any]] = []

    for row in rows:
        text = row["text"]
        if not text:
            continue
        # 进入参考文献区后停止扫描，防止文献标题误触发
        if (row.get("is_heading_style") or len(text) <= 30) and _REF_HEADING_RE.match(text):
            break

        for n in _extract_si_refs_from_text(text, "figure"):
            cited_fig_nums.add(n)
        for n in _extract_si_refs_from_text(text, "table"):
            cited_tab_nums.add(n)

        if _MS_SI_METHODS_EN_RE.search(text) or _MS_SI_METHODS_CN_RE.search(text):
            methods_evidence.append(
                {
                    "line": row["line"],
                    "snippet": text[:240],
                }
            )

    return {
        "cited_figures": [f"Figure S{n}" for n in sorted(cited_fig_nums)],
        "cited_tables": [f"Table S{n}" for n in sorted(cited_tab_nums)],
        "cited_si_methods": bool(methods_evidence),
        "cited_si_methods_evidence": methods_evidence,
    }


def _si_sort_key(item_id: str) -> tuple[int, int]:
    kind_rank = 0 if item_id.startswith("Figure ") else 1
    m = re.search(r"(\d+)", item_id)
    return (kind_rank, int(m.group(1)) if m else 0)


def _load_rows_or_exit(path: Path, role_name: str) -> list[dict[str, Any]]:
    """读取文档行；没有任何有效内容（空文件、只有空白、docx 没有文字）时报错退出。"""
    rows = load_document_rows(path)
    if not rows:
        print(
            f"错误：{role_name}文件为空，没有读到任何文字内容：{path}。"
            "请确认文件是否导出完整、是否选对了文件后重跑。",
            file=sys.stderr,
        )
        sys.exit(2)
    return rows


def build_si_index(
    supplementary_path: Path,
    manuscript_path: Optional[Path] = None,
) -> dict[str, Any]:
    si_rows = _load_rows_or_exit(supplementary_path, "补充材料")
    parsed = parse_supplementary(si_rows)

    si_fig_ids = set(parsed["figures"])
    si_tab_ids = set(parsed["tables"])
    has_methods = parsed["has_methods_section"]

    if manuscript_path is not None:
        ms_rows = _load_rows_or_exit(manuscript_path, "主文")
        ms_scan = scan_manuscript_si_references(ms_rows)
        cited_figs = set(ms_scan["cited_figures"])
        cited_tabs = set(ms_scan["cited_tables"])

        # 单类零识别交人工核对：主文引用补充图但识别出 0 张附图，或主文引用补充表但识别出 0 张附表，
        # 均不做差集与缺失结论，返回退出码 2。
        fig_zero_mismatch = bool(cited_figs and not si_fig_ids)
        tab_zero_mismatch = bool(cited_tabs and not si_tab_ids)
        if fig_zero_mismatch or tab_zero_mismatch:
            if fig_zero_mismatch and tab_zero_mismatch:
                unrecognized_desc = "附图与附表两类均未识别"
                cited_list = "、".join(sorted(cited_figs | cited_tabs, key=_si_sort_key))
            elif fig_zero_mismatch:
                unrecognized_desc = "未识别出任何附图（0 张附图）"
                cited_list = "、".join(sorted(cited_figs, key=_si_sort_key))
            else:
                unrecognized_desc = "未识别出任何附表（0 张附表）"
                cited_list = "、".join(sorted(cited_tabs, key=_si_sort_key))
            print(
                f"错误：补充材料 {supplementary_path} 存在内容但{unrecognized_desc}，"
                f"而主文引用了对应补充图表（{cited_list}）。"
                "可能原因包括题注格式不在自动识别范围内、补充材料确无对应图表或该类图表位于另一个文件里。"
                "请询问用户题注格式、将该类图表所在文件合并后重跑或进行人工核对。"
                "本次不生成 supplementary_index.json，也不给出缺失结论。",
                file=sys.stderr,
            )
            sys.exit(2)

        missing_figs = cited_figs - si_fig_ids
        missing_tabs = cited_tabs - si_tab_ids
        matched_figs = cited_figs & si_fig_ids
        matched_tabs = cited_tabs & si_tab_ids

        missing_in_si = sorted(missing_figs | missing_tabs, key=_si_sort_key)
        matched_in_si = sorted(matched_figs | matched_tabs, key=_si_sort_key)
        si_methods_missing = bool(ms_scan["cited_si_methods"] and not has_methods)

        cross_check: dict[str, Any] = {
            "checked": True,
            "cited_figures": ms_scan["cited_figures"],
            "cited_tables": ms_scan["cited_tables"],
            "cited_si_methods": ms_scan["cited_si_methods"],
            "cited_si_methods_evidence": ms_scan["cited_si_methods_evidence"],
            "matched_in_si": matched_in_si,
            "missing_in_si": missing_in_si,
            "si_methods_missing": si_methods_missing,
        }
    else:
        missing_in_si = []
        si_methods_missing = False
        cross_check = {
            "checked": False,
            "cited_figures": [],
            "cited_tables": [],
            "cited_si_methods": False,
            "cited_si_methods_evidence": [],
            "matched_in_si": [],
            "missing_in_si": [],
            "si_methods_missing": False,
        }

    methods_section_count = sum(1 for s in parsed["sections"] if s["is_methods"])
    return {
        "schema_version": "1.0",
        "supplementary_file": str(supplementary_path.resolve()),
        "manuscript_file": str(manuscript_path.resolve()) if manuscript_path is not None else None,
        "sections": parsed["sections"],
        "has_methods_section": has_methods,
        "figures": parsed["figures"],
        "tables": parsed["tables"],
        "figure_details": parsed["figure_details"],
        "table_details": parsed["table_details"],
        "manuscript_cross_check": cross_check,
        "missing_in_si": missing_in_si,
        "si_methods_missing": si_methods_missing,
        "summary": {
            "section_count": len(parsed["sections"]),
            "methods_section_count": methods_section_count,
            "has_methods_section": has_methods,
            "figure_count": len(parsed["figures"]),
            "table_count": len(parsed["tables"]),
            "manuscript_checked": manuscript_path is not None,
            "missing_in_si_count": len(missing_in_si),
            "si_methods_missing": si_methods_missing,
        },
    }


def _require_existing_file(raw_path: str, flag_name: str) -> Path:
    p = Path(raw_path)
    if not p.exists():
        print(f"错误：{flag_name} 指定的文件不存在：{p}", file=sys.stderr)
        sys.exit(2)
    if not p.is_file():
        print(f"错误：{flag_name} 指定的路径不是普通文件：{p}", file=sys.stderr)
        sys.exit(2)
    if p.suffix.lower() not in SUPPORTED_SUFFIXES:
        print(
            f"错误：{flag_name} 文件类型不支持（{p.suffix}）：{p}。"
            f"支持：{', '.join(sorted(SUPPORTED_SUFFIXES))}",
            file=sys.stderr,
        )
        sys.exit(2)
    return p


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="解析补充材料（SI）章节/附图/附表并与主文引用做差集比对。"
    )
    parser.add_argument(
        "--supplementary",
        required=True,
        help="补充材料文件路径（支持 .md / .markdown / .txt / .docx）",
    )
    parser.add_argument(
        "--project-root",
        required=True,
        help="项目根目录，将在其下输出 supplementary_index.json",
    )
    parser.add_argument(
        "--manuscript",
        default=None,
        help="可选：主文文件路径（支持 .md / .markdown / .txt / .docx），启用主文 SI 引用差集比对",
    )
    args = parser.parse_args(argv)

    project_root = Path(args.project_root)
    if project_root.exists() and not project_root.is_dir():
        print(f"错误：--project-root 必须是目录而非普通文件：{project_root}", file=sys.stderr)
        return 2

    out_path = project_root / "supplementary_index.json"
    # 开始处理前先清除该目录下已有的旧索引，避免任意路径失败后旧结果被下游误用
    if project_root.is_dir() and (out_path.exists() or out_path.is_symlink()):
        try:
            out_path.unlink()
        except OSError as exc:
            print(f"错误：无法清除旧的索引文件 {out_path}：{exc}", file=sys.stderr)
            return 2

    si_path = _require_existing_file(args.supplementary, "--supplementary")
    ms_path = (
        _require_existing_file(args.manuscript, "--manuscript")
        if args.manuscript
        else None
    )

    try:
        project_root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"错误：无法创建 --project-root 目录 {project_root}：{exc}", file=sys.stderr)
        return 2

    payload = build_si_index(si_path, ms_path)
    try:
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        print(f"错误：无法写入输出文件 {out_path}：{exc}", file=sys.stderr)
        return 2

    resolved_out = str(out_path.resolve())
    summary_line = {
        "ok": True,
        "output_file": resolved_out,
        "output": resolved_out,
        "summary": payload["summary"],
        "section_count": payload["summary"]["section_count"],
        "methods_section_count": payload["summary"]["methods_section_count"],
        "has_methods_section": payload["has_methods_section"],
        "figure_count": payload["summary"]["figure_count"],
        "table_count": payload["summary"]["table_count"],
        "manuscript_checked": payload["summary"]["manuscript_checked"],
        "missing_in_si": payload["missing_in_si"],
        "si_methods_missing": payload["si_methods_missing"],
    }
    print(json.dumps(summary_line, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
