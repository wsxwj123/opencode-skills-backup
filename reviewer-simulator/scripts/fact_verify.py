#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""正向语义统一事实核查脚本（reviewer-simulator Stage 4）。

用途：
  以正向三态裁决（confirmed、refuted、uncertain）统一完成一次独立盲检事实核查。
  1. pack：校验待核疑点清单与源材料格式，剥离带节奏字段，清理旧返回，
     内联对应分类判据，原子写出盲检任务包与会话绑定元数据。
  2. verify：校验返回数组、元数据与绑定文件指纹，按类别隔离回查原文证据，
     独立归位 uncertain 条目。全合规则返回 0，结构或证据违规返回 1，
     输入异常或元数据失效返回 2。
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
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Optional

SCHEMA_VERSION = "1.0"
ALLOWED_CATEGORIES = frozenset({"xref", "numeric", "methods", "si", "term", "science"})
CATEGORY_ORDER = ("xref", "numeric", "methods", "si", "term", "science")
ALLOWED_VERDICTS = frozenset({"confirmed", "refuted", "uncertain"})
DEFAULT_PACK_FILENAME = ".fact_verify_pack.md"
DEFAULT_RETURN_FILENAME = ".fact_verify_return.json"
DEFAULT_META_FILENAME = ".fact_verify_meta.json"
SUPPORTED_DOC_SUFFIXES = frozenset({".md", ".markdown", ".txt", ".docx"})
SUPPORTED_ANCHOR_SUFFIXES = frozenset({".json"})
UNCERTAIN_POLICY = "hold_for_manual_confirmation"

ANCHOR_TEXT_KEYS = frozenset(
    {
        "caption",
        "snippet",
        "sentence",
        "raw",
        "title",
        "full_name",
        "figures",
        "tables",
        "missing_in_si",
        "matched_in_si",
        "cited_figures",
        "cited_tables",
        "text",
        "heading",
        "context",
        "metric_clue",
        "group_clue",
        "term",
    }
)

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_QUOTE_SEG_RE = re.compile(
    r'"([^"\n]{2,})"'
    r"|\u201c([^\u201d\n]{2,})\u201d"
    r"|「([^」\n]{2,})」"
    r"|『([^』\n]{2,})』"
    r"|《([^》\n]{2,})》"
    r"|\u2018([^\u2019\n]{2,})\u2019"
)

