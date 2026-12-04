#!/usr/bin/env python3
"""Render Response_to_Reviewers.docx from atomic JSON units."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from rebuttal_rules import (  # noqa: E402
    configure_utf8_stdio,
    has_valid_user_confirmation,
    is_no_change_text,
    is_pure_rebuttal_no_change,
    load_user_confirmations,
    resolve_cross_ref_target,
    validate_project_structure,
)
from risk_check import evaluate_project_risk  # noqa: E402

EMPTY_EMAIL_SHA256 = "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
_PLACEHOLDER_MARKERS = ("待ai", "ai_fill_required", "not provided by user", "[todo:")
_EXPLICIT_AI_PLACEHOLDER_MARKERS = ("待ai", "ai_fill_required", "[pending", "[todo:")
_EMAIL_TODO_WORD_RE = re.compile(r"\btodo\b", re.IGNORECASE)
_LEGACY_FALLBACK_EMAIL = (
    "Dear Editor and Reviewers,\n\n"
    "Thank you for your constructive comments. We revised the manuscript point by point and addressed each concern below.\n\n"
    "Sincerely,\nThe Authors"
)
INTERNAL_DRAFT_BANNER = (
    "[INTERNAL DRAFT ONLY, DO NOT SUBMIT: CONTAINS PLACEHOLDERS OR DEFERRED ITEMS]"
)
INTERNAL_DRAFT_UNCHECKED_BANNER = (
    "[INTERNAL DRAFT ONLY, DO NOT SUBMIT: RISK CHECK BYPASSED]"
)


class RenderInputError(Exception):
    """Raised on invalid project structure, corrupt JSON, missing dependency, or unwritable output."""


class UndraftedEmailError(Exception):
    """Raised when units/000_email.json is missing, empty, placeholder, or matches incoming/default email."""


class UnreadyContentError(Exception):
    """Raised when rendered fields still contain placeholders, deferred text, or invalid cross_ref."""


class RiskCheckError(Exception):
    """Raised when formal docx export fails project risk check."""


def _read_json_dict(path: Path, label: str) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RenderInputError(f"Invalid JSON in {label} ({path}): {exc}") from exc
    if not isinstance(data, dict):
        raise RenderInputError(f"Invalid JSON in {label} ({path}): top-level must be object")
    return data


def _load_units_strict(units_dir: Path) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    for p in sorted(units_dir.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RenderInputError(f"Invalid JSON in unit {p}: {exc}") from exc
        if not isinstance(data, dict):
            raise RenderInputError(f"Invalid JSON in unit {p}: top-level must be object")
        if "unit_id" not in data:
            sys.stderr.write(
                f"[render_docx] skip non-unit json {p.name} "
                f"(no 'unit_id'; not a reviewer-response unit)\n"
            )
            continue
        units.append(data)
    return units


def _simplify_ws_sha256(text: str) -> str:
    normalized = " ".join(text.split())
    return "sha256:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _is_placeholder_email(text: str) -> bool:
    low = text.strip().lower()
    if not low:
        return True
    if any(m in low for m in _PLACEHOLDER_MARKERS):
        return True
    if _EMAIL_TODO_WORD_RE.search(text):
        return True
    if _simplify_ws_sha256(text) == _simplify_ws_sha256(_LEGACY_FALLBACK_EMAIL):
        return True
    return False


def _is_explicit_ai_placeholder(value: object) -> bool:
    if not isinstance(value, str):
        return False
    s = value.strip()
    low = s.lower()
    if any(m in low for m in _EXPLICIT_AI_PLACEHOLDER_MARKERS):
        return True
    if s.startswith("【待"):
        return True
    return False


def _contains_not_provided(value: object) -> bool:
    if not isinstance(value, str):
        return False
    return "not provided by user" in value.strip().lower()


def _is_default_skeleton_evidence_table(cols: object, rows: object) -> bool:
    if not isinstance(cols, list) or not isinstance(rows, list):
        return False
    norm_cols = [str(c).strip() for c in cols]
    if norm_cols != ["Item", "Before", "After", "Evidence"]:
        return False
    if len(rows) != 1 or not isinstance(rows[0], list):
        return False
    norm_row = [str(cell).strip() for cell in rows[0]]
    return norm_row == [
        "Key correction",
        "Not provided by user",
        "Not provided by user",
        "Not provided by user",
    ]


def _check_rendered_field(
    label: str,
    value: object,
    *,
    allow_empty: bool = False,
    allow_ai_placeholder: bool = False,
    allow_deferred_npu: bool = False,
) -> None:
    text = value.strip() if isinstance(value, str) else ""
    if not text:
        if not allow_empty and not allow_ai_placeholder:
            raise UnreadyContentError(f"Unready content in {label}: empty text")
        return
    if _is_explicit_ai_placeholder(text) and not allow_ai_placeholder:
        raise UnreadyContentError(f"Unready content in {label}: explicit AI placeholder detected")
    if _contains_not_provided(text) and not allow_deferred_npu:
        raise UnreadyContentError(
            f"Unready content in {label}: contains 'Not provided by user' "
            f"(not allowed in formal export or missing valid deferred ledger confirmation)"
        )


def _resolve_incoming_email_sha256(state: dict[str, Any]) -> str | None:
    """Resolve incoming_email_sha256 with legacy two-step fallback.

    1. project_state.json["incoming_email_sha256"]
    2. Legacy project: recompute from input_identity.comments.path if readable .docx
    3. Unavailable: return None (caller emits warning and degrades to non-empty/non-placeholder check)
    """
    direct = state.get("incoming_email_sha256")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()

    identity = state.get("input_identity")
    if isinstance(identity, dict):
        comments_rec = identity.get("comments")
        if isinstance(comments_rec, dict) and isinstance(comments_rec.get("path"), str):
            cpath = Path(comments_rec["path"])
            if cpath.is_file():
                try:
                    from build_full_package import extract_incoming_email, read_docx

                    raw_text = read_docx(cpath)
                    incoming = extract_incoming_email(raw_text)
                    return _simplify_ws_sha256(incoming)
                except Exception:
                    return None
    return None


def _validate_email_unit(email_unit: dict[str, Any], state: dict[str, Any]) -> None:
    content = email_unit.get("content")
    raw_resp = content.get("response_en") if isinstance(content, dict) else ""
    resp_text = raw_resp.strip() if isinstance(raw_resp, str) else ""

    if _is_placeholder_email(resp_text):
        raise UndraftedEmailError(
            "units/000_email.json is undrafted (content.response_en is empty or contains placeholder markers). "
            "Overwrite 000_email.json with the author's outgoing cover letter, or pass --allow-undrafted-email."
        )

    incoming_sha = _resolve_incoming_email_sha256(state)
    if incoming_sha is None:
        sys.stderr.write(
            "WARNING: incoming_email_sha256 unavailable (legacy project without readable source comments); "
            "falling back to non-empty/non-placeholder check on 000_email.json.\n"
        )
        return

    if incoming_sha != EMPTY_EMAIL_SHA256:
        actual_sha = _simplify_ws_sha256(resp_text)
        if actual_sha == incoming_sha:
            raise UndraftedEmailError(
                "units/000_email.json is undrafted (content.response_en still matches incoming editorial email). "
                "Overwrite 000_email.json with the author's outgoing cover letter, or pass --allow-undrafted-email."
            )


def _import_docx():
    try:
        from docx import Document
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls
        from docx.shared import Inches, Pt, RGBColor
    except ImportError as exc:
        raise RenderInputError(
            "Missing required dependency 'python-docx'. Install via: pip install python-docx"
        ) from exc
    return Document, WD_TABLE_ALIGNMENT, WD_ALIGN_PARAGRAPH, parse_xml, nsdecls, Inches, Pt, RGBColor


def build_response_docx(
    project_root: Path,
    output_docx: Path,
    title: str = "Response to Reviewers",
    *,
    internal_draft: bool = False,
    allow_undrafted_email: bool = False,
    allow_placeholder: bool = False,
    allow_deferred: bool = False,
) -> Path:
    if (allow_placeholder or allow_deferred) and not internal_draft:
        raise RenderInputError(
            "--allow-placeholder and --allow-deferred require --internal-draft"
        )

    if output_docx.exists() and output_docx.is_dir():
        raise RenderInputError(f"Output docx path is an existing directory: {output_docx}")

    struct, struct_err = validate_project_structure(
        project_root,
        require_email=False,
        require_project_state=True,
        allow_missing_email_count_delta=True,
    )
    if struct_err is not None or struct is None:
        raise RenderInputError(struct_err or "Invalid project structure")

    ledger, ledger_err = load_user_confirmations(project_root)
    if ledger_err is not None:
        raise RenderInputError(ledger_err)

    Document, WD_TABLE_ALIGNMENT, WD_ALIGN_PARAGRAPH, parse_xml, nsdecls, Inches, Pt, RGBColor = _import_docx()

    state_data = struct["state"] or {}
    index_data = struct["index"]
    units = struct["units"]
    unit_map = struct["unit_map"]
    email_unit = struct["email_unit"]
    comment_units = struct["comment_units"]

    if not allow_undrafted_email:
        if email_unit is None:
            raise UndraftedEmailError(
                "Missing required email unit units/000_email.json. "
                "Create and author 000_email.json, or pass --allow-undrafted-email."
            )
        _validate_email_unit(email_unit, state_data)

    # Pre-render full-field content validation (exit 1, zero disk writes on failure).
    _check_rendered_field(
        "document title",
        title,
        allow_empty=False,
        allow_ai_placeholder=allow_placeholder,
        allow_deferred_npu=False,
    )

    valid_unit_ids = {
        str(u.get("unit_id", "")).strip()
        for u in comment_units
        if isinstance(u.get("unit_id"), str) and u.get("unit_id").strip()
    }
    deferred_unit_ids: set[str] = set()

    toc_obj = index_data.get("toc")
    reviewers = toc_obj.get("reviewers", []) if isinstance(toc_obj, dict) else []

    for rev_idx, rev_node in enumerate(reviewers):
        if not isinstance(rev_node, dict):
            continue
        rev_label = str(rev_node.get("label", f"Reviewer #{rev_idx + 1}"))
        _check_rendered_field(
            f"reviewer label ({rev_label})",
            rev_label,
            allow_empty=False,
            allow_ai_placeholder=allow_placeholder,
            allow_deferred_npu=False,
        )
        for sec_node in rev_node.get("sections", []) if isinstance(rev_node.get("sections"), list) else []:
            if not isinstance(sec_node, dict):
                continue
            sec_label = str(sec_node.get("label", ""))
            if sec_label:
                _check_rendered_field(
                    f"section label ({sec_label})",
                    sec_label,
                    allow_empty=True,
                    allow_ai_placeholder=allow_placeholder,
                    allow_deferred_npu=False,
                )
            for item in sec_node.get("items", []) if isinstance(sec_node.get("items"), list) else []:
                if not isinstance(item, dict):
                    continue
                uid = str(item.get("unit_id", ""))
                unit = unit_map.get(uid)
                if not unit or unit.get("section") == "email":
                    continue
                content = unit.get("content")
                if not isinstance(content, dict):
                    raise UnreadyContentError(f"Unit {uid} content must be object")

                _, xref_status = resolve_cross_ref_target(
                    unit,
                    comment_units,
                    valid_unit_ids=valid_unit_ids,
                    require_atomic_location=False,
                    require_modification_landing=False,
                    ledger=ledger,
                )
                if xref_status not in {"empty", "ok"}:
                    raise UnreadyContentError(f"Unit {uid} has invalid cross_ref ({xref_status})")
                valid_xref = xref_status == "ok"

                confirmed_deferred = has_valid_user_confirmation(unit, "deferred", ledger=ledger)
                if confirmed_deferred:
                    deferred_unit_ids.add(uid)
                unit_allow_deferred_npu = bool(allow_deferred and confirmed_deferred)

                _check_rendered_field(
                    f"{uid}.comment_number",
                    str(unit.get("comment_number", "")),
                    allow_empty=True,
                    allow_ai_placeholder=allow_placeholder,
                    allow_deferred_npu=False,
                )
                _check_rendered_field(
                    f"{uid}.title",
                    str(unit.get("title", "")),
                    allow_empty=False,
                    allow_ai_placeholder=allow_placeholder,
                    allow_deferred_npu=False,
                )
                if internal_draft:
                    _check_rendered_field(
                        f"{uid}.content.strategy",
                        content.get("strategy", ""),
                        allow_empty=True,
                        allow_ai_placeholder=allow_placeholder,
                        allow_deferred_npu=False,
                    )
                _check_rendered_field(
                    f"{uid}.content.reviewer_comment_en",
                    content.get("reviewer_comment_en", ""),
                    allow_empty=False,
                    allow_ai_placeholder=allow_placeholder,
                    allow_deferred_npu=False,
                )
                _check_rendered_field(
                    f"{uid}.content.response_en",
                    content.get("response_en", ""),
                    allow_empty=False,
                    allow_ai_placeholder=allow_placeholder,
                    allow_deferred_npu=unit_allow_deferred_npu,
                )

                raw_rev_en = content.get("revised_excerpt_en", "")
                revised_en = raw_rev_en.strip() if isinstance(raw_rev_en, str) else ""
                pure_rebuttal_nc = is_pure_rebuttal_no_change(content)
                rev_is_nc = is_no_change_text(revised_en)

                if valid_xref or pure_rebuttal_nc:
                    _check_rendered_field(
                        f"{uid}.content.revised_excerpt_en",
                        revised_en,
                        allow_empty=True,
                        allow_ai_placeholder=allow_placeholder,
                        allow_deferred_npu=unit_allow_deferred_npu,
                    )
                else:
                    if rev_is_nc:
                        raise UnreadyContentError(
                            f"Unit {uid} revised_excerpt_en is no-change without rebuttal strategy or valid cross_ref"
                        )
                    _check_rendered_field(
                        f"{uid}.content.revised_excerpt_en",
                        revised_en,
                        allow_empty=False,
                        allow_ai_placeholder=allow_placeholder,
                        allow_deferred_npu=unit_allow_deferred_npu,
                    )

                loc = content.get("atomic_location", {})
                if isinstance(loc, dict):
                    raw_heading = loc.get("manuscript_heading_context", "")
                    if isinstance(raw_heading, str) and raw_heading.strip():
                        _check_rendered_field(
                            f"{uid}.content.atomic_location.manuscript_heading_context",
                            raw_heading,
                            allow_empty=True,
                            allow_ai_placeholder=allow_placeholder,
                            allow_deferred_npu=False,
                        )

                ev = content.get("evidence", {})
                ev_table = ev.get("table", {}) if isinstance(ev, dict) else {}
                cols = ev_table.get("columns", []) if isinstance(ev_table, dict) else []
                rows = ev_table.get("rows", []) if isinstance(ev_table, dict) else []
                if isinstance(cols, list) and isinstance(rows, list) and cols and rows:
                    if not _is_default_skeleton_evidence_table(cols, rows):
                        for ci, col_name in enumerate(cols):
                            _check_rendered_field(
                                f"{uid}.content.evidence.table.columns[{ci}]",
                                str(col_name),
                                allow_empty=True,
                                allow_ai_placeholder=allow_placeholder,
                                allow_deferred_npu=unit_allow_deferred_npu,
                            )
                        for ri, row_data in enumerate(rows):
                            if not isinstance(row_data, list):
                                continue
                            for ci, val in enumerate(row_data[: len(cols)]):
                                _check_rendered_field(
                                    f"{uid}.content.evidence.table.rows[{ri}][{ci}]",
                                    str(val),
                                    allow_empty=True,
                                    allow_ai_placeholder=allow_placeholder,
                                    allow_deferred_npu=unit_allow_deferred_npu,
                                )

    if not internal_draft:
        risk_rc, risk_lines = evaluate_project_risk(project_root)
        if risk_rc != 0:
            msg = "\n".join(risk_lines).strip() or "RISK_CHECK: FAIL (hard risk detected)"
            raise RiskCheckError(msg)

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

    def _add_callout_box(
        doc_obj,
        text: str,
        box_title: str | None = None,
        bg_hex: str = "F8FAFC",
        border_hex: str = "3B82F6",
        italic: bool = False,
    ) -> None:
        table = doc_obj.add_table(rows=1, cols=1)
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

        if box_title:
            run_title = p.add_run(str(box_title) + "\n")
            run_title.bold = True
            run_title.font.size = Pt(10)
            run_title.font.name = "Arial"
            run_title.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

        run_text = p.add_run(text)
        run_text.font.size = Pt(10)
        run_text.font.name = "Arial"
        run_text.italic = italic
        run_text.font.color.rgb = RGBColor(0x37, 0x41, 0x51)

        p_after = doc_obj.add_paragraph()
        p_after.paragraph_format.space_before = Pt(0)
        p_after.paragraph_format.space_after = Pt(4)

    doc = Document()

    # Set margins to standard 1 inch
    for section in doc.sections:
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

    if allow_placeholder or allow_deferred or internal_draft:
        banner_text = (
            INTERNAL_DRAFT_BANNER
            if (allow_placeholder or allow_deferred)
            else INTERNAL_DRAFT_UNCHECKED_BANNER
        )
        _add_callout_box(
            doc,
            banner_text,
            box_title="INTERNAL DRAFT NOTICE",
            bg_hex="FEF2F2",
            border_hex="DC2626",
            italic=False,
        )

    # Email / Overview section if present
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
        if not isinstance(email_content, dict):
            email_content = {}
        raw_email_text = email_content.get("response_en", "")
        email_text = raw_email_text.strip() if isinstance(raw_email_text, str) else ""
        if email_text:
            p_em = doc.add_paragraph()
            p_em.paragraph_format.space_before = Pt(4)
            p_em.paragraph_format.space_after = Pt(12)
            p_em.paragraph_format.line_spacing = 1.15
            r = p_em.add_run(email_text)
            r.font.name = "Arial"
            r.font.size = Pt(10.5)

    # Traverse reviewers and comments
    toc_obj = index_data.get("toc")
    reviewers = toc_obj.get("reviewers", []) if isinstance(toc_obj, dict) else []
    if not isinstance(reviewers, list) or not reviewers:
        comment_units = [u for u in units if u.get("section") != "email"]
        comment_units.sort(key=lambda u: (u.get("order", 0), str(u.get("unit_id", ""))))
        reviewers = [
            {
                "label": "Comments",
                "sections": [
                    {"label": "All", "items": [{"unit_id": u["unit_id"]} for u in comment_units]}
                ],
            }
        ]

    for rev_idx, rev_node in enumerate(reviewers):
        if not isinstance(rev_node, dict):
            continue
        rev_label = rev_node.get("label", f"Reviewer #{rev_idx + 1}")
        doc.add_page_break()

        h_rev = doc.add_heading(level=1)
        h_rev.paragraph_format.space_before = Pt(12)
        h_rev.paragraph_format.space_after = Pt(8)
        r_rev = h_rev.add_run(str(rev_label))
        r_rev.font.name = "Arial"
        r_rev.font.size = Pt(16)
        r_rev.bold = True
        r_rev.font.color.rgb = RGBColor(0x0F, 0x4C, 0x81)

        for sec_node in rev_node.get("sections", []) if isinstance(rev_node.get("sections"), list) else []:
            if not isinstance(sec_node, dict):
                continue
            sec_label = str(sec_node.get("label", ""))
            if sec_label and sec_label.lower() not in {"all", "default"}:
                h_sec = doc.add_heading(level=2)
                h_sec.paragraph_format.space_before = Pt(10)
                h_sec.paragraph_format.space_after = Pt(6)
                r_sec = h_sec.add_run(sec_label)
                r_sec.font.name = "Arial"
                r_sec.font.size = Pt(13)
                r_sec.bold = True
                r_sec.font.color.rgb = RGBColor(0x1F, 0x29, 0x37)

            for item in sec_node.get("items", []) if isinstance(sec_node.get("items"), list) else []:
                if not isinstance(item, dict):
                    continue
                uid = item.get("unit_id")
                unit = unit_map.get(uid)
                if not unit or unit.get("section") == "email":
                    continue

                content = unit.get("content", {})
                if not isinstance(content, dict):
                    content = {}
                c_num = unit.get("comment_number", "")
                c_title = unit.get("title", f"Comment {c_num}")
                raw_strat = content.get("strategy", "")
                strategy = raw_strat.strip() if isinstance(raw_strat, str) else ""

                # Heading for Comment
                h_c = doc.add_heading(level=3)
                h_c.paragraph_format.space_before = Pt(12)
                h_c.paragraph_format.space_after = Pt(4)
                r_c = h_c.add_run(f"Comment {c_num}: {c_title}")
                r_c.font.name = "Arial"
                r_c.font.size = Pt(11.5)
                r_c.bold = True
                r_c.font.color.rgb = RGBColor(0x11, 0x18, 0x27)

                # Hide internal strategy tags by default; only show with --internal-draft
                if internal_draft and strategy:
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

                if allow_deferred and uid in deferred_unit_ids:
                    r_def = h_c.add_run("  [INTERNAL DRAFT: DEFERRED]")
                    r_def.font.name = "Arial"
                    r_def.font.size = Pt(9.5)
                    r_def.bold = True
                    r_def.font.color.rgb = RGBColor(0xDC, 0x26, 0x26)

                # 1. Reviewer Comment Box
                raw_c_en = content.get("reviewer_comment_en", "")
                c_en = raw_c_en.strip() if isinstance(raw_c_en, str) else ""
                _add_callout_box(
                    doc,
                    c_en,
                    box_title="Reviewer Comment:",
                    bg_hex="F9FAFB",
                    border_hex="9CA3AF",
                    italic=True,
                )

                # 2. Response to Reviewer
                raw_resp_en = content.get("response_en", "")
                resp_en = raw_resp_en.strip() if isinstance(raw_resp_en, str) else ""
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
                raw_rev_en = content.get("revised_excerpt_en", "")
                revised_en = raw_rev_en.strip() if isinstance(raw_rev_en, str) else ""
                is_no_change = is_no_change_text(revised_en)

                if not is_no_change and revised_en:
                    loc = content.get("atomic_location", {})
                    raw_heading = loc.get("manuscript_heading_context", "") if isinstance(loc, dict) else ""
                    heading = raw_heading.strip() if isinstance(raw_heading, str) else ""
                    if heading.lower() in {"", "none", "n/a"}:
                        heading = ""
                    loc_suffix = f" ({heading})" if heading else ""
                    _add_callout_box(
                        doc,
                        revised_en,
                        box_title=f"Changes in Manuscript{loc_suffix}:",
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

                # 4. Evidence Table/Text if present (skip default unfilled skeleton table)
                ev = content.get("evidence", {})
                ev_table = ev.get("table", {}) if isinstance(ev, dict) else {}
                cols = ev_table.get("columns", []) if isinstance(ev_table, dict) else []
                rows = ev_table.get("rows", []) if isinstance(ev_table, dict) else []
                if (
                    isinstance(cols, list)
                    and isinstance(rows, list)
                    and cols
                    and rows
                    and not _is_default_skeleton_evidence_table(cols, rows)
                ):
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
                        if not isinstance(row_data, list):
                            continue
                        for ci, val in enumerate(row_data[: len(cols)]):
                            row_cells[ci].text = str(val)
                            for p in row_cells[ci].paragraphs:
                                if p.runs:
                                    p.runs[0].font.size = Pt(8.5)
                                    p.runs[0].font.name = "Arial"

                # Separator
                p_sep = doc.add_paragraph()
                p_sep.paragraph_format.space_before = Pt(4)
                p_sep.paragraph_format.space_after = Pt(8)

    tmp_docx = output_docx.parent / f".{output_docx.name}.{os.getpid()}.tmp"
    try:
        output_docx.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(tmp_docx))
        os.replace(tmp_docx, output_docx)
    except OSError as exc:
        try:
            if tmp_docx.exists():
                tmp_docx.unlink()
        except OSError:
            pass
        raise RenderInputError(f"Failed to write output docx '{output_docx}': {exc}") from exc

    return output_docx


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Render Response_to_Reviewers.docx from atomic JSON units")
    parser.add_argument("--project-root", required=True)
    parser.add_argument(
        "--output-docx",
        default="",
        help="Destination docx path. Defaults to <project_root>/Response_to_Reviewers.docx",
    )
    parser.add_argument("--title", default="Response to Reviewers")
    parser.add_argument(
        "--internal-draft",
        action="store_true",
        help="Show internal strategy tags in Comment headings for internal review",
    )
    parser.add_argument(
        "--allow-undrafted-email",
        action="store_true",
        help="Skip missing or unoverwritten 000_email.json check for internal draft preview",
    )
    parser.add_argument(
        "--allow-placeholder",
        action="store_true",
        help="Allow explicit AI placeholders in internal draft export (requires --internal-draft)",
    )
    parser.add_argument(
        "--allow-deferred",
        action="store_true",
        help="Allow ledger-confirmed deferred units in internal draft export (requires --internal-draft)",
    )
    args = parser.parse_args()

    root = Path(args.project_root)
    out_docx = Path(args.output_docx) if args.output_docx else root / "Response_to_Reviewers.docx"

    try:
        build_response_docx(
            root,
            out_docx,
            title=args.title,
            internal_draft=args.internal_draft,
            allow_undrafted_email=args.allow_undrafted_email,
            allow_placeholder=args.allow_placeholder,
            allow_deferred=args.allow_deferred,
        )
    except (UndraftedEmailError, UnreadyContentError, RiskCheckError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except RenderInputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"ERROR: Unexpected render_docx failure ({exc.__class__.__name__}: {exc})", file=sys.stderr)
        return 2

    print(f"WROTE docx: {out_docx}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
