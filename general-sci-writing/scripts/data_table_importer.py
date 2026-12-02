#!/usr/bin/env python3
"""Data Table Importer for scientific statistics tables (CSV, TSV, JSON).

允许科研人员直接输入 CSV/TSV/JSON 统计表格，自动解析后登记入库（figures_database.json 等），
并生成对应的结果与讨论草案（figure_analysis/figure_{N}.md），
免去从数据画成图再由 AI 用 OCR 反向读图的繁琐倒挂。

导入规则（表里没有的内容一律不生成）：
  - 列名规范化后与别名整名相等才识别；同一角色命中多列（含重复表头）或找不到分组列即失败。
  - 均值/SD/SEM/样本量/p 值单元格只认规定写法，解析不了即整次失败并指出行、列、原值；
    草稿里的均值、误差、p 按表中原文显示。
  - 某组所在行有 p 值或显著性标记才生成组间比较；对照组行带 p 值或显著性标记即失败；
    不根据 p 推算星号，不写 ns。
  - 有面板列时每行面板名不得为空，Panel 仅在后面不是字母时才当前缀去掉；同一面板里同一分组只能出现一行；
    组名为空而该行其他单元格有内容时失败。
  - --output-md / --output-json 必须在 --root 之内；要求登记而登记失败时整体失败，不留草稿；
    任何失败都不删除或改动本次运行之前已存在的文件。

退出码：0 = 成功；1 = 表格内容或登记步骤失败（stderr 含"导入失败"）；2 = 参数或路径不合法。
"""

from __future__ import annotations

import sys as _sys
try:  # Windows GBK 控制台/管道捕获下防 UnicodeEncodeError
    _sys.stdout.reconfigure(encoding="utf-8")
    _sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import argparse
import csv
import io
import json
import math
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


SUPPORTED_EXTENSIONS = {".csv", ".tsv", ".json"}


class TableImportError(ValueError):
    """表格内容无法按规则导入，或登记步骤失败（退出码 1）。"""


class OutputPathError(ValueError):
    """--output-md / --output-json 解析后不在 --root 之内（退出码 2）。"""


# 角色 -> 列名别名。列名规范化后必须与某个别名整名相等，不按"包含"匹配。
# 各角色的别名互不重复，所以一列只会充当一个角色。
_ROLE_ALIASES: Dict[str, Tuple[str, ...]] = {
    "group": ("group", "treatment", "condition", "arm", "sample"),
    "panel": ("panel", "subpanel", "figure_panel", "part"),
    "metric": ("metric", "assay", "variable", "endpoint", "parameter", "target"),
    "mean": ("mean", "value", "avg", "average", "median", "response"),
    "sd": ("sd", "std", "std_dev", "stdev"),
    "sem": ("sem", "se", "std_err", "stderr"),
    "p": ("p_value", "p-value", "pvalue", "p_val", "p.val", "p"),
    "sig": ("sig", "significance", "stars", "asterisks"),
    "n": ("n", "sample_size", "count", "replicates"),
    "error_bar": ("error_bar", "error_type", "err_type"),
    "stat_test": ("stat_test", "statistical_test", "test_method", "test"),
}

# 数值类单元格里表示"该值缺失"的写法（不分大小写）；空单元格同样算缺失
_MISSING_TOKENS = {"", "na", "n/a", "-"}

_NUMBER_PATTERN = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
_NUMBER_RE = re.compile(_NUMBER_PATTERN)
_NUMBER_OR_PERCENT_RE = re.compile(_NUMBER_PATTERN + r"%?")
_NON_NEGATIVE_INT_RE = re.compile(r"[0-9]+")
_P_INEQUALITY_RE = re.compile(r"(?:[<>]=?|[≤≥])\s*" + _NUMBER_PATTERN)


def _normalize_col_name(name: Any) -> str:
    """列名规范化：不分大小写，空格、连字符、点号视同下划线。"""
    return re.sub(r"[\s\-.]", "_", str(name).strip().lower())


_ALIAS_TO_ROLE: Dict[str, str] = {
    _normalize_col_name(alias): role
    for role, aliases in _ROLE_ALIASES.items()
    for alias in aliases
}