CATEGORY_CRITERIA: dict[str, dict[str, Any]] = {
    "xref": {
        "title": "交叉引用核查（xref）",
        "rules": [
            "防同源漏抽隔离。严禁仅凭 outline.json 判定目标不存在，必须直接检索原稿全文以排查脚本漏抽。",
            "区分定义处与引用句。定义处专指图注行、表注行或独立小节标题行。正文中提及编号的句子属于引用句，不算定义处。",
            "missing_target 判据。在原稿全文中确实找不到该编号定义处时判 confirmed，找到定义处时判 refuted 并逐字引出该定义行。",
            "semantic_mismatch 判据。仅当正文引用处的具体断言与目标标题或图注主题明确无关时判 confirmed。笼统指向或合理概括一律判 refuted。",
            "否定性结论证据要求。若判定全文未见定义处，须先逐字摘录原稿中发起引用的完整原句，再说明检索全文未见对应定义处。",
        ],
    },
    "numeric": {
        "title": "数值一致性核查（numeric）",
        "rules": [
            "先核对是否同一测量。必须回到原稿上下文逐一确认两处数值是否确指同一指标、同一测量对象、同一分组、同一时间点、同一单位。",
            "跨单位处理。若两处仅单位不同（如 μM 与 nM），须换算至同一单位后再比对是否一致。",
            "零容差判据。确为同一测量且两值非完全相等（含末位舍入差异如 58% 与 58.3%）时判 confirmed。",
            "剔除条件。两处属于不同分组、不同时间点、不同亚组或不同测量对象，或换算后完全相等，一律判 refuted。",
            "证据要求。逐字引出 A、B 两处原文句，并标出各自邻近的分组、时间点与单位线索。",
        ],
    },
    "methods": {
        "title": "方法学交代完整性核查（methods）",
        "rules": [
            "条件一核查本研究实际开展。确认结果或讨论确实报告了本研究开展的该方法实验数据。背景、引言或讨论中引用他人研究提及该方法，以及讨论或局限中表述的未来工作或计划实验，一律排除并判 refuted。",
            "条件二核查三选一交代。方法学章节须同时不满足以下三项才算漏写：(2a) 无该方法小节标题及任何描述句子；(2b) 无指向补充材料或附录的表述；(2c) 方法学未引用文献描述该方法。",
            "修正后的 (2b) 规则。若已提供补充材料且 supplementary_index.json 显示 si_methods_missing 为真，主文指向补充材料不能作为已交代免责，须跨文件核实补充材料确无该方法细节。",
            "裁决规则。仅当条件一与条件二同时成立时判 confirmed。方法学已写、主文指向补充材料且补充材料确有该方法、方法学引用文献描述，或属于引用他人与未来工作，均判 refuted。",
            "否定性结论证据要求。若判定方法学未交代，须先逐字摘录结果处报告该方法数据的完整原句，再说明通读方法学与补充材料未见对应交代。",
        ],
    },
    "si": {
        "title": "补充材料一致性核查（si）",
        "rules": [
            "跨文件核验。若已提供补充材料或 supplementary_index.json，须同步核对主文引用与补充材料实际内容，重点复核 missing_in_si 与 si_methods_missing。",
            "严禁无条件放行。不得仅因主文提及见补充材料就判 refuted，必须确认补充材料内实际存在对应附图、附表或方法小节。",
            "未提供补充材料处理。若未提供补充材料且疑点依赖补充材料内部内容，按证据不足判 uncertain，并在 evidence 中逐字摘录主文引用句。",
        ],
    },
    "term": {
        "title": "术语与异名混用核查（term）",
        "rules": [
            "条件一核查同一精确实体。确认原文两处写法确指同一精确实体（如全称与缩写定义处、同一基因或质粒或细胞系的纯排版变体）。",
            "条件二排除合规交替。以下情形均属合规写作或非同类问题，一律判 refuted：缩写与对应全称交替、中英对照并用、HGNC 的 gene/protein 命名约定（如 TP53 指基因而 p53 指蛋白）、普通同义词（如肿瘤与癌），以及语义不同的两个实体（如 p53 与 p63、CD4 与 CD8）。",
            "裁决规则。仅当确指同一精确实体且超出上述合规交替范围时判 confirmed，并逐字引出两处原文句。",
        ],
    },
    "science": {
        "title": "科学事实硬错核查（science）",
        "rules": [
            "核验范围。聚焦公认科学定律、公式推导、单位换算与常规剂量等客观硬错误。",
            "裁决规则。仅当原文表述与公认科学定律、公式、单位或剂量存在明确硬错时判 confirmed。属于措辞不够精确或存在学术观点分歧的条目判 refuted 或 uncertain。",
            "证据要求。逐字摘录原稿中出现错误表述的完整原句，并简明说明对应客观错误点。",
        ],
    },
}

def _die_invalid(message: str, recovery_hint: str = "") -> None:
    suffix = f"。{recovery_hint}" if recovery_hint else ""
    print(f"错误：{message}{suffix}", file=sys.stderr)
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
        _die_invalid(f"{label} 不存在（{p}）")
    if not p.is_file():
        _die_invalid(f"{label} 不是普通文件（{p}）")
    return p.resolve()


def _validate_doc_suffix(path: Path, label: str, recovery_hint: str = "") -> None:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_DOC_SUFFIXES:
        _die_invalid(
            f"{label} 格式不受支持（{suffix or '无后缀'}），请先转换为 .md、.txt 或 .docx 后重跑",
            recovery_hint,
        )


def _validate_anchor_suffix(path: Path, label: str, recovery_hint: str = "") -> None:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_ANCHOR_SUFFIXES:
        _die_invalid(f"{label} 仅支持 .json 格式（当前为 {suffix or '无后缀'}）", recovery_hint)


def _read_bytes_and_sha256(path: Path, label: str, recovery_hint: str = "") -> tuple[bytes, str]:
    try:
        data = path.read_bytes()
    except OSError as exc:
        _die_invalid(f"无法读取 {label}（{path}），原因如下：{exc}", recovery_hint)
    return data, hashlib.sha256(data).hexdigest()


def _parse_json_bytes(raw_bytes: bytes, path: Path, label: str, recovery_hint: str = "") -> Any:
    try:
        text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        _die_invalid(f"{label} 不是合法 UTF-8 编码（{path}），原因如下：{exc}", recovery_hint)
    try:
        return json.loads(text)
    except ValueError as exc:
        _die_invalid(f"{label} JSON 语法损坏（{path}），原因如下：{exc}", recovery_hint)


def _load_json_file(path: Path, label: str, recovery_hint: str = "") -> tuple[Any, str]:
    raw_bytes, sha = _read_bytes_and_sha256(path, label, recovery_hint)
    return _parse_json_bytes(raw_bytes, path, label, recovery_hint), sha


def _check_dir_writable(dir_path: Path, label: str) -> None:
    tmp_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=str(dir_path),
            prefix=".fv_probe_",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
    except OSError as exc:
        _die_invalid(f"{label} 不可写（{dir_path}），原因如下：{exc}")
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass

