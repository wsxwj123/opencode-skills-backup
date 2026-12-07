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
import tempfile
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

# G1-A: 未识别列名的疑似统计列检测词表与备注/单位豁免尾词
_BENIGN_SUFFIX_TOKENS = frozenset(
    {"note", "notes", "comment", "comments", "remark", "remarks", "unit", "units"}
)
_SUSPECTED_STAT_BIGRAMS = frozenset(
    {
        "std_err",
        "std_error",
        "p_val",
        "p_value",
        "p_adj",
        "adj_p",
        "q_val",
        "q_value",
        "sample_size",
    }
)
_SUSPECTED_STAT_TOKENS = frozenset(
    {
        "mean",
        "avg",
        "average",
        "median",
        "sd",
        "std",
        "stdev",
        "sem",
        "se",
        "stderr",
        "pval",
        "pvalue",
        "padj",
        "fdr",
        "qval",
        "sig",
        "signif",
        "significance",
        "replicates",
        "iqr",
        "ci",
    }
)

_STATE_ROLLBACK_FILES = (
    "figures_database.json",
    "writing_progress.json",
    "context_memory.md",
    "storyline.json",
)


def _tokenize_col_name(col_name: Any) -> List[str]:
    """列名拆词规范化：去首尾空白、驼峰拆词、非字母数字转下划线、转小写并按 _ 切分。"""
    s = str(col_name).strip()
    if not s:
        return []
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", s)
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).lower().strip("_")
    return [tok for tok in s.split("_") if tok]