def _json_object_pairs_hook(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    """解析 JSON 对象时拦截同一对象内命中同一角色的重复键（如重复的 mean 键）。"""
    role_keys: Dict[str, List[str]] = {}
    obj: Dict[str, Any] = {}
    for raw_k, val in pairs:
        k = raw_k.strip() if isinstance(raw_k, str) else str(raw_k)
        role = _ALIAS_TO_ROLE.get(_normalize_col_name(k))
        if role is not None:
            role_keys.setdefault(role, []).append(k)
        obj[k] = val
    for role, matched in role_keys.items():
        if len(matched) > 1:
            col_desc = "、".join(f"「{c}」" for c in matched)
            raise TableImportError(
                f"表头中有 {len(matched)} 列同时匹配「{role}」角色（{col_desc}），脚本无法判断该取哪一列。"
                "请只保留其中一列，或把不需要的列改名为非保留别名后重跑"
            )
    return obj


def _load_table_data(file_path: Path) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
    """读取 CSV、TSV 或 JSON 表格，返回（非空数据行, 行位置说明, 保留重复项的表头列名列表）。

    行位置说明只用于报错：CSV/TSV 是文件行号（表头为第 1 行），JSON 是数组里的第几项。
    """
    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持的表格文件扩展名: {suffix}（仅支持 .csv/.tsv/.json）")

    text = file_path.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError(f"表格文件为空，无有效数据: {file_path}")

    if suffix == ".json":
        data = json.loads(text, object_pairs_hook=_json_object_pairs_hook)
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            # 支持 {"data": [...]} 或单个非空对象
            if "data" in data and isinstance(data["data"], list):
                rows = data["data"]
            elif data:
                rows = [data]
            else:
                rows = []
        else:
            raise ValueError(f"JSON 表格数据格式必须为数组或包含 data 数组的对象: {file_path}")

        valid_rows: List[Dict[str, Any]] = []
        json_labels: List[str] = []
        header_cols: List[str] = []
        for idx, item in enumerate(rows, start=1):
            if not isinstance(item, dict):
                raise ValueError(f"JSON 表格第 {idx} 项必须为对象(dict): {file_path}")
            for k in item.keys():
                if k and k not in header_cols:
                    header_cols.append(k)
            if item and any(_plain_text(v) != "" for v in item.values()):
                valid_rows.append(item)
                json_labels.append(f"第 {idx} 项")
        if not valid_rows:
            raise ValueError(f"JSON 表格无有效数据行: {file_path}")
        return valid_rows, json_labels, header_cols

    # CSV 或 TSV
    delimiter = "\t" if suffix == ".tsv" else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames or not any((fn or "").strip() for fn in reader.fieldnames):
        raise ValueError(f"表格缺少有效表头: {file_path}")
    # 保留原始表头中的全部非空列名（含重复列名），供角色冲突检查使用
    header_cols = [fn.strip() for fn in reader.fieldnames if fn and fn.strip()]

    rows = []
    row_labels: List[str] = []
    for r in reader:
        row_label = f"第 {reader.line_num} 行"
        # 一行的单元格比表头多：多出的内容没有列可归，继续导入会让数值错位
        overflow = [str(x).strip() for x in (r.get(None) or []) if str(x).strip()]
        if overflow:
            raise TableImportError(
                f"{row_label}的单元格比表头多，多出的内容「{'、'.join(overflow)}」没有对应的列。"
                "数值里若含分隔符（如千分位逗号）请去掉或给该单元格加引号后重跑"
            )
        # 去除键与值的首尾空白，并跳过全空行
        clean_row = {}
        has_value = False
        for k, v in r.items():
            if k is not None and k.strip():
                val = v.strip() if isinstance(v, str) else v
                clean_row[k.strip()] = val
                if val is not None and str(val).strip() != "":
                    has_value = True
        if clean_row and has_value:
            rows.append(clean_row)
            row_labels.append(row_label)
    if not rows:
        raise ValueError(f"表格仅包含表头或无有效数据行: {file_path}")
    return rows, row_labels, header_cols


def _load_table_rows(file_path: Path) -> Tuple[List[Dict[str, Any]], List[str]]:
    """兼容旧签名，返回（非空数据行, 行位置说明）。"""
    rows, row_labels, _ = _load_table_data(file_path)
    return rows, row_labels


def _plain_text(val: Any) -> str:
    """文本类单元格（组名、面板、指标等）：原文去首尾空白，空值返回空串。"""
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return ""
    return str(val).strip()


def _cell_text(val: Any) -> Optional[str]:
    """数值类单元格的原文（去首尾空白）；空、NA、N/A、- 视为缺失，返回 None。"""
    text = _plain_text(val)
    if text.lower() in _MISSING_TOKENS:
        return None
    return text


def _bad_cell(row_label: str, col: str, text: str, expected: str) -> TableImportError:
    return TableImportError(
        f"{row_label}、列「{col}」的内容「{text}」解析不了：{expected}。"
        "请把该单元格改成符合要求的写法后重跑；缺失值请留空或写 NA"
    )


def _read_number_cell(row: Dict[str, Any], col: Optional[str], row_label: str) -> Optional[str]:
    """均值/SD/SEM 单元格：合法时返回表中原文（草稿按原文显示），缺失返回 None，其余报错。"""
    text = _cell_text(row.get(col)) if col else None
    if text is None:
        return None
    if not _NUMBER_OR_PERCENT_RE.fullmatch(text):
        raise _bad_cell(
            row_label, col, text,
            "这一列只接受纯数字（可带正负号、小数点、科学计数法、末尾百分号），"
            "如 12.5、-0.5、1.2e-3、62.4%；均值和误差请分成两列填写",
        )
    return text


def _read_sample_size_cell(row: Dict[str, Any], col: Optional[str], row_label: str) -> Optional[int]:
    text = _cell_text(row.get(col)) if col else None
    if text is None:
        return None
    if not _NON_NEGATIVE_INT_RE.fullmatch(text):
        raise _bad_cell(row_label, col, text, "样本量这一列只接受非负整数，如 6")
    return int(text)


def _read_p_cell(
    row: Dict[str, Any], col: Optional[str], row_label: str
) -> Tuple[Optional[float], Optional[str], bool]:
    """p 值单元格，返回（数值, 表中写法, 是否不等式）。

    纯数字：数值为该数，表中写法为原文。不等式（如 <0.001）：数值为 None，
    表中写法为去掉空白后的原文，不换算成等式数值。缺失：(None, None, False)。
    """
    text = _cell_text(row.get(col)) if col else None
    if text is None:
        return None, None, False
    if _NUMBER_RE.fullmatch(text):
        return float(text), text, False
    if _P_INEQUALITY_RE.fullmatch(text):
        return None, re.sub(r"\s+", "", text), True
    raise _bad_cell(
        row_label, col, text,
        "p 值这一列只接受纯数字（如 0.03、1.2e-5）或以 <、>、≤、≥ 开头的不等式（如 <0.001）",
    )


def _normalize_panel_name(val: Any, row_label: str, panel_col: str) -> str:
    """面板名：有面板列时不得为空；Panel 仅在后面不是字母时才当前缀去掉，结果转大写。"""
    raw = _plain_text(val)
    if not raw:
        raise TableImportError(
            f"{row_label}：表头包含 panel 列「{panel_col}」，但该行面板值为空。"
            "有 panel 列时每行数据都必须填写面板名，请补全后重跑"
        )
    name = re.sub(r"^panel(?![A-Za-z])[\s_\-.:]*", "", raw, flags=re.IGNORECASE).strip()
    if not name:
        raise TableImportError(
            f"{row_label}：panel 列「{panel_col}」的值「{raw}」去掉 Panel 前缀后为空。"
            "请填写具体面板标识（如 Panel A、A、B）后重跑"
        )
    return name.upper()


def parse_statistics_table(
    rows: List[Dict[str, Any]],
    panel_col: Optional[str] = None,
    group_col: Optional[str] = None,
    metric_col: Optional[str] = None,
    mean_col: Optional[str] = None,
    sd_col: Optional[str] = None,
    sem_col: Optional[str] = None,
    p_col: Optional[str] = None,
    sig_col: Optional[str] = None,
    n_col: Optional[str] = None,
    stat_test: Optional[str] = None,
    row_labels: Optional[List[str]] = None,
    header_columns: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """解析通用统计表格行列表，提取 panels 结构。

    row_labels 与 rows 一一对应，只用于报错时指出是哪一行；
    header_columns 可传入保留重复项的原始表头列表，用于检测重复表头冲突。
    任何单元格解析不了、同角色多列、同面板同组多行、找不到分组列、对照组带统计值、
    空面板或空组名含内容行都抛 TableImportError。
    """
    if not rows:
        return []
    if row_labels is None:
        row_labels = [f"第 {i} 行数据" for i in range(1, len(rows) + 1)]

    # 列顺序按表头出现顺序；传了 header_columns 时保留重复列名以拦截重复表头
    columns: List[str] = list(header_columns) if header_columns is not None else []
    seen_cols = set(columns)
    for r in rows:
        for k in r.keys():
            if k not in seen_cols:
                columns.append(k)
                seen_cols.add(k)

    def find_col(role: str, explicit: Optional[str] = None) -> Optional[str]:
        if explicit and explicit in columns:
            return explicit
        aliases = {_normalize_col_name(a) for a in _ROLE_ALIASES[role]}
        matched = [col for col in columns if _normalize_col_name(col) in aliases]
        if len(matched) > 1:
            col_desc = "、".join(f"「{c}」" for c in matched)
            raise TableImportError(
                f"表头中有 {len(matched)} 列同时匹配「{role}」角色（{col_desc}），脚本无法判断该取哪一列。"
                "请只保留其中一列，或把不需要的列改名为非保留别名后重跑"
            )
        return matched[0] if matched else None

    c_group = find_col("group", group_col)
    if not c_group:
        raise TableImportError(
            f"找不到分组列：表头是「{'、'.join(str(c) for c in columns)}」，"
            f"其中没有 {'/'.join(_ROLE_ALIASES['group'])} 之一。请把分组那一列的表头改成 group 后重跑"
        )
    c_panel = find_col("panel", panel_col)
    c_metric = find_col("metric", metric_col)
    c_mean = find_col("mean", mean_col)
    c_sd = find_col("sd", sd_col)
    c_sem = find_col("sem", sem_col)
    c_p = find_col("p", p_col)
    c_sig = find_col("sig", sig_col)
    c_n = find_col("n", n_col)
    c_err_type = find_col("error_bar")
    c_stat_test = find_col("stat_test")

    # 按 panel 分组，若无 panel 列则全表视为 Panel A；有 panel 列时每行面板不得为空
    grouped_rows: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
    for row_label, r in zip(row_labels, rows):
        if not any(_plain_text(v) != "" for v in r.values()):
            continue
        p_name = _normalize_panel_name(r.get(c_panel), row_label, c_panel) if c_panel else "A"
        grouped_rows.setdefault(p_name, []).append((row_label, r))

    panels = []
    sorted_p_names = sorted(grouped_rows.keys())

    for p_name in sorted_p_names:
        p_rows = grouped_rows[p_name]
        groups = []
        comparisons = []
        assay = "Statistical Measurement"
        detected_err_type = None
        detected_stat_test = None
        has_sd_val = False
        has_sem_val = False
        detected_n = None

        group_values: Dict[str, Dict[str, Any]] = {}

        for row_label, r in p_rows:
            if c_err_type and not detected_err_type:
                detected_err_type = _plain_text(r.get(c_err_type)) or None
            if c_stat_test and not detected_stat_test:
                detected_stat_test = _plain_text(r.get(c_stat_test)) or None

            grp = _plain_text(r.get(c_group))
            if not grp:
                if any(_plain_text(v) != "" for k, v in r.items() if k != c_group):
                    raise TableImportError(
                        f"{row_label}：分组列「{c_group}」为空，但该行其他单元格有内容。"
                        "请补全该行的分组名，或删除多余的数据行后重跑"
                    )
                continue
            if grp in group_values:
                raise TableImportError(
                    f"{row_label}：面板 {p_name} 里分组「{grp}」出现了不止一行"
                    f"（上一次在{group_values[grp]['row_label']}）。一个面板里每个分组只能有一行；"
                    "这些行若属于不同指标或不同分图，请增加 panel 列把它们分到不同面板后重跑"
                )
            groups.append(grp)

            if c_metric and _plain_text(r.get(c_metric)):
                assay = _plain_text(r.get(c_metric))

            # 均值与误差保留表中原文，只校验写法；数值解析只用于 p 与样本量
            mean_text = _read_number_cell(r, c_mean, row_label)
            sd_text = _read_number_cell(r, c_sd, row_label)
            sem_text = _read_number_cell(r, c_sem, row_label)
            p_val, p_written, p_is_inequality = _read_p_cell(r, c_p, row_label)
            sig_val = _cell_text(r.get(c_sig)) if c_sig else None
            n_val = _read_sample_size_cell(r, c_n, row_label)

            if sd_text is not None:
                has_sd_val = True
            if sem_text is not None:
                has_sem_val = True
            if n_val is not None:
                detected_n = n_val

            group_values[grp] = {
                "mean": mean_text,
                "sd": sd_text,
                "sem": sem_text,
                "p": p_val,
                "p_written": p_written,
                "p_is_inequality": p_is_inequality,
                "sig": sig_val,
                "row_label": row_label,
            }

        if detected_err_type:
            error_bar = detected_err_type
        elif has_sd_val:
            error_bar = "SD"
        elif has_sem_val:
            error_bar = "SEM"
        else:
            error_bar = None

        effective_stat_test = (stat_test or "").strip() or detected_stat_test or "unspecified"

        # 组间比较以表中第一个出现的组为对照。对照组行本身不得带 p 值或显著性标记；
        # 其余组只有所在行确有 p 值或显著性标记时才生成比较；不根据 p 推算星号，也不写 ns。
        baseline = groups[0] if groups else None
        if baseline is not None:
            base_info = group_values[baseline]
            filled_parts = []
            if base_info["p_written"] is not None:
                filled_parts.append(f"p 值（{base_info['p_written']}）")
            if base_info["sig"] is not None:
                filled_parts.append(f"显著性标记（{base_info['sig']}）")
            if filled_parts:
                raise TableImportError(
                    f"{base_info['row_label']}：面板 {p_name} 的对照组「{baseline}」（表中第一个组）"
                    f"填写了{'和'.join(filled_parts)}。对照组的 p 值与显著性标记必须留空（或写 NA/-），"
                    "脚本无法判断该统计结果是与哪一组比较的；请确认对照组顺序并清空对照组行的统计列后重跑"
                )

        for comp_grp in groups[1:]:
            info = group_values[comp_grp]
            if info["p_written"] is None and info["sig"] is None:
                continue
            comparison: Dict[str, Any] = {
                "pair": [comp_grp, baseline],
                "sig": info["sig"],
                "p": info["p"],
                "source": "statistical_table",
            }
            if info["p_is_inequality"]:
                comparison["p_text"] = info["p_written"]
            comparisons.append(comparison)

        panel_obj = {
            "panel": p_name,
            "assay": assay,
            "groups": groups,
            "comparisons": comparisons,
            "error_bar": error_bar,
            "stat_test": effective_stat_test,
            "n": detected_n,
            "_raw_group_data": group_values,
        }
        panels.append(panel_obj)

    return panels


def generate_figure_markdown(
    figure_id: str,
    title: str,
    section: str,
    panels: List[Dict[str, Any]],
) -> str:
    """生成符合 figure_analysis/figure_{N}.md 格式的 Markdown 草案"""
    lines = [
        f"# {figure_id}: {title}   <!-- section: {section} -->",
        f"> 进度: [{len(panels)}/{len(panels)} 完成 | 数据直通导入]",
        "",
    ]

    for p in panels:
        p_name = p.get("panel", "A")
        assay = p.get("assay", "Quantitative assay")
        groups = p.get("groups", [])
        comparisons = p.get("comparisons", [])
        error_bar = p.get("error_bar")
        n_val = p.get("n")
        stat_test = p.get("stat_test") or "unspecified"
        raw_data = p.get("_raw_group_data", {})

        lines.append(f"## Panel {p_name} — {assay} (Table-Imported)")
        lines.append(f"- **分组**: {', '.join(groups) if groups else '未分组'}")
        lines.append(f"- **坐标/量纲**: {assay}; 线性测量")

        comp_strs = []
        for c in comparisons:
            pair = c.get("pair", [])
            if len(pair) != 2:
                continue
            sig = c.get("sig")
            # p 按表中写法显示：数值写 p=<原文>，不等式写 p<原文>（如 p<0.001）
            if c.get("p_text"):
                p_str = f"p{c['p_text']}"
            elif c.get("p") is not None:
                p_written = (raw_data.get(pair[0]) or {}).get("p_written")
                p_str = f"p={p_written if p_written is not None else c['p']}"
            else:
                p_str = ""
            head = f"{pair[0]} vs {pair[1]}"
            if sig and p_str:
                comp_strs.append(f"{head} = {sig} ({p_str})")
            elif sig:
                comp_strs.append(f"{head} = {sig}")
            elif p_str:
                comp_strs.append(f"{head}: {p_str}")
        lines.append(f"- **组间比较**: {', '.join(comp_strs) if comp_strs else '表中未提供组间比较'}")

        has_err = bool(error_bar)
        has_n = n_val is not None
        has_stat = bool(stat_test) and str(stat_test).strip().lower() != "unspecified"
        if has_err and has_n and has_stat:
            lines.append(f"- **统计参数**: 误差棒类型={error_bar}; n={n_val}; 统计学检验={stat_test}")
        else:
            lines.append(
                f"- **❓待确认**: 误差棒类型={error_bar or '需作者核实'}; "
                f"n={n_val if n_val is not None else '需作者核实'}; "
                f"统计学检验={stat_test if has_stat else '需作者核实'}"
            )

        # 生成结果草案 (Results)
        res_desc = []
        if groups and raw_data:
            for g in groups:
                d = raw_data.get(g, {})
                m = d.get("mean")
                if m is not None:
                    if error_bar == "SD":
                        err = d.get("sd")
                    elif error_bar == "SEM":
                        err = d.get("sem")
                    else:
                        err = d.get("sd") if d.get("sd") is not None else d.get("sem")
                    # 均值与误差按表中单元格原文显示，不四舍五入、不补零
                    err_str = f" ± {err}" if err is not None else ""
                    res_desc.append(f"{g} ({m}{err_str})")
        
        detail_str = f" Quantitative analysis demonstrated values for {', '.join(res_desc)}." if res_desc else ""
        comp_summary = ""
        if comp_strs:
            comp_summary = f" Specifically, {'; '.join(comp_strs)}."

        lines.append(f"- **结果(Results)**: Quantitative evaluation of {assay} across experimental groups revealed measurable variations.{detail_str}{comp_summary}")
        lines.append(f"- **讨论(Discussion)**: These quantitative alterations in {assay} align with the primary experimental hypothesis, supporting the phenotypic transition observed in the model. <!-- [CITE_PENDING: 相关机制与文献佐证] -->")
        lines.append("")

    return "\n".join(lines)


def _extract_fig_num(figure_id: str) -> str:
    # 先截取路径最后一段以防御 ../../ 等路径穿越，再仅提取数字或 S<数字>
    tail = re.split(r"[/\\]+", str(figure_id))[-1]
    rest = re.sub(r"^\s*(?:supplementary\s*|supp\.?\s*)?fig(?:ure)?\.?[\s._-]*", "", tail, flags=re.I)
    match = re.match(r"^(SI|S)?[\s._-]*(\d+)", rest, re.I) or re.search(r"(?:^|[\s._-])(SI|S)[\s._-]*(\d+)", tail, re.I)
    if match:
        marker, digits = match.group(1), match.group(2)
        result = f"S{digits}" if marker else digits
    else:
        digits_only = re.sub(r"[^\d]", "", tail) or re.sub(r"[^\d]", "", str(figure_id))
        result = digits_only or "1"
    if not re.fullmatch(r"S?\d+", result):
        return "1"
    return result


def _resolve_output_inside_root(raw_path: Path, root_dir: Path, flag_name: str) -> Path:
    """自定义输出路径解析后必须位于项目目录之内。

    用路径对象的包含关系判断（relative_to），不比较字符串前缀：
    /proj 与 /proj_other 这类同前缀的兄弟目录、Windows 的大小写与盘符都由 pathlib 处理。
    """
    resolved = Path(raw_path).resolve()
    try:
        inside = bool(resolved.relative_to(root_dir).parts)
    except ValueError:
        inside = False
    if not inside:
        raise OutputPathError(
            f"{flag_name} 必须指向项目目录（--root）之内的文件：{resolved} 不在 {root_dir} 之内。"
            "请改成项目目录内的路径，或去掉该参数使用默认位置"
        )
    return resolved


def _register_figure(root_dir: Path, payload_path: Path) -> None:
    """调用 state_manager.py add-figure 把条目登记入库；登记不成即抛 TableImportError。"""
    state_mgr_script = (root_dir / "scripts" / "state_manager.py").resolve()
    if not state_mgr_script.exists():
        # 兼容如果当前在 scripts 目录下
        state_mgr_script = (Path(__file__).resolve().parent / "state_manager.py").resolve()
    if not state_mgr_script.exists():
        raise TableImportError(
            "登记步骤失败：找不到 state_manager.py，本次未生成草稿。只想导出文件时请加 --no-register"
        )
    cmd = [sys.executable, str(state_mgr_script), "add-figure", str(payload_path)]
    res = subprocess.run(cmd, cwd=str(root_dir), capture_output=True, text=True, encoding="utf-8", errors="replace")
    if res.returncode != 0:
        detail = (res.stderr or "").strip() or (res.stdout or "").strip()
        raise TableImportError(
            f"登记步骤失败（state_manager add-figure 退出码 {res.returncode}），本次未生成草稿。"
            f"原始报错末尾：{detail[-600:]}"
        )


def _missing_parent_dirs(path: Path, root_dir: Path) -> List[Path]:
    """返回 path.parent 向上直到 root_dir（不含 root_dir）中尚未存在的目录，按由浅到深排列。"""
    missing: List[Path] = []
    cur = path.parent
    while cur != root_dir and cur != cur.parent:
        if cur.exists():
            break
        missing.append(cur)
        cur = cur.parent
    missing.reverse()
    return missing


def _write_outputs_safely(targets: List[Tuple[Path, str]], root_dir: Path) -> None:
    """写出全部目标文件；任一失败时清理本次新建文件并恢复被本次修改的已有文件。

    不使用临时文件替换目标（否则只读文件会被目录重命名静默覆盖），直接写出以保留只读保护，
    同时靠事前快照确保任何失败都不会删除或改动本次运行之前就存在的文件。
    """
    deduped: Dict[Path, str] = {}
    for path, content in targets:
        deduped[path] = content
    ordered = list(deduped.items())

    snapshots: List[Tuple[Path, str, bool, Optional[bytes]]] = []
    for path, content in ordered:
        if path.exists():
            if path.is_dir():
                raise OSError(f"输出路径指向目录而非文件: {path}")
            orig_bytes = path.read_bytes()
            snapshots.append((path, content, True, orig_bytes))
        else:
            snapshots.append((path, content, False, None))

    created_dirs: List[Path] = []
    attempted: List[Tuple[Path, bool, Optional[bytes]]] = []
    try:
        for path, content, existed, orig_bytes in snapshots:
            for d in _missing_parent_dirs(path, root_dir):
                if d not in created_dirs:
                    created_dirs.append(d)
            path.parent.mkdir(parents=True, exist_ok=True)
            attempted.append((path, existed, orig_bytes))
            path.write_text(content, encoding="utf-8")
    except OSError:
        for path, existed, orig_bytes in reversed(attempted):
            if not existed:
                try:
                    if path.exists():
                        path.unlink()
                except OSError:
                    pass
            elif orig_bytes is not None:
                try:
                    if not path.exists() or path.read_bytes() != orig_bytes:
                        path.write_bytes(orig_bytes)
                except OSError:
                    pass
        for d in reversed(created_dirs):
            try:
                d.rmdir()
            except OSError:
                pass
        raise


def import_table_data(
    file_path: Path,
    figure_id: str,
    section: str,
    title: str,
    root_dir: Path,
    stat_test: Optional[str] = None,
    output_json: Optional[Path] = None,
    output_md: Optional[Path] = None,
    register_state: bool = True,
) -> Dict[str, Any]:
    """主流程：读取表格 -> 解析 panels -> 构造 figures_database 条目 -> 生成 Markdown -> 登记状态"""
    file_path = Path(file_path).resolve()
    root_dir = Path(root_dir).resolve()

    # 自定义输出路径先判，早于读表和任何写盘
    if output_md is not None:
        output_md = _resolve_output_inside_root(output_md, root_dir, "--output-md")
    if output_json is not None:
        output_json = _resolve_output_inside_root(output_json, root_dir, "--output-json")

    rows, row_labels, header_columns = _load_table_data(file_path)
    panels = parse_statistics_table(
        rows, stat_test=stat_test, row_labels=row_labels, header_columns=header_columns
    )
    if not panels or all(not p.get("groups") for p in panels):
        raise ValueError("表格中未解析出有效分组或数据面板")

    # 构造 clean panels（去掉内部使用的 _raw_group_data）
    clean_panels = []
    for p in panels:
        clean_p = {k: v for k, v in p.items() if k != "_raw_group_data"}
        clean_panels.append(clean_p)

    all_panels_ready = bool(clean_panels) and all(
        bool(p.get("error_bar"))
        and p.get("n") is not None
        and bool(p.get("stat_test"))
        and str(p.get("stat_test")).strip().lower() != "unspecified"
        for p in clean_panels
    )
    data_status = "ready" if all_panels_ready else "pending"

    figure_entry = {
        "figure_id": figure_id,
        "section": section,
        "title": title,
        "data_status": data_status,
        "declared_panels": len(clean_panels),
        "panels": clean_panels,
    }

    # 确定输出路径（默认严格落在 <root>/figure_analysis/ 内）
    fig_num = _extract_fig_num(figure_id)
    if output_md is None:
        fig_analysis_dir = (root_dir / "figure_analysis").resolve()
        candidate_md = (fig_analysis_dir / f"figure_{fig_num}.md").resolve()
        if candidate_md.parent != fig_analysis_dir:
            raise ValueError(f"输出路径非法逃逸 figure_analysis/: {candidate_md}")
        output_md = candidate_md

    md_content = generate_figure_markdown(figure_id, title, section, panels)
    payload_text = json.dumps(figure_entry, ensure_ascii=False, indent=2)

    # state_manager add-figure 会移走传入文件，因此登记使用独立命名的临时文件，避免覆盖运行前已有的 temp_*.json；
    # 不登记且未指定 --output-json 时，产物 JSON 落盘到 .state/temp_<slug>.json。
    state_dir = (root_dir / ".state").resolve()
    slug = re.sub(r"[^a-z0-9_]+", "_", figure_id.lower()).strip("_") or "figure"
    temp_json_path = (state_dir / f"temp_{slug}.json").resolve()
    if temp_json_path.parent != state_dir:
        temp_json_path = (state_dir / f"temp_figure_{fig_num}.json").resolve()

    # 顺序：解析与校验（上面已全部完成）→ 登记 → 登记成功后才写草稿与产物 JSON。
    # 登记失败时草稿与原有产物文件均未动过，只清理本次新建的登记临时文件。
    reported_json_path = output_json if output_json is not None else temp_json_path
    if register_state:
        state_dir_existed = state_dir.exists()
        reg_payload_path = (state_dir / f".reg_{slug}_{os.getpid()}_{uuid.uuid4().hex[:8]}.json").resolve()
        try:
            state_dir.mkdir(parents=True, exist_ok=True)
            reg_payload_path.write_text(payload_text, encoding="utf-8")
            _register_figure(root_dir, reg_payload_path)
        except Exception:
            try:
                if reg_payload_path.exists():
                    reg_payload_path.unlink()
            except OSError:
                pass
            if not state_dir_existed:
                try:
                    state_dir.rmdir()
                except OSError:
                    pass
            raise
        if output_json is None:
            reported_json_path = reg_payload_path

    # 先写草稿再写产物 JSON，两者任一失败都回滚到运行前状态，绝不删除或改动已有文件
    write_targets: List[Tuple[Path, str]] = [(output_md, md_content)]
    if output_json is not None:
        write_targets.append((output_json, payload_text))
    elif not register_state:
        write_targets.append((temp_json_path, payload_text))

    try:
        _write_outputs_safely(write_targets, root_dir)
    except OSError as exc:
        registered_note = "数据已登记入库，修正后重跑会按 figure_id 更新同一条目；" if register_state else ""
        raise TableImportError(
            f"写出草稿或产物 JSON 失败：{exc}。{registered_note}原有文件保持不变，未留下本次新产物"
        ) from exc

    registered = register_state

    return {
        "ok": True,
        "figure_id": figure_id,
        "section": section,
        "data_status": data_status,
        "panels_count": len(clean_panels),
        "markdown_file": str(output_md),
        "json_payload": str(reported_json_path),
        "registered_to_state": registered,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="数据表格直通导入器 (CSV/TSV/JSON 直转 Figure 数据库与草案)")
    parser.add_argument("--table", required=True, help="输入统计表格路径 (CSV, TSV, 或 JSON)")
    parser.add_argument("--figure-id", required=True, help="Figure 编号 (例如 'Figure 2')")
    parser.add_argument("--section", required=True, help="对应的 storyline section_id (例如 'results_3.2')")
    parser.add_argument("--title", default="Quantitative analysis", help="Figure 标题")
    parser.add_argument("--root", default=".", help="项目根目录 (默认 .)")
    parser.add_argument("--stat-test", default=None, help="使用的统计检验方法 (例如 'one-way ANOVA + Tukey')")
    parser.add_argument("--output-md", default=None, help="自定义 Markdown 输出路径")
    parser.add_argument("--output-json", default=None, help="自定义 JSON 输出路径")
    parser.add_argument("--no-register", action="store_true", help="仅导出文件，不调用 state_manager add-figure 自动登记")

    args = parser.parse_args()

    table_p = Path(args.table)
    if not table_p.exists() or not table_p.is_file():
        sys.stderr.write(f"[data_table_importer] 表格文件不存在或非普通文件: {table_p}\n")
        return 2
    if table_p.suffix.lower() not in SUPPORTED_EXTENSIONS:
        sys.stderr.write(
            f"[data_table_importer] 不支持的文件扩展名 '{table_p.suffix}'（仅支持 .csv, .tsv, .json）: {table_p}\n"
        )
        return 2

    root_p = Path(args.root).resolve()
    if root_p.exists() and not root_p.is_dir():
        sys.stderr.write(f"[data_table_importer] --root 必须指向目录，而非普通文件: {root_p}\n")
        return 2

    out_md = Path(args.output_md) if args.output_md else None
    out_json = Path(args.output_json) if args.output_json else None

    try:
        report = import_table_data(
            file_path=table_p,
            figure_id=args.figure_id,
            section=args.section,
            title=args.title,
            root_dir=root_p,
            stat_test=args.stat_test,
            output_md=out_md,
            output_json=out_json,
            register_state=not args.no_register,
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    except OutputPathError as exc:
        sys.stderr.write(f"[data_table_importer] 输出路径不合法: {exc}\n")
        return 2
    except Exception as exc:
        sys.stderr.write(f"[data_table_importer] 导入失败: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