def _atomic_write_text(path: Path, content: str, label: str) -> None:
    if path.exists() and path.is_dir():
        _die_invalid(f"{label} 不能指向目录（{path}）")
    tmp_path: Optional[Path] = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=str(path.parent),
            prefix=f".{path.name}.tmp.",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(str(tmp_path), str(path))
        tmp_path = None
    except OSError as exc:
        _die_invalid(f"无法写入 {label}（{path}），原因如下：{exc}")
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def _normalize_text(text: str) -> str:
    s = (text or "").replace("\u201c", '"').replace("\u201d", '"')
    s = s.replace("\u2018", "'").replace("\u2019", "'")
    return re.sub(r"\s+", " ", s).strip()


def _strip_md_formatting(raw: str) -> str:
    lines: list[str] = []
    for line in (raw or "").splitlines():
        s = re.sub(r"^\s*#{1,6}\s+", "", line)
        s = re.sub(r"^\s*>\s*", "", s)
        s = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", s)
        s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
        s = re.sub(r"`([^`]+)`", r"\1", s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
        s = re.sub(r"__([^_]+)__", r"\1", s)
        s = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", s)
        s = s.replace("|", " ")
        lines.append(s)
    return _normalize_text("\n".join(lines))


def _extract_docx_text(raw_bytes: bytes, path: Path, label: str, recovery_hint: str = "") -> str:
    import io

    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            xml_bytes = zf.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError, OSError) as exc:
        _die_invalid(
            f"{label} 不是合法 .docx 文件或缺少 word/document.xml（{path}），原因如下：{exc}",
            recovery_hint,
        )
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        _die_invalid(f"{label} 的 word/document.xml 解析失败（{path}），原因如下：{exc}", recovery_hint)

    paragraphs: list[str] = []
    p_tag = f"{_W_NS}p"
    t_tag = f"{_W_NS}t"
    for para in root.iter(p_tag):
        chunk = "".join(t.text or "" for t in para.iter(t_tag))
        if chunk.strip():
            paragraphs.append(chunk)
    return "\n".join(paragraphs)


def _char_weight(ch: str) -> int:
    if "\u4e00" <= ch <= "\u9fff":
        return 2
    if ("a" <= ch <= "z") or ("A" <= ch <= "Z") or ("0" <= ch <= "9"):
        return 1
    return 0


def _content_weight(text: str) -> int:
    return sum(_char_weight(c) for c in text)

def _load_doc_views(path: Path, label: str, recovery_hint: str = "") -> tuple[list[str], int, str]:
    _validate_doc_suffix(path, label, recovery_hint)
    raw_bytes, sha = _read_bytes_and_sha256(path, label, recovery_hint)
    suffix = path.suffix.lower()
    if suffix == ".docx":
        raw_text = _extract_docx_text(raw_bytes, path, label, recovery_hint)
        norm_text = _normalize_text(raw_text)
        views = [norm_text] if norm_text else []
        weight = _content_weight(norm_text)
        return views, weight, sha

    try:
        raw_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        _die_invalid(f"{label} 不是合法 UTF-8 编码（{path}），原因如下：{exc}", recovery_hint)
    norm_raw = _normalize_text(raw_text)
    views: list[str] = []
    if norm_raw:
        views.append(norm_raw)
    doc_weight = _content_weight(norm_raw)
    if suffix in {".md", ".markdown"}:
        norm_plain = _strip_md_formatting(raw_text)
        if norm_plain and norm_plain not in views:
            views.append(norm_plain)
        doc_weight = max(doc_weight, _content_weight(norm_plain))
    return views, doc_weight, sha


def _extract_anchor_texts(obj: Any, inside_allowed: bool = False) -> list[str]:
    out: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and k in ANCHOR_TEXT_KEYS:
                out.extend(_extract_anchor_texts(v, inside_allowed=True))
            elif isinstance(v, (dict, list)):
                out.extend(_extract_anchor_texts(v, inside_allowed=False))
    elif isinstance(obj, list):
        for elem in obj:
            if isinstance(elem, str) and inside_allowed:
                if elem.strip():
                    out.append(elem)
            elif isinstance(elem, (dict, list)):
                out.extend(_extract_anchor_texts(elem, inside_allowed=inside_allowed))
    elif isinstance(obj, str) and inside_allowed:
        if obj.strip():
            out.append(obj)
    return out


