#!/usr/bin/env python3
"""Render Response_to_Reviewers.docx from atomic JSON units."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Inches, Pt, RGBColor

from unit_glob import load_units


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _set_cell_background(cell, color_hex: str) -> None:
    shading_elm = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{color_hex}"/>')
    cell._tc.get_or_add_tcPr().append(shading_elm)


def _set_cell_margins(cell, top=100, bottom=100, left=150, right=150) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="{top}" w:type="dxa"/>'
        f'<w:bottom w:w="{bottom}" w:type="dxa"/>'
        f'<w:left w:w="{left}" w:type="dxa"/>'
        f'<w:right w:w="{right}" w:type="dxa"/>'
        f'</w:tcMar>'
    )
    tcPr.append(tcMar)


def _set_cell_left_border(cell, color_hex: str, size: int = 24) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    borders = parse_xml(
        f'<w:tcBorders {nsdecls("w")}>'
        f'<w:top w:val="none"/>'
        f'<w:left w:val="single" w:sz="{size}" w:space="0" w:color="{color_hex}"/>'
        f'<w:bottom w:val="none"/>'
        f'<w:right w:val="none"/>'
        f'</w:tcBorders>'
    )
    tcPr.append(borders)


def _add_callout_box(doc: Document, text: str, title: str | None = None, bg_hex: str = "F8FAFC", border_hex: str = "3B82F6", italic: bool = False) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    table.columns[0].width = Inches(6.5)

    cell = table.cell(0, 0)
    _set_cell_background(cell, bg_hex)
    _set_cell_margins(cell, top=120, bottom=120, left=180, right=180)
    _set_cell_left_border(cell, border_hex, size=24)

    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(2)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.15

    if title:
        run_title = p.add_run(str(title) + chr(10))
        run_title.bold = True
        run_title.font.size = Pt(10)
        run_title.font.name = "Arial"
        run_title.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

    run_text = p.add_run(text)
    run_text.font.size = Pt(10)
    run_text.font.name = "Arial"
    run_text.italic = italic
    run_text.font.color.rgb = RGBColor(0x37, 0x41, 0x51)

    p_after = doc.add_paragraph()
    p_after.paragraph_format.space_before = Pt(0)
    p_after.paragraph_format.space_after = Pt(4)


def build_response_docx(project_root: Path, output_docx: Path, title: str = "Response to Reviewers") -> Path:
    units_dir = project_root / "units"
    index_p = project_root / "index.json"

    units = load_units(units_dir)
    unit_map = {u.get("unit_id", ""): u for u in units}

    index_data = read_json(index_p) if index_p.exists() else {}

    doc = Document()

    # Set margins to standard 1 inch
    sections = doc.sections
    for section in sections:
        section.top_margin = Inches(1.0)
        section.bottom_margin = Inches(1.0)
        section.left_margin = Inches(1.0)
        section.right_margin = Inches(1.0)

    # Document Title
    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(0)
    p_title.paragraph_format.space_after = Pt(18)
    p_title.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run_title = p_title.add_run(title)
    run_title.font.name = "Arial"
    run_title.font.size = Pt(22)
    run_title.bold = True
    run_title.font.color.rgb = RGBColor(0x0F, 0x4C, 0x81)

    # Email / Overview section if present
    email_unit = unit_map.get("u-000-email")
    if email_unit:
        h_email = doc.add_heading(level=1)
        h_email.paragraph_format.space_before = Pt(12)
        h_email.paragraph_format.space_after = Pt(6)
        r_email = h_email.add_run("Overview / Letter to the Editor")
        r_email.font.name = "Arial"
        r_email.font.size = Pt(16)
        r_email.bold = True
        r_email.font.color.rgb = RGBColor(0x0F, 0x4C, 0x81)

        email_content = email_unit.get("content", {})
        email_text = email_content.get("response_en", "").strip()
        if email_text:
            p_em = doc.add_paragraph()
            p_em.paragraph_format.space_before = Pt(4)
            p_em.paragraph_format.space_after = Pt(12)
            p_em.paragraph_format.line_spacing = 1.15
            r = p_em.add_run(email_text)
            r.font.name = "Arial"
            r.font.size = Pt(10.5)

    # Traverse reviewers and comments
    reviewers = index_data.get("toc", {}).get("reviewers", [])
    if not reviewers:
        # Fallback if no toc in index.json: sort comment units
        comment_units = [u for u in units if u.get("section") != "email"]
        comment_units.sort(key=lambda u: (u.get("order", 0), str(u.get("unit_id", ""))))
        reviewers = [{"label": "Comments", "sections": [{"label": "All", "items": [{"unit_id": u["unit_id"]} for u in comment_units]}]}]

    for rev_idx, rev_node in enumerate(reviewers):
        rev_label = rev_node.get("label", f"Reviewer #{rev_idx+1}")
        doc.add_page_break()

        h_rev = doc.add_heading(level=1)
        h_rev.paragraph_format.space_before = Pt(12)
        h_rev.paragraph_format.space_after = Pt(8)
        r_rev = h_rev.add_run(rev_label)
        r_rev.font.name = "Arial"
        r_rev.font.size = Pt(16)
        r_rev.bold = True
        r_rev.font.color.rgb = RGBColor(0x0F, 0x4C, 0x81)

        for sec_node in rev_node.get("sections", []):
            sec_label = sec_node.get("label", "")
            if sec_label and sec_label.lower() not in {"all", "default"}:
                h_sec = doc.add_heading(level=2)
                h_sec.paragraph_format.space_before = Pt(10)
                h_sec.paragraph_format.space_after = Pt(6)
                r_sec = h_sec.add_run(sec_label)
                r_sec.font.name = "Arial"
                r_sec.font.size = Pt(13)
                r_sec.bold = True
                r_sec.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

            for item in sec_node.get("items", []):
                uid = item.get("unit_id")
                unit = unit_map.get(uid)
                if not unit or unit.get("section") == "email":
                    continue

                content = unit.get("content", {})
                c_num = unit.get("comment_number", "")
                c_title = unit.get("title", f"Comment {c_num}")
                strategy = content.get("strategy", "").strip()

                # Heading for Comment
                h_c = doc.add_heading(level=3)
                h_c.paragraph_format.space_before = Pt(12)
                h_c.paragraph_format.space_after = Pt(4)
                r_c = h_c.add_run(f"Comment {c_num}: {c_title}")
                r_c.font.name = "Arial"
                r_c.font.size = Pt(11.5)
                r_c.bold = True
                r_c.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

                if strategy:
                    r_strat = h_c.add_run(f"  [{strategy}]")
                    r_strat.font.name = "Arial"
                    r_strat.font.size = Pt(9.5)
                    r_strat.bold = False
                    if strategy in {"Push back", "Respectfully disagree with evidence"}:
                        r_strat.font.color.rgb = RGBColor(0xDC, 0x26, 0x26)
                    elif strategy in {"Partial", "Partially accept with bounded revision"}:
                        r_strat.font.color.rgb = RGBColor(0xD9, 0x77, 0x06)
                    else:
                        r_strat.font.color.rgb = RGBColor(0x16, 0xA3, 0x4A)

                # 1. Reviewer Comment Box
                c_en = content.get("reviewer_comment_en", "").strip()
                _add_callout_box(
                    doc,
                    c_en,
                    title="Reviewer Comment:",
                    bg_hex="F9FAFB",
                    border_hex="9CA3AF",
                    italic=True,
                )

                # 2. Response to Reviewer
                resp_en = content.get("response_en", "").strip()
                p_resp_label = doc.add_paragraph()
                p_resp_label.paragraph_format.space_before = Pt(4)
                p_resp_label.paragraph_format.space_after = Pt(2)
                r_rl = p_resp_label.add_run("Response:")
                r_rl.bold = True
                r_rl.font.name = "Arial"
                r_rl.font.size = Pt(10.5)
                r_rl.font.color.rgb = RGBColor(0x0F, 0x4C, 0x81)

                p_resp = doc.add_paragraph()
                p_resp.paragraph_format.space_before = Pt(2)
                p_resp.paragraph_format.space_after = Pt(6)
                p_resp.paragraph_format.line_spacing = 1.15
                r_rt = p_resp.add_run(resp_en)
                r_rt.font.name = "Arial"
                r_rt.font.size = Pt(10)

                # 3. Revised Excerpt / Changes in Manuscript
                revised_en = content.get("revised_excerpt_en", "").strip()
                no_change_words = {"无", "none", "n/a", "no change", "not applicable", "无需修改", "无修改"}
                is_no_change = revised_en.lower() in no_change_words

                if not is_no_change and revised_en:
                    loc = content.get("atomic_location", {})
                    m_uid = loc.get("manuscript_unit_id", "")
                    loc_suffix = f" (Location: {m_uid})" if m_uid and m_uid != "none" else ""
                    _add_callout_box(
                        doc,
                        revised_en,
                        title=f"Changes in Manuscript{loc_suffix}:",
                        bg_hex="EFF6FF",
                        border_hex="2563EB",
                        italic=False,
                    )
                elif is_no_change:
                    p_nc = doc.add_paragraph()
                    p_nc.paragraph_format.space_before = Pt(2)
                    p_nc.paragraph_format.space_after = Pt(6)
                    r_nc_label = p_nc.add_run("Changes in Manuscript: ")
                    r_nc_label.bold = True
                    r_nc_label.font.name = "Arial"
                    r_nc_label.font.size = Pt(9.5)
                    r_nc_text = p_nc.add_run("None (No manuscript change required).")
                    r_nc_text.font.name = "Arial"
                    r_nc_text.font.size = Pt(9.5)
                    r_nc_text.italic = True
                    r_nc_text.font.color.rgb = RGBColor(0x6B, 0x72, 0x80)

                # 4. Evidence Table/Text if present
                ev = content.get("evidence", {})
                ev_table = ev.get("table", {})
                cols = ev_table.get("columns", [])
                rows = ev_table.get("rows", [])
                if cols and rows:
                    p_ev = doc.add_paragraph()
                    p_ev.paragraph_format.space_before = Pt(4)
                    p_ev.paragraph_format.space_after = Pt(2)
                    r_ev = p_ev.add_run("Evidence Summary Table:")
                    r_ev.bold = True
                    r_ev.font.name = "Arial"
                    r_ev.font.size = Pt(9.5)

                    tbl = doc.add_table(rows=len(rows) + 1, cols=len(cols))
                    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
                    tbl.autofit = True
                    hdr_cells = tbl.rows[0].cells
                    for ci, col_name in enumerate(cols):
                        hdr_cells[ci].text = str(col_name)
                        _set_cell_background(hdr_cells[ci], "E2E8F0")
                        for p in hdr_cells[ci].paragraphs:
                            if p.runs:
                                p.runs[0].font.bold = True
                                p.runs[0].font.size = Pt(9)
                                p.runs[0].font.name = "Arial"
                    for ri, row_data in enumerate(rows):
                        row_cells = tbl.rows[ri + 1].cells
                        for ci, val in enumerate(row_data):
                            row_cells[ci].text = str(val)
                            for p in row_cells[ci].paragraphs:
                                if p.runs:
                                    p.runs[0].font.size = Pt(8.5)
                                    p.runs[0].font.name = "Arial"

                # Separator
                p_sep = doc.add_paragraph()
                p_sep.paragraph_format.space_before = Pt(4)
                p_sep.paragraph_format.space_after = Pt(8)

    output_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_docx))
    return output_docx


def main() -> int:
    parser = argparse.ArgumentParser(description="Render Response_to_Reviewers.docx from atomic JSON units")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--output-docx", default="", help="Destination docx path. Defaults to <project_root>/Response_to_Reviewers.docx")
    parser.add_argument("--title", default="Response to Reviewers")
    args = parser.parse_args()

    root = Path(args.project_root)
    out_docx = Path(args.output_docx) if args.output_docx else root / "Response_to_Reviewers.docx"

    build_response_docx(root, out_docx, title=args.title)
    print(f"WROTE docx: {out_docx}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