def _is_suspected_stat_column(col_name: Any) -> bool:
    """判断未识别列名是否疑似统计列（排除普通备注与单位后缀）。"""
    tokens = _tokenize_col_name(col_name)
    if not tokens:
        return False
    if tokens[-1] in _BENIGN_SUFFIX_TOKENS:
        return False
    for idx in range(len(tokens) - 1):
        if f"{tokens[idx]}_{tokens[idx + 1]}" in _SUSPECTED_STAT_BIGRAMS:
            return True
    return any(tok in _SUSPECTED_STAT_TOKENS for tok in tokens)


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
    out_ignored_columns: Optional[List[str]] = None,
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

    recognized_cols = {
        c
        for c in (
            c_group,
            c_panel,
            c_metric,
            c_mean,
            c_sd,
            c_sem,
            c_p,
            c_sig,
            c_n,
            c_err_type,
            c_stat_test,
        )
        if c is not None
    }
    suspected_cols: List[str] = []
    ignored_cols: List[str] = []
    seen_unrecognized: set[str] = set()
    for col in columns:
        if col in recognized_cols or col in seen_unrecognized:
            continue
        seen_unrecognized.add(col)
        if _is_suspected_stat_column(col):
            suspected_cols.append(col)
        else:
            ignored_cols.append(col)
    if suspected_cols:
        col_list = "、".join(suspected_cols)
        raise TableImportError(
            f"表头包含疑似统计列 {col_list}，不在受支持别名内，请改用规范列名或删除后重跑"
        )
    if out_ignored_columns is not None:
        out_ignored_columns.clear()
        out_ignored_columns.extend(ignored_cols)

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
        seen_metrics_lower: Dict[str, Tuple[str, str]] = {}
        detected_err_type = None
        detected_stat_test = None
        has_sd_val = False
        has_sem_val = False
        n_by_group: Dict[str, Optional[int]] = {}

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

            if c_metric:
                metric_val = _cell_text(r.get(c_metric))
                if metric_val is not None:
                    metric_key = metric_val.lower()
                    if seen_metrics_lower and metric_key not in seen_metrics_lower:
                        first_metric, first_row_label = next(iter(seen_metrics_lower.values()))
                        raise TableImportError(
                            f"面板 {p_name} 出现多个不同指标名（{first_metric} 与 {metric_val}，"
                            f"分别位于{first_row_label}与{row_label}），请拆分为不同 panel 或修正指标名后重跑"
                        )
                    if metric_key not in seen_metrics_lower:
                        seen_metrics_lower[metric_key] = (metric_val, row_label)
                        assay = metric_val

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
            n_by_group[grp] = n_val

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

        n_vals = list(n_by_group.values())
        if n_vals and all(v is not None for v in n_vals) and len(set(n_vals)) == 1:
            detected_n: Optional[int] = n_vals[0]
        else:
            detected_n = None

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
            "n_by_group": n_by_group,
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
        n_by_group = p.get("n_by_group")
        stat_test = p.get("stat_test") or "unspecified"
        raw_data = p.get("_raw_group_data", {})

        lines.append(f"## Panel {p_name}: {assay} (Table-Imported)")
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
        if isinstance(n_by_group, dict) and groups:
            group_ns = [(g, n_by_group.get(g)) for g in groups]
            non_null_ns = [v for _, v in group_ns if v is not None]
            if len(non_null_ns) == len(group_ns) and len(group_ns) > 0:
                has_n = True
                if len(set(non_null_ns)) == 1:
                    n_display = str(non_null_ns[0])
                else:
                    n_display = "; ".join(f"{g}: {v}" for g, v in group_ns)
            elif non_null_ns:
                has_n = False
                n_display = "; ".join(
                    f"{g}: {v if v is not None else 'N/A'}" for g, v in group_ns
                )
            else:
                has_n = False
                n_display = "需作者核实"
        else:
            has_n = n_val is not None
            n_display = str(n_val) if n_val is not None else "需作者核实"

        has_stat = bool(stat_test) and str(stat_test).strip().lower() != "unspecified"
        if has_err and has_n and has_stat:
            lines.append(f"- **统计参数**: 误差棒类型={error_bar}; n={n_display}; 统计学检验={stat_test}")
        else:
            lines.append(
                f"- **❓待确认**: 误差棒类型={error_bar or '需作者核实'}; "
                f"n={n_display}; "
                f"统计学检验={stat_test if has_stat else '需作者核实'}"
            )

        # 生成结果草案 (Results)，仅忠实呈现表中可读内容，不编造差异或假设支持结论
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

        if res_desc and comp_strs:
            results_sentence = (
                f"Summary values for {assay} were {', '.join(res_desc)}. "
                f"Reported group comparisons were {'; '.join(comp_strs)}."
            )
        elif res_desc:
            results_sentence = (
                f"Summary values for {assay} were {', '.join(res_desc)}. "
                "No between-group statistical comparisons were provided in the table."
            )
        elif comp_strs:
            results_sentence = (
                f"Groups recorded for {assay} were {', '.join(groups)}. "
                f"Reported group comparisons were {'; '.join(comp_strs)}."
            )
        else:
            results_sentence = (
                f"Groups recorded for {assay} were {', '.join(groups)}. "
                "No summary values or between-group statistical comparisons were provided in the table."
            )

        lines.append(f"- **结果(Results)**: {results_sentence}")
        lines.append(
            f"- **讨论(Discussion)**: Interpret the recorded {assay} measurements strictly against "
            "the study design, statistical comparisons, and prior literature; do not infer unsupported "
            "group differences or causal mechanisms. <!-- [CITE_PENDING: 相关机制与文献佐证] -->"
        )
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


def _rollback_snapshots(
    attempted: List[Tuple[Path, bool, Optional[bytes]]],
    created_dirs: List[Path],
) -> List[Tuple[Path, str]]:
    """按事前快照回滚文件与新建空目录，返回未能恢复的路径与错误原因列表。"""
    failed: List[Tuple[Path, str]] = []
    for path, existed, orig_bytes in reversed(attempted):
        if not existed:
            try:
                if os.path.lexists(str(path)):
                    path.unlink()
            except OSError as exc:
                failed.append((path, str(exc)))
        elif orig_bytes is not None:
            try:
                if not path.exists() or path.read_bytes() != orig_bytes:
                    path.write_bytes(orig_bytes)
            except OSError as exc:
                failed.append((path, str(exc)))
    for d in reversed(created_dirs):
        try:
            d.rmdir()
        except OSError:
            pass
    return failed


def _write_outputs_safely(
    targets: List[Tuple[Path, str]], root_dir: Path
) -> Tuple[List[Tuple[Path, bool, Optional[bytes]]], List[Path]]:
    """写出全部目标文件并返回回滚快照；任一失败时回滚本次改动。"""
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
        failed = _rollback_snapshots(attempted, created_dirs)
        for p, reason in failed:
            sys.stderr.write(f"[data_table_importer] 回滚未能恢复文件 {p}: {reason}\n")
        raise
    return attempted, created_dirs