def _evidence_matches_corpus(evidence: str, corpus_texts: list[str], threshold: int) -> bool:
    if not corpus_texts:
        return False
    norm_ev = _normalize_text(evidence)
    if _content_weight(norm_ev) < threshold:
        return False

    # 轨道一：检查引号或书名号内摘录片段
    for m in _QUOTE_SEG_RE.finditer(evidence):
        raw_seg = next((g for g in m.groups() if g is not None), "")
        seg = _normalize_text(raw_seg)
        if _content_weight(seg) >= threshold and any(seg in doc for doc in corpus_texts):
            return True

    # 轨道二：最小达标权重滑窗配合子串检索
    n = len(norm_ev)
    weights = [_char_weight(c) for c in norm_ev]
    prefix = [0] * (n + 1)
    for idx, w in enumerate(weights):
        prefix[idx + 1] = prefix[idx] + w
    if prefix[n] < threshold:
        return False

    seen_windows: set[str] = set()
    j = 0
    for i in range(n):
        w_i = weights[i]
        if w_i == 0:
            continue
        if w_i == 1 and i > 0 and weights[i - 1] == 1:
            continue
        if j < i:
            j = i
        while j <= n and (prefix[j] - prefix[i]) < threshold:
            j += 1
        if j > n:
            break
        win = norm_ev[i:j]
        if win in seen_windows:
            continue
        seen_windows.add(win)
        if any(win in doc for doc in corpus_texts):
            return True
    return False

