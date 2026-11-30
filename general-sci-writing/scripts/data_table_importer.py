#!/usr/bin/env python3
"""Data Table Importer for scientific statistics tables (CSV, TSV, JSON).

允许科研人员直接输入 CSV/TSV/JSON 统计表格，自动解析后登记入库（figures_database.json 等），
并生成对应的结果与讨论草案（figure_analysis/figure_{N}.md），
免去从数据画成图再由 AI 用 OCR 反向读图的繁琐倒挂。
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
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


SUPPORTED_EXTENSIONS = {".csv", ".tsv", ".json"}


def _load_table_file(file_path: Path) -> List[Dict[str, Any]]:
    """读取 CSV、TSV 或 JSON 表格数据并返回非空字典列表"""
    suffix = file_path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持的表格文件扩展名: {suffix}（仅支持 .csv/.tsv/.json）")

    text = file_path.read_text(encoding="utf-8-sig")
    if not text.strip():
        raise ValueError(f"表格文件为空，无有效数据: {file_path}")

    if suffix == ".json":
        data = json.loads(text)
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
        for idx, item in enumerate(rows):
            if not isinstance(item, dict):
                raise ValueError(f"JSON 表格第 {idx} 项必须为对象(dict): {file_path}")
            if item:
                valid_rows.append(item)
        if not valid_rows:
            raise ValueError(f"JSON 表格无有效数据行: {file_path}")
        return valid_rows

    # CSV 或 TSV
    delimiter = "\t" if suffix == ".tsv" else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    if not reader.fieldnames or not any((fn or "").strip() for fn in reader.fieldnames):
        raise ValueError(f"表格缺少有效表头: {file_path}")

    rows = []
    for r in reader:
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
    if not rows:
        raise ValueError(f"表格仅包含表头或无有效数据行: {file_path}")
    return rows


def _try_parse_num(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if math.isnan(val):
            return None
        return float(val)
    s = str(val).strip()
    # 移除常见的测量符号如 ±, %, *
    s_clean = re.sub(r"[^\d\.\-eE+]", "", s)
    if not s_clean:
        return None
    try:
        return float(s_clean)
    except ValueError:
        return None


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
) -> List[Dict[str, Any]]:
    """解析通用统计表格行列表，提取 panels 结构"""
    if not rows:
        return []

    # Collect all keys across rows (in case some rows omit optional columns like p_value)
    keys_set = set()
    for r in rows:
        keys_set.update(r.keys())
    keys = list(keys_set)

    def find_col(candidates: List[str], explicit: Optional[str]) -> Optional[str]:
        if explicit and explicit in keys:
            return explicit
        # First exact match (case-insensitive)
        for cand in candidates:
            for k in keys:
                if k.lower() == cand.lower():
                    return k
        # Second word boundary / prefix / substring match for longer candidates
        for cand in candidates:
            if len(cand) <= 2:
                continue
            for k in keys:
                if cand.lower() in k.lower():
                    return k
        return None

    c_panel = find_col(["panel", "subpanel", "figure_panel", "part"], panel_col)
    c_group = find_col(["group", "treatment", "condition", "arm", "sample"], group_col) or keys[0]
    c_metric = find_col(["metric", "assay", "variable", "endpoint", "parameter", "target"], metric_col)
    c_mean = find_col(["mean", "value", "avg", "average", "median", "response"], mean_col)
    c_sd = find_col(["sd", "std", "std_dev", "stdev"], sd_col)
    c_sem = find_col(["sem", "se", "std_err", "stderr"], sem_col)
    c_p = find_col(["p_value", "p-value", "pvalue", "p_val", "p.val", "p"], p_col)
    c_sig = find_col(["sig", "significance", "stars", "asterisks"], sig_col)
    c_n = find_col(["n", "sample_size", "count", "replicates"], n_col)
    c_err_type = find_col(["error_bar", "error_type", "err_type"], None)
    c_stat_test = find_col(["stat_test", "statistical_test", "test_method", "test"], None)

    # 按 panel 分组，若无 panel 列则全表视为 Panel A
    grouped_rows: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        p_name = str(r.get(c_panel, "A")).strip() if c_panel else "A"
        if not p_name:
            p_name = "A"
        # 规整为单字母大写（如 a -> A, panel A -> A）
        m = re.search(r"([A-Za-z])", p_name)
        if m:
            p_name = m.group(1).upper()
        grouped_rows.setdefault(p_name, []).append(r)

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

        for r in p_rows:
            if c_err_type and not detected_err_type:
                et = str(r.get(c_err_type, "") or "").strip()
                if et:
                    detected_err_type = et
            if c_stat_test and not detected_stat_test:
                st = str(r.get(c_stat_test, "") or "").strip()
                if st:
                    detected_stat_test = st

            grp = str(r.get(c_group, "")).strip()
            if not grp:
                continue
            if grp not in groups:
                groups.append(grp)

            if c_metric and r.get(c_metric):
                assay = str(r.get(c_metric)).strip()

            mean_val = _try_parse_num(r.get(c_mean)) if c_mean else None
            sd_val = _try_parse_num(r.get(c_sd)) if c_sd else None
            sem_val = _try_parse_num(r.get(c_sem)) if c_sem else None
            p_val = _try_parse_num(r.get(c_p)) if c_p else None
            sig_val = str(r.get(c_sig, "")).strip() if c_sig else ""
            n_val = _try_parse_num(r.get(c_n)) if c_n else None

            if sd_val is not None:
                has_sd_val = True
            if sem_val is not None:
                has_sem_val = True
            if n_val is not None:
                detected_n = int(n_val)

            group_values[grp] = {
                "mean": mean_val,
                "sd": sd_val,
                "sem": sem_val,
                "p": p_val,
                "sig": sig_val,
            }

        if detected_err_type:
            error_bar = detected_err_type
        elif has_sd_val:
            error_bar = "SD"
        elif has_sem_val:
            error_bar = "SEM"
        elif c_sd:
            error_bar = "SD"
        elif c_sem:
            error_bar = "SEM"
        else:
            error_bar = None

        effective_stat_test = (stat_test or "").strip() or detected_stat_test or "unspecified"

        # 尝试构建组间对比 (通常以第一个组作为 Control / 基线)
        if len(groups) >= 2:
            baseline = groups[0]
            for comp_grp in groups[1:]:
                info = group_values.get(comp_grp, {})
                p_v = info.get("p")
                s_v = info.get("sig")
                # 如果没有星号但有 p 值，自动生成星号
                if not s_v and p_v is not None:
                    if p_v < 0.001:
                        s_v = "***"
                    elif p_v < 0.01:
                        s_v = "**"
                    elif p_v < 0.05:
                        s_v = "*"
                    else:
                        s_v = "ns"
                comparisons.append({
                    "pair": [comp_grp, baseline],
                    "sig": s_v or "ns",
                    "p": p_v,
                    "source": "statistical_table",
                })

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
            sig = c.get("sig", "ns")
            p_val = c.get("p")
            p_str = f" (p={p_val})" if p_val is not None else ""
            if len(pair) == 2:
                comp_strs.append(f"{pair[0]} vs {pair[1]} = {sig}{p_str}")
        lines.append(f"- **组间比较**: {', '.join(comp_strs) if comp_strs else '无显著差异或未提供配对比较'}")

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
                    err_str = f" ± {err:.2f}" if err is not None else ""
                    res_desc.append(f"{g} ({m:.2f}{err_str})")
        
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

    rows = _load_table_file(file_path)
    panels = parse_statistics_table(rows, stat_test=stat_test)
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
    if not output_md:
        fig_analysis_dir = (root_dir / "figure_analysis").resolve()
        fig_analysis_dir.mkdir(parents=True, exist_ok=True)
        candidate_md = (fig_analysis_dir / f"figure_{fig_num}.md").resolve()
        if not str(candidate_md).startswith(str(fig_analysis_dir) + os.sep):
            raise ValueError(f"输出路径非法逃逸 figure_analysis/: {candidate_md}")
        output_md = candidate_md
    else:
        output_md = Path(output_md).resolve()
        output_md.parent.mkdir(parents=True, exist_ok=True)

    md_content = generate_figure_markdown(figure_id, title, section, panels)
    output_md.write_text(md_content, encoding="utf-8")

    # 如果指定了 output_json，写到该路径且保留；state_manager add-figure 会删除传入文件，
    # 因此注册时使用 .state/ 下的临时 payload 文件。
    if output_json is not None:
        output_json = Path(output_json).resolve()
        output_json.parent.mkdir(parents=True, exist_ok=True)
        output_json.write_text(json.dumps(figure_entry, ensure_ascii=False, indent=2), encoding="utf-8")

    state_dir = (root_dir / ".state").resolve()
    slug = re.sub(r"[^a-z0-9_]+", "_", figure_id.lower()).strip("_") or "figure"
    temp_json_path = (state_dir / f"temp_{slug}.json").resolve()
    if not str(temp_json_path).startswith(str(state_dir) + os.sep):
        temp_json_path = (state_dir / f"temp_figure_{fig_num}.json").resolve()
    if register_state or output_json is None:
        state_dir.mkdir(parents=True, exist_ok=True)
        temp_json_path.write_text(json.dumps(figure_entry, ensure_ascii=False, indent=2), encoding="utf-8")

    registered = False
    if register_state:
        state_mgr_script = (root_dir / "scripts" / "state_manager.py").resolve()
        if not state_mgr_script.exists():
            # 兼容如果当前在 scripts 目录下
            state_mgr_script = (Path(__file__).resolve().parent / "state_manager.py").resolve()

        if state_mgr_script.exists():
            import subprocess
            cmd = [sys.executable, str(state_mgr_script), "add-figure", str(temp_json_path)]
            res = subprocess.run(cmd, cwd=str(root_dir), capture_output=True, text=True, encoding="utf-8", errors="replace")
            if res.returncode == 0:
                registered = True
            else:
                sys.stderr.write(f"[data_table_importer] state_manager add-figure failed: {res.stderr}\n")

    return {
        "ok": True,
        "figure_id": figure_id,
        "section": section,
        "data_status": data_status,
        "panels_count": len(clean_panels),
        "markdown_file": str(output_md),
        "json_payload": str(output_json if output_json is not None else temp_json_path),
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
    except Exception as exc:
        sys.stderr.write(f"[data_table_importer] 导入失败: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())