def _snapshot_state_files(root_dir: Path) -> List[Tuple[Path, bool, Optional[bytes]]]:
    """保存 state_manager add-figure 联动的 4 个状态文件事前快照。"""
    snaps: List[Tuple[Path, bool, Optional[bytes]]] = []
    for fname in _STATE_ROLLBACK_FILES:
        p = (root_dir / fname).resolve()
        if p.exists() and p.is_file():
            snaps.append((p, True, p.read_bytes()))
        else:
            snaps.append((p, False, None))
    return snaps


def _panel_n_is_ready(panel: Dict[str, Any]) -> bool:
    nbg = panel.get("n_by_group")
    if isinstance(nbg, dict) and nbg:
        return all(v is not None for v in nbg.values())
    return panel.get("n") is not None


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
    """主流程：读取表格 -> 解析 panels -> 先写输出并保留快照 -> 按需登记并在失败时全量回滚。"""
    file_path = Path(file_path).resolve()
    root_dir = Path(root_dir).resolve()

    # 自定义输出路径先判，早于读表和任何写盘
    if output_md is not None:
        output_md = _resolve_output_inside_root(output_md, root_dir, "--output-md")
    if output_json is not None:
        output_json = _resolve_output_inside_root(output_json, root_dir, "--output-json")

    rows, row_labels, header_columns = _load_table_data(file_path)
    ignored_columns: List[str] = []
    panels = parse_statistics_table(
        rows,
        stat_test=stat_test,
        row_labels=row_labels,
        header_columns=header_columns,
        out_ignored_columns=ignored_columns,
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
        and _panel_n_is_ready(p)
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

    state_dir = (root_dir / ".state").resolve()
    slug = re.sub(r"[^a-z0-9_]+", "_", figure_id.lower()).strip("_") or "figure"
    temp_json_path = (state_dir / f"temp_{slug}.json").resolve()
    if temp_json_path.parent != state_dir:
        temp_json_path = (state_dir / f"temp_figure_{fig_num}.json").resolve()

    reported_json_path = output_json if output_json is not None else temp_json_path

    # G3-A：先写草稿与产物 JSON（保留事前快照），写盘失败时 4 个状态文件一字节未动
    write_targets: List[Tuple[Path, str]] = [(output_md, md_content)]
    if output_json is not None:
        write_targets.append((output_json, payload_text))
    elif not register_state:
        write_targets.append((temp_json_path, payload_text))

    try:
        out_attempted, out_created_dirs = _write_outputs_safely(write_targets, root_dir)
    except OSError as exc:
        raise TableImportError(
            f"写出草稿或产物 JSON 失败: {exc}。原有文件与状态文件均保持不变，未留下本次新产物"
        ) from exc

    if register_state:
        state_snapshots = _snapshot_state_files(root_dir)
        try:
            with tempfile.TemporaryDirectory(prefix="gsw_table_reg_") as tmp_dir:
                reg_payload_path = Path(tmp_dir) / f"{slug}.json"
                reg_payload_path.write_text(payload_text, encoding="utf-8")
                if output_json is None:
                    reported_json_path = reg_payload_path
                _register_figure(root_dir, reg_payload_path)
        except Exception:
            failed_state = _rollback_snapshots(state_snapshots, [])
            failed_out = _rollback_snapshots(out_attempted, out_created_dirs)
            for p, reason in failed_state + failed_out:
                sys.stderr.write(f"[data_table_importer] 回滚未能恢复文件 {p}: {reason}\n")
            raise

    return {
        "ok": True,
        "figure_id": figure_id,
        "section": section,
        "data_status": data_status,
        "panels_count": len(clean_panels),
        "markdown_file": str(output_md),
        "json_payload": str(reported_json_path),
        "registered_to_state": register_state,
        "ignored_columns": ignored_columns,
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
        if report.get("ignored_columns"):
            cols_str = ", ".join(report["ignored_columns"])
            sys.stderr.write(f"[data_table_importer] 提示: 已忽略未识别列 {cols_str}\n")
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