def _load_and_validate_claims(claims_path: Path) -> tuple[list[dict[str, str]], str]:
    """读取并严格校验 claims.json，同时执行盲检字段白名单隔离。"""
    data, sha = _load_json_file(claims_path, "--claims")
    if not isinstance(data, dict):
        _die_invalid(f"--claims 顶层必须为 JSON 对象（{claims_path}）")

    version = data.get("schema_version")
    if version != SCHEMA_VERSION:
        _die_invalid(f"--claims 的 schema_version 必须为 {SCHEMA_VERSION!r}，实得 {version!r}")

    raw_items = data.get("items")
    if not isinstance(raw_items, list) or len(raw_items) == 0:
        _die_invalid("--claims 的 items 必须为非空数组")

    sanitized: list[dict[str, str]] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            _die_invalid(f"--claims items[{idx}] 必须为 JSON 对象")

        item_id = item.get("id")
        if not isinstance(item_id, str) or not item_id.strip():
            _die_invalid(f"--claims items[{idx}] 缺少非空字符串 id")
        if item_id in seen_ids:
            _die_invalid(f"--claims 存在重复条目 id（{item_id!r}）")
        seen_ids.add(item_id)

        category = item.get("category")
        if not isinstance(category, str) or category not in ALLOWED_CATEGORIES:
            _die_invalid(
                f"--claims 条目 {item_id!r} 的 category 非法（{category!r}），"
                f"仅允许以下取值：{', '.join(CATEGORY_ORDER)}"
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

        sanitized.append(
            {
                "id": item_id,
                "category": category,
                "claim": claim_text.strip(),
                "source_location": source_location.strip(),
                "evidence_needed": evidence_needed.strip(),
            }
        )

    return sanitized, sha


def _ensure_workdir(raw_workdir: str, create: bool) -> Path:
    wd = Path(raw_workdir)
    if wd.exists() and not wd.is_dir():
        _die_invalid(f"--workdir 指向的不是目录（{wd}）")
    if not create and not wd.exists():
        _die_invalid(f"--workdir 目录不存在（{wd}）")
    if create:
        try:
            wd.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            _die_invalid(f"无法创建 --workdir 目录（{wd}），原因如下：{exc}")
    return wd.resolve()

def _render_pack_markdown(
    items: list[dict[str, str]],
    manuscript_path: Path,
    supplementary_path: Optional[Path],
    anchor_paths: list[Path],
    return_path: Path,
) -> str:
    present_cats = [c for c in CATEGORY_ORDER if any(it["category"] == c for it in items)]
    has_xref = "xref" in present_cats

    lines: list[str] = [
        "# 独立事实核查盲检任务包",
        "",
        "你是独立的事实核查员。你不接触审稿人的推理过程、严重度定级或修改建议，只依据下列原始材料逐条查证事实陈述是否属实。",
        "",
        "## 一、正向三态裁决规则",
        "",
        "每条待核实陈述必须给出以下三种严格小写 verdict 之一：",
        "- `confirmed`：待核实疑点在原稿、补充材料或静态锚中确有实据，问题属实。",
        "- `refuted`：原稿、补充材料或静态锚中的原文证据推翻该疑点，应剔除。",
        "- `uncertain`：原文证据不足以独立证伪或证实，转人工核对确认。",
        "",
        "硬约束如下：",
        "1. 禁止使用大写变体（如 CONFIRMED）或旧反极性值（pass、fail、na），否则校验器将拦截。",
        "2. 每条裁决的 evidence 必须为非空字符串，逐字摘录原稿、补充材料或允许静态锚中的原文证据。",
        "3. 否定性结论（如 xref 未见定义处或 methods 未交代）必须先逐字摘录原稿中发起引用或报告结果的完整原句，再说明全文或方法学未见对应定义或交代。",
        "4. si 类与 methods 类条目若提供了补充材料或 supplementary_index.json，须跨文件核对 missing_in_si 与 si_methods_missing，禁止仅因主文提及补充材料就判 refuted。",
        f"5. 将结果以 JSON 数组写入 `{return_path}`。",
        "",
        "返回 JSON 数组格式如下：",
        "```json",
        "[",
        '  {"id": "fv-001", "verdict": "confirmed", "evidence": "逐字原文或补充材料证据"}',
        "]",
        "```",
        "",
        "## 二、核查依据文件清单",
        "",
        f"- 主稿件：`{manuscript_path}`",
    ]
    if supplementary_path is not None:
        lines.append(f"- 补充材料：`{supplementary_path}`")
    else:
        lines.append("- 补充材料：未提供。若疑点依赖补充材料内部内容，按证据不足判 uncertain。")

    if anchor_paths:
        lines.append("- 确定性静态锚：")
        for ap in anchor_paths:
            lines.append(f"  - `{ap}`")
    if has_xref:
        lines.append(
            "- 防同源漏抽说明：核查 xref 条目时严禁仅凭 outline.json 判定目标不存在，必须直接检索原稿全文。"
        )

    lines.extend(["", "## 三、本次涉及类别的逐字核查判据", ""])
    for cat in present_cats:
        spec = CATEGORY_CRITERIA[cat]
        lines.append(f"### {spec['title']}")
        for idx, rule in enumerate(spec["rules"], start=1):
            lines.append(f"{idx}. {rule}")
        lines.append("")

    lines.extend([f"## 四、待核实条目清单（共 {len(items)} 条）", ""])
    for idx, it in enumerate(items, start=1):
        lines.append(f"### {idx}. [{it['id']}] ({it['category']})")
        lines.append(f"- 待核陈述（claim）：{it['claim']}")
        if it["source_location"]:
            lines.append(f"- 涉及位置（source_location）：{it['source_location']}")
        if it["evidence_needed"]:
            lines.append(f"- 核查指引（evidence_needed）：{it['evidence_needed']}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"

def _remove_stale_return(return_path: Path) -> bool:
    if return_path.is_symlink():
        try:
            return_path.unlink()
        except OSError as exc:
            _die_invalid(f"无法删除旧返回符号链接（{return_path}），原因如下：{exc}")
        return True
    if not return_path.exists():
        return False
    if return_path.is_dir():
        _die_invalid(f"旧返回路径是目录而非文件，无法自动清理（{return_path}）")
    try:
        return_path.unlink()
    except OSError as exc:
        _die_invalid(f"无法删除旧返回文件（{return_path}），原因如下：{exc}")
    return True


def cmd_pack(args: argparse.Namespace) -> int:
    claims_path = _require_file(args.claims, "--claims")
    manuscript_path = _require_file(args.manuscript, "--manuscript")
    supplementary_path = (
        _require_file(args.supplementary, "--supplementary")
        if args.supplementary
        else None
    )

    items, claims_sha = _load_and_validate_claims(claims_path)
    _, _, manuscript_sha = _load_doc_views(manuscript_path, "--manuscript")
    supplementary_sha: Optional[str] = None
    if supplementary_path is not None:
        _, _, supplementary_sha = _load_doc_views(supplementary_path, "--supplementary")

    anchor_paths: list[Path] = []
    anchor_records: list[dict[str, str]] = []
    for raw_anchor in args.anchors or []:
        ap = _require_file(raw_anchor, "--anchors")
        _validate_anchor_suffix(ap, f"--anchors ({ap.name})")
        _, a_sha = _load_json_file(ap, f"--anchors ({ap.name})")
        anchor_paths.append(ap)
        anchor_records.append({"path": str(ap), "name": ap.name, "sha256": a_sha})

    workdir = _ensure_workdir(args.workdir, create=True)
    raw_return_path = workdir / DEFAULT_RETURN_FILENAME
    meta_path = workdir / DEFAULT_META_FILENAME
    pack_path = Path(args.out).resolve() if args.out else (workdir / DEFAULT_PACK_FILENAME)

    if pack_path.exists() and pack_path.is_dir():
        _die_invalid(f"--out 不能指向目录（{pack_path}）")

    protected_paths: list[tuple[str, Path]] = [
        ("--claims", claims_path),
        ("--manuscript", manuscript_path),
        ("默认返回文件", raw_return_path),
        ("元数据文件", meta_path),
    ]
    if supplementary_path is not None:
        protected_paths.append(("--supplementary", supplementary_path))
    for ap in anchor_paths:
        protected_paths.append((f"--anchors ({ap.name})", ap))
    for label, target in protected_paths:
        if _same_target(pack_path, target):
            _die_invalid(f"--out 与 {label} 指向同一路径（{pack_path}）")

    try:
        pack_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        _die_invalid(f"无法创建 --out 所在目录（{pack_path.parent}），原因如下：{exc}")

    _check_dir_writable(workdir, "--workdir")
    if _norm_real(pack_path.parent) != _norm_real(workdir):
        _check_dir_writable(pack_path.parent, "--out 所在目录")

    pack_md = _render_pack_markdown(
        items=items,
        manuscript_path=manuscript_path,
        supplementary_path=supplementary_path,
        anchor_paths=anchor_paths,
        return_path=raw_return_path,
    )
    meta_payload = {
        "schema_version": SCHEMA_VERSION,
        "claims_file": str(claims_path),
        "claims_sha256": claims_sha,
        "manuscript_file": str(manuscript_path),
        "manuscript_sha256": manuscript_sha,
        "supplementary_file": str(supplementary_path) if supplementary_path is not None else None,
        "supplementary_sha256": supplementary_sha,
        "anchor_files": anchor_records,
        "pack_file": str(pack_path),
        "return_file": str(raw_return_path),
    }

    stale_removed = _remove_stale_return(raw_return_path)
    _atomic_write_text(pack_path, pack_md, "任务包文件")
    _atomic_write_text(
        meta_path,
        json.dumps(meta_payload, ensure_ascii=False, indent=2) + "\n",
        "元数据文件",
    )

    out_payload = {
        "ok": True,
        "pack_file": str(pack_path),
        "return_file": str(raw_return_path),
        "meta_file": str(meta_path),
        "item_count": len(items),
        "has_si": supplementary_path is not None,
        "stale_return_removed": stale_removed,
    }
    print(json.dumps(out_payload, ensure_ascii=False))
    return 0

def _pack_recovery_hint(claims_path: Path, workdir: Path) -> str:
    script_path = Path(__file__).resolve()
    return (
        f'请重新执行 fact_verify.py pack 并派独立盲检子代理重跑核查，恢复命令为 '
        f'python3 "{script_path}" pack --claims "{claims_path}" '
        f'--manuscript <原稿路径> --workdir "{workdir}" '
        f"[--supplementary <SI路径>] [--anchors <锚文件列表>]"
    )


def _load_and_verify_meta_corpora(
    workdir: Path,
    claims_path: Path,
    claims_sha: str,
    out_path: Optional[Path],
) -> tuple[list[str], int, list[tuple[str, list[str], int]]]:
    """校验元数据与全部绑定源材料，返回基础语料视图、基础最大文档权重与各静态锚视图。"""
    hint = _pack_recovery_hint(claims_path, workdir)
    meta_path = workdir / DEFAULT_META_FILENAME
    if not meta_path.exists():
        _die_invalid(f"缺少会话绑定元数据文件（{meta_path}）。{hint}")
    if not meta_path.is_file():
        _die_invalid(f"元数据路径不是普通文件（{meta_path}）。{hint}")

    try:
        raw_bytes = meta_path.read_bytes()
        meta = json.loads(raw_bytes.decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        _die_invalid(f"元数据文件不可读或 JSON 损坏（{meta_path}），原因如下：{exc}。{hint}")

    required_keys = (
        "schema_version",
        "claims_sha256",
        "manuscript_file",
        "manuscript_sha256",
        "anchor_files",
    )
    if not isinstance(meta, dict) or any(k not in meta for k in required_keys):
        _die_invalid(f"元数据文件结构无效或缺少必需字段（{meta_path}）。{hint}")
    if meta.get("schema_version") != SCHEMA_VERSION:
        _die_invalid(f"元数据 schema_version 不匹配（{meta.get('schema_version')!r}）。{hint}")
    if meta.get("claims_sha256") != claims_sha:
        _die_invalid(f"--claims 文件内容自 pack 后已发生变化，哈希不一致。{hint}")

    ms_raw = meta.get("manuscript_file")
    ms_expected_sha = meta.get("manuscript_sha256")
    if not isinstance(ms_raw, str) or not ms_raw or not isinstance(ms_expected_sha, str):
        _die_invalid(f"元数据缺少合法主稿件绑定字段。{hint}")
    ms_path = Path(ms_raw)
    if not ms_path.exists() or not ms_path.is_file():
        _die_invalid(f"绑定的主稿件不存在或不是普通文件（{ms_path}）。{hint}")
    if out_path is not None and _same_target(out_path, ms_path):
        _die_invalid(f"--out 与绑定主稿件指向同一路径（{out_path}）")

    ms_views, ms_weight, ms_sha = _load_doc_views(ms_path, "绑定主稿件", hint)
    if ms_sha != ms_expected_sha:
        _die_invalid(f"绑定主稿件自 pack 后已被修改（{ms_path}）。{hint}")

    base_views: list[str] = list(ms_views)
    base_max_weight = ms_weight

    si_raw = meta.get("supplementary_file")
    si_expected_sha = meta.get("supplementary_sha256")
    if si_raw is not None:
        if not isinstance(si_raw, str) or not si_raw or not isinstance(si_expected_sha, str):
            _die_invalid(f"元数据中的补充材料绑定字段格式非法。{hint}")
        si_path = Path(si_raw)
        if not si_path.exists() or not si_path.is_file():
            _die_invalid(f"绑定的补充材料不存在或不是普通文件（{si_path}）。{hint}")
        if out_path is not None and _same_target(out_path, si_path):
            _die_invalid(f"--out 与绑定补充材料指向同一路径（{out_path}）")
        si_views, si_weight, si_sha = _load_doc_views(si_path, "绑定补充材料", hint)
        if si_sha != si_expected_sha:
            _die_invalid(f"绑定补充材料自 pack 后已被修改（{si_path}）。{hint}")
        base_views.extend(si_views)
        base_max_weight = max(base_max_weight, si_weight)

    anchor_entries = meta.get("anchor_files")
    if not isinstance(anchor_entries, list):
        _die_invalid(f"元数据 anchor_files 字段必须为数组。{hint}")

    anchors_parsed: list[tuple[str, list[str], int]] = []
    for entry in anchor_entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not isinstance(entry.get("sha256"), str):
            _die_invalid(f"元数据 anchor_files 条目格式非法。{hint}")
        ap = Path(entry["path"])
        if not ap.exists() or not ap.is_file():
            _die_invalid(f"绑定的静态锚文件不存在或不是普通文件（{ap}）。{hint}")
        if out_path is not None and _same_target(out_path, ap):
            _die_invalid(f"--out 与绑定静态锚指向同一路径（{out_path}）")
        _validate_anchor_suffix(ap, f"绑定静态锚 ({ap.name})", hint)
        a_data, a_sha = _load_json_file(ap, f"绑定静态锚 ({ap.name})", hint)
        if a_sha != entry["sha256"]:
            _die_invalid(f"绑定静态锚自 pack 后已被修改（{ap}）。{hint}")
        extracted = _extract_anchor_texts(a_data)
        norm_joined = _normalize_text("\n".join(extracted))
        a_views = [norm_joined] if norm_joined else []
        a_weight = _content_weight(norm_joined)
        anchors_parsed.append((ap.name.lower(), a_views, a_weight))

    return base_views, base_max_weight, anchors_parsed

def _build_category_corpus(
    category: str,
    base_views: list[str],
    base_max_weight: int,
    anchors_parsed: list[tuple[str, list[str], int]],
) -> tuple[list[str], int]:
    views = list(base_views)
    max_w = base_max_weight
    for name_lower, a_views, a_weight in anchors_parsed:
        if category == "xref" and name_lower == "outline.json":
            continue
        views.extend(a_views)
        max_w = max(max_w, a_weight)
    threshold = min(10, max(4, max_w))
    return views, threshold


def cmd_verify(args: argparse.Namespace) -> int:
    claims_path = _require_file(args.claims, "--claims")
    items, claims_sha = _load_and_validate_claims(claims_path)
    workdir = _ensure_workdir(args.workdir, create=False)

    return_path_raw = (
        Path(args.return_file)
        if args.return_file
        else (workdir / DEFAULT_RETURN_FILENAME)
    )
    meta_path = workdir / DEFAULT_META_FILENAME
    out_path: Optional[Path] = Path(args.out).resolve() if args.out else None

    if out_path is not None:
        if out_path.exists() and out_path.is_dir():
            _die_invalid(f"--out 不能指向目录（{out_path}）")
        for label, target in (
            ("--claims", claims_path),
            ("返回文件", return_path_raw),
            ("元数据文件", meta_path),
        ):
            if _same_target(out_path, target):
                _die_invalid(f"--out 与 {label} 指向同一路径（{out_path}）")

    return_label = "--return" if args.return_file else "默认返回文件"
    return_path = _require_file(str(return_path_raw), return_label)
    raw_returns, _ = _load_json_file(return_path, "返回文件")
    if not isinstance(raw_returns, list):
        _die_invalid(f"返回文件顶层必须为 JSON 数组（{return_path}）")

    base_views, base_max_weight, anchors_parsed = _load_and_verify_meta_corpora(
        workdir=workdir,
        claims_path=claims_path,
        claims_sha=claims_sha,
        out_path=out_path,
    )
    corpus_cache: dict[str, tuple[list[str], int]] = {}

    expected_by_id = {it["id"]: it for it in items}
    seen_ids: set[str] = set()
    problems: list[dict[str, Any]] = []
    confirmed: list[dict[str, str]] = []
    refuted: list[dict[str, str]] = []
    uncertain: list[dict[str, str]] = []

    for idx, entry in enumerate(raw_returns, start=1):
        if not isinstance(entry, dict):
            problems.append(
                {"id": None, "code": "invalid_item", "message": f"第 {idx} 条返回记录不是 JSON 对象"}
            )
            continue

        item_id = entry.get("id")
        if not isinstance(item_id, str) or not item_id.strip():
            problems.append(
                {"id": None, "code": "invalid_item", "message": f"第 {idx} 条返回记录缺少合法非空字符串 id"}
            )
            continue

        if item_id not in expected_by_id:
            problems.append(
                {"id": item_id, "code": "extra_id", "message": f"返回记录包含清单外多余条目 id（{item_id}）"}
            )
            continue

        if item_id in seen_ids:
            problems.append(
                {"id": item_id, "code": "duplicate_id", "message": f"条目 {item_id} 存在重复裁决"}
            )
            continue

        seen_ids.add(item_id)
        item_ok = True
        category = expected_by_id[item_id]["category"]

        verdict = entry.get("verdict")
        if not isinstance(verdict, str) or verdict not in ALLOWED_VERDICTS:
            problems.append(
                {
                    "id": item_id,
                    "code": "invalid_verdict",
                    "message": f"条目 {item_id} 的 verdict 非法（{verdict!r}），仅允许 confirmed、refuted 或 uncertain",
                }
            )
            item_ok = False

        evidence = entry.get("evidence")
        if not isinstance(evidence, str) or not evidence.strip():
            problems.append(
                {"id": item_id, "code": "empty_evidence", "message": f"条目 {item_id} 缺少非空原文证据"}
            )
            item_ok = False
        else:
            cache_key = "xref" if category == "xref" else "default"
            if cache_key not in corpus_cache:
                corpus_cache[cache_key] = _build_category_corpus(
                    category, base_views, base_max_weight, anchors_parsed
                )
            cat_views, threshold = corpus_cache[cache_key]
            if not _evidence_matches_corpus(evidence, cat_views, threshold):
                problems.append(
                    {
                        "id": item_id,
                        "code": "unverified_evidence",
                        "message": f"条目 {item_id} 的 evidence 无法回溯到当前类别允许的源语料",
                    }
                )
                item_ok = False

        if item_ok:
            record = {
                "id": item_id,
                "category": category,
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
                {"id": it["id"], "code": "missing_verdict", "message": f"条目 {it['id']} 缺失裁决"}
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
        "disposition": {
            "report_eligible_ids": [r["id"] for r in confirmed],
            "excluded_ids": [r["id"] for r in refuted],
            "manual_review_required_ids": [r["id"] for r in uncertain],
            "uncertain_policy": UNCERTAIN_POLICY,
        },
        "problems": problems,
    }

    report_json = json.dumps(report, ensure_ascii=False, indent=2)
    if out_path is not None:
        _atomic_write_text(out_path, report_json + "\n", "--out 报告文件")

    print(report_json)
    if not ok:
        print(
            f"FACT_VERIFY_FAILED: 发现 {len(problems)} 项结构或证据违规，已拦截。",
            file=sys.stderr,
        )
        return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="正向语义统一事实核查脚本。")
    sub = parser.add_subparsers(dest="command", required=True)

    p_pack = sub.add_parser("pack", help="生成盲检事实核查任务包并绑定源文件指纹")
    p_pack.add_argument("--claims", required=True, help="待核实疑点清单 JSON 路径")
    p_pack.add_argument("--manuscript", required=True, help="主稿件文件路径")
    p_pack.add_argument("--workdir", required=True, help="工作目录")
    p_pack.add_argument("--supplementary", default=None, help="可选补充材料文件路径")
    p_pack.add_argument("--anchors", nargs="+", default=None, help="可选静态锚 JSON 路径列表")
    p_pack.add_argument("--out", default=None, help="可选任务包输出路径")
    p_pack.set_defaults(func=cmd_pack)

    p_verify = sub.add_parser("verify", help="校验正向三态核查结果并回查原文证据")
    p_verify.add_argument("--claims", required=True, help="待核实疑点清单 JSON 路径")
    p_verify.add_argument("--return", dest="return_file", default=None, help="可选独立子代理返回 JSON 路径")
    p_verify.add_argument("--workdir", required=True, help="工作目录")
    p_verify.add_argument("--out", default=None, help="可选核查报告 JSON 输出路径")
    p_verify.set_defaults(func=cmd_verify)

    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
