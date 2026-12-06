import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ref_section import is_reference_heading  # noqa: E402

_SECTION_GATE_IMPORT_ERROR = None
try:
    from section_gate import (  # noqa: E402
        GateEnvError,
        load_storyline_sections,
        locate_section_drafts,
        storyline_section_ids,
        validate_section_id,
    )
    from prewrite_gate import (  # noqa: E402
        _evaluate_prev_blind_review,
        _hint_draft_rel,
    )
except Exception as _imp_exc:  # pragma: no cover - broken deployment fallback
    _SECTION_GATE_IMPORT_ERROR = f"{type(_imp_exc).__name__}: {_imp_exc}"
    GateEnvError = None
    load_storyline_sections = None
    locate_section_drafts = None
    storyline_section_ids = None
    validate_section_id = None
    _evaluate_prev_blind_review = None
    _hint_draft_rel = None

# Default pandoc reference template bundled with this skill: locks body to
# Times New Roman 12pt and headings to TNR bold (see make_reference_docx.py).
DEFAULT_REFERENCE_DOC = Path(__file__).resolve().parent.parent / "templates" / "reference.docx"


def reference_doc_candidates():
    """模板可能在的几个位置，按优先级。

    只认 skill 布局（scripts/../templates/）会在**部署后的项目里必然落空**：
    /init 只把 templates/*.json 扁平拷到项目根，既不建 templates/ 也不拷 .docx，
    于是 scripts/../templates/reference.docx 指向一个不存在的文件 → docx 永远产不出，
    而文档给的补救命令读的又正好是同一个缺失文件（死循环）。
    第 3 个候选正是 make_reference_docx.py 的默认落点，补救跑完 merge 就能接上。
    """
    seen, out = set(), []
    for p in (DEFAULT_REFERENCE_DOC,
              Path.cwd() / "templates" / "reference.docx",
              Path.cwd() / "reference.docx"):
        key = str(p)
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def resolve_reference_doc(explicit=None):
    """返回第一个存在的模板路径；一个都没有返回 None。显式指定的必须存在。"""
    if explicit:
        return explicit if os.path.exists(explicit) else None
    for cand in reference_doc_candidates():
        if cand.exists():
            return str(cand)
    return None

DEFAULT_PATTERNS = [
    "01_Abstract*.md",
    "02_Introduction*.md",
    "03_Methods*.md",
    "04_Results*.md",
    "05_Discussion*.md",
    "06_Conclusion*.md",
    "07_References*.md",
    "*.md",
]


def expand_citation_numbers(raw):
    out = []
    for part in re.split(r"[;,]", str(raw)):
        item = part.strip()
        if not item:
            continue
        m = re.match(r"^(\d+)\s*-\s*(\d+)$", item)
        if m:
            a = int(m.group(1))
            b = int(m.group(2))
            lo, hi = (a, b) if a <= b else (b, a)
            # 区间上限与 state_manager.expand_citation_numbers /
            # manuscript_index.expand_citation_group 同口径(hi-lo<500)：
            # 超限拒绝展开并留痕，否则 [1-10000000] 这种能吃掉几个 GB 内存。
            if hi - lo >= 500:
                print(f"warning: citation range {a}-{b} exceeds limit "
                      f"(hi-lo<500), expansion skipped", file=sys.stderr)
                continue
            out.extend(range(lo, hi + 1))
            continue
        if item.isdigit():
            out.append(int(item))
    # stable unique
    seen = set()
    uniq = []
    for n in out:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    return uniq


def collect_citation_numbers(text):
    numbers = []
    pattern = re.compile(r"\[(\d+(?:\s*[-,;]\s*\d+)*)\]")
    for m in pattern.finditer(text or ""):
        numbers.extend(expand_citation_numbers(m.group(1)))
    seen = set()
    uniq = []
    for n in numbers:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    return uniq


def natural_key(text):
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def leading_index(path):
    name = os.path.basename(path)
    m = re.match(r"^\s*(\d+)", name)
    return int(m.group(1)) if m else 9999


def discover_markdown_files(manuscript_dir, patterns):
    included = []
    seen = set()
    for pattern in patterns:
        for path in sorted(glob.glob(os.path.join(manuscript_dir, pattern)), key=natural_key):
            name = os.path.basename(path)
            lower = name.lower()
            # 排除合并产物与上一轮中间稿（与 prewrite_gate.py / abbreviation_consistency.py
            # 的排除口径同构）：否则默认 *.md 会把 Draft_RoundN_Manuscript.md 旧稿并回来。
            if lower in {"full_manuscript.md"} or lower.startswith("draft_round"):
                continue
            if path in seen:
                continue
            seen.add(path)
            included.append(path)
    included.sort(key=lambda p: (leading_index(p), natural_key(os.path.basename(p))))
    return included


def load_references(index_file):
    if not os.path.exists(index_file):
        return []
    with open(index_file, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("references", "items", "entries", "data"):
            value = data.get(key)
            if isinstance(value, list):
                return value
    return []


def format_reference_entry(entry, number, style="vancouver"):
    if not isinstance(entry, dict):
        return f"{number}. {str(entry).strip()}"
    citation = str(entry.get("citation") or "").strip()
    if citation:
        return f"{number}. {citation}"
    if style == "nature":
        authors = entry.get("authors") or entry.get("author") or "Unknown Author"
        title = entry.get("title") or "Untitled"
        journal = entry.get("journal") or "Unknown Journal"
        year = entry.get("year") or "n.d."
        volume = entry.get("volume") or ""
        pages = entry.get("pages") or ""
        vol_pages = f"{volume}, {pages}".strip(", ").strip()
        if vol_pages:
            return f"{number}. {authors}. {title}. {journal} {vol_pages} ({year})."
        return f"{number}. {authors}. {title}. {journal} ({year})."
    authors = entry.get("authors") or entry.get("author") or "Unknown Author"
    title = entry.get("title") or "Untitled"
    journal = entry.get("journal") or "Unknown Journal"
    year = entry.get("year") or "n.d."
    volume = entry.get("volume") or ""
    pages = entry.get("pages") or ""
    tail = f"{year};{volume}:{pages}".strip(":").strip(";")
    doi = entry.get("doi") or ""
    doi_part = f" doi:{doi}" if doi else ""
    if tail:
        return f"{number}. {authors}. {title}. {journal}. {tail}.{doi_part}".rstrip()
    return f"{number}. {authors}. {title}. {journal}.{doi_part}".rstrip()


def split_out_references_section(content):
    """Remove markdown References/参考文献 block and return body + extracted entries."""
    lines = content.splitlines()
    out = []
    refs = []
    in_refs = False
    current = None
    # 参考文献段标题口径统一在 ref_section.py：此前这里的正则认不得
    # Bibliography / **References** / 参考文献：，那三种写法下各节的参考列表
    # 会被当成正文原样并进合并稿。
    next_heading = re.compile(r"^\s{0,3}#{1,6}\s+")
    numbered = re.compile(r"^\s*(\d+)\.\s+(.*)\s*$")
    for line in lines:
        if not in_refs and is_reference_heading(line):
            in_refs = True
            current = None
            continue
        if in_refs:
            if next_heading.match(line):
                in_refs = False
                current = None
                out.append(line)
                continue
            m = numbered.match(line)
            if m:
                refs.append(m.group(2).strip())
                current = len(refs) - 1
                continue
            if current is not None and line.strip():
                refs[current] = (refs[current] + " " + line.strip()).strip()
            continue
        out.append(line)
    body = "\n".join(out).strip()
    return body, refs


def merge_markdown_files(files, relocate_references=False):
    parts = []
    local_refs = []
    for file_path in files:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read().strip()
        if relocate_references:
            content, refs = split_out_references_section(content)
            local_refs.extend(refs)
        if content:
            parts.append(content)
    merged = "\n\n---\n\n".join(parts).strip() + ("\n" if parts else "")
    return merged, local_refs


def validate_merge_precheck(files, index_file):
    report = {
        "ok": True,
        "index_file": index_file,
        "references_count": 0,
        "citations_used": [],
        "out_of_range": [],
        "warnings": [],
        "errors": [],
    }
    refs = load_references(index_file) if index_file else []
    report["references_count"] = len(refs)
    if len(refs) == 0:
        report["warnings"].append("literature_index is missing or empty; citation range check skipped")
        return report

    used = []
    for path in files:
        try:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
            used.extend(collect_citation_numbers(text))
        except Exception as e:
            report["warnings"].append(f"failed reading {path}: {e}")
    seen = set()
    uniq = []
    for n in used:
        if n not in seen:
            seen.add(n)
            uniq.append(n)
    uniq.sort()
    report["citations_used"] = uniq
    report["out_of_range"] = [n for n in uniq if n < 1 or n > len(refs)]
    if report["out_of_range"]:
        report["ok"] = False
        report["errors"].append(
            f"citation numbers out of range: {report['out_of_range'][:20]}, references_count={len(refs)}"
        )
    return report


def convert_docx(output_md, output_docx, reference_doc=None):
    pandoc_bin = shutil.which("pandoc")
    if not pandoc_bin:
        return {
            "attempted": False,
            "ok": False,
            "reason": "pandoc_not_found",
            "message": "Pandoc not found in PATH. Docx generation skipped."
        }
    cmd = [pandoc_bin, "-f", "markdown+superscript+subscript", output_md, "-o", output_docx]
    if reference_doc:
        cmd.extend(["--reference-doc", reference_doc])
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
        return {"attempted": True, "ok": True, "output_docx": output_docx}
    except subprocess.CalledProcessError as e:
        return {
            "attempted": True,
            "ok": False,
            "reason": "pandoc_failed",
            "stderr": (e.stderr or "").strip()
        }


def is_final_merge_mode(output_md, generate_docx):
    """Determine whether the merge call targets a final manuscript deliverable."""
    if generate_docx:
        return True
    if not output_md:
        return True
    raw_norm = str(output_md).replace("\\", "/").rstrip("/")
    literal_base = raw_norm.rsplit("/", 1)[-1].lower()
    if literal_base == "full_manuscript.md":
        return True
    try:
        os.stat(output_md)
    except FileNotFoundError:
        pass
    except (OSError, RuntimeError):
        return True
    try:
        resolved_name = Path(output_md).resolve().name.lower()
    except (OSError, RuntimeError):
        return True
    return resolved_name == "full_manuscript.md"


def resolve_project_root(manuscript_dir):
    """Resolve and strictly bind manuscript_dir to <project_root>/manuscripts.

    Returns (ok, project_root, m_dir, expected_manuscripts, detail).
    """
    try:
        m_dir = Path(manuscript_dir).resolve()
    except (OSError, RuntimeError) as exc:
        raw_path = Path(manuscript_dir)
        return False, raw_path.parent, raw_path, raw_path.parent / "manuscripts", str(exc)

    project_root = m_dir.parent.resolve()
    expected_manuscripts = project_root / "manuscripts"
    same_dir = False
    if expected_manuscripts.is_dir():
        try:
            same_dir = os.path.samefile(m_dir, expected_manuscripts)
        except OSError:
            same_dir = False
    if not same_dir:
        detail = (
            f"--manuscript-dir ({m_dir}) does not match "
            f"expected manuscripts directory ({expected_manuscripts})."
        )
        return False, project_root, m_dir, expected_manuscripts, detail
    return True, project_root, m_dir, expected_manuscripts, ""


def _extract_raw_section_id(item):
    """Extract raw section id from a storyline section dict without silent coercion."""
    if "id" in item and item["id"] is not None:
        raw_id = item["id"]
        if isinstance(raw_id, str) and raw_id.strip():
            return raw_id.strip()
        if raw_id == "" and "section_id" in item and item["section_id"] is not None:
            fallback = item["section_id"]
            if isinstance(fallback, str) and fallback.strip():
                return fallback.strip()
        return None
    if "section_id" in item and item["section_id"] is not None:
        raw_sec_id = item["section_id"]
        if isinstance(raw_sec_id, str) and raw_sec_id.strip():
            return raw_sec_id.strip()
    return None


def load_validated_storyline_ids(project_root):
    """Strictly validate storyline.json location, structure, and section IDs."""
    storyline_path = project_root / "storyline.json"
    if os.path.islink(storyline_path) and not storyline_path.exists():
        raise GateEnvError(
            f"Dangling symlink for storyline.json at {storyline_path}.",
            "storyline_unreadable",
        )
    if not storyline_path.exists():
        raise GateEnvError(
            f"Missing storyline.json at {storyline_path}.",
            "storyline_unreadable",
        )
    try:
        resolved_storyline = storyline_path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise GateEnvError(
            f"Cannot resolve storyline.json at {storyline_path}: {exc}",
            "storyline_unreadable",
        ) from exc
    try:
        resolved_storyline.relative_to(project_root)
    except ValueError as exc:
        raise GateEnvError(
            f"storyline.json at {storyline_path} resolves outside project root ({resolved_storyline}).",
            "storyline_unreadable",
        ) from exc
    if not resolved_storyline.is_file():
        raise GateEnvError(
            f"storyline.json at {storyline_path} is not a regular file.",
            "storyline_unreadable",
        )

    try:
        raw_text = resolved_storyline.read_text(encoding="utf-8")
        payload = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise GateEnvError(
            f"Cannot parse storyline.json at {storyline_path}: {exc}",
            "storyline_unreadable",
        ) from exc

    if not isinstance(payload, dict):
        raise GateEnvError(
            f"Invalid storyline.json at {storyline_path}: top level must be a JSON object.",
            "storyline_unreadable",
        )
    raw_sections = payload.get("sections")
    if not isinstance(raw_sections, list) or not raw_sections:
        raise GateEnvError(
            f"Invalid storyline.json at {storyline_path}: 'sections' must be a non-empty list.",
            "storyline_unreadable",
        )

    for idx, item in enumerate(raw_sections):
        if not isinstance(item, dict):
            raise GateEnvError(
                f"Invalid storyline.json at {storyline_path}: sections[{idx}] must be a JSON object.",
                "storyline_unreadable",
            )
        sid = _extract_raw_section_id(item)
        if not sid:
            raise GateEnvError(
                f"Invalid storyline.json at {storyline_path}: sections[{idx}] missing valid section id.",
                "storyline_unreadable",
            )
        try:
            validate_section_id(sid)
        except GateEnvError as exc:
            raise GateEnvError(
                f"Invalid section id in storyline.json at sections[{idx}]: {exc}",
                "storyline_unreadable",
            ) from exc

    sections = load_storyline_sections(project_root)
    raw_ids = storyline_section_ids(sections)
    if len(raw_ids) != len(raw_sections):
        raise GateEnvError(
            f"Invalid storyline.json at {storyline_path}: malformed section entry detected.",
            "storyline_unreadable",
        )

    seen = set()
    dedup_ids = []
    for sid in raw_ids:
        try:
            validate_section_id(sid)
        except GateEnvError as exc:
            raise GateEnvError(
                f"Invalid section id in storyline.json: {exc}",
                "storyline_unreadable",
            ) from exc
        if sid not in seen:
            seen.add(sid)
            dedup_ids.append(sid)
    if not dedup_ids:
        raise GateEnvError(
            f"Invalid storyline.json at {storyline_path}: no valid section ids found.",
            "storyline_unreadable",
        )
    return dedup_ids


def _format_root_cli_arg(project_root):
    """Return (root_arg, cd_prefix) tailored to current working directory."""
    try:
        cwd_resolved = Path.cwd().resolve()
        in_root = os.path.samefile(cwd_resolved, project_root)
    except OSError:
        in_root = False
    if in_root:
        return ".", ""
    root_posix = project_root.as_posix()
    root_arg = f'"{root_posix}"' if any(ch.isspace() for ch in root_posix) else root_posix
    return root_arg, f"cd {root_arg} && "


def _build_section_next_command(
    project_root,
    section,
    reason,
    draft_file,
    draft_missing,
    conflict_files,
    all_sections,
):
    """Build actionable recovery command template for an unverified section."""
    root_arg, cd_prefix = _format_root_cli_arg(project_root)

    if draft_missing:
        placeholder_rel = _hint_draft_rel(project_root, section, None, all_sections)
        check_cmd = (
            f"python3 scripts/section_gate.py --root {root_arg} "
            f"--section {section} --file {placeholder_rel} --json"
        )
        return (
            f"未在 manuscripts/ 找到该节稿件，请先补写对应稿件或修订 storyline.json 并重新签字。"
            f"完成后运行 {check_cmd} 并执行独立盲检与签发。"
        )

    if draft_file is None:
        files_text = "、".join(conflict_files) if conflict_files else "manuscripts/<多份冲突文件>"
        check_cmd = (
            f"python3 scripts/section_gate.py --root {root_arg} "
            f"--section {section} --file manuscripts/<节文件>.md --json"
        )
        return (
            f"检测到该节存在多份匹配稿件（{files_text}），请合并或清理至单节单文件。"
            f"随后对唯一节文件运行 {check_cmd} 并完成独立盲检与签发。"
        )

    pack_cmd = (
        f"{cd_prefix}python3 scripts/delegate_review.py pack "
        f'--checklist "[DOD_CHECKLIST]" --gate section-dod '
        f"--workdir .review_return/{section} "
        f"--files {draft_file} storyline.json literature_index.json"
    )
    finalize_cmd = (
        f"python3 scripts/section_gate.py --root {root_arg} "
        f"--section {section} --file {draft_file} "
        f'--finalize --checklist "[DOD_CHECKLIST]"'
    )
    manual_cmd = (
        f"python3 scripts/section_gate.py --root {root_arg} "
        f"--section {section} --file {draft_file} "
        f'--manual-release "<用户原话>"'
    )

    if reason == "review_pending":
        return (
            f"请先执行 {pack_cmd} 完成独立盲检，再运行 {finalize_cmd}。"
            f"仅当用户当轮明确指示跳过盲检时可改跑 {manual_cmd}。"
            f"执行前须将 [DOD_CHECKLIST] 替换为实际清单路径。"
        )

    check_cmd = (
        f"python3 scripts/section_gate.py --root {root_arg} "
        f"--section {section} --file {draft_file} --json"
    )
    return (
        f"请先运行 {check_cmd}，再执行 {pack_cmd} 与 {finalize_cmd}。"
        f"仅当用户当轮明确指示跳过盲检时可在检查通过后改跑 {manual_cmd}。"
        f"执行前须将 [DOD_CHECKLIST] 替换为实际清单路径。"
    )


def check_sections_review_pass(manuscript_dir, output_md, generate_docx):
    """Verify per-section review_pass markers before merging.

    Returns (blocked_report_or_None, section_gate_obj_or_None, warn_line_or_None).
    Does not write to disk or stderr.
    """
    is_final = is_final_merge_mode(output_md, generate_docx)
    mode = "final" if is_final else "non_final"

    if _SECTION_GATE_IMPORT_ERROR is not None or _evaluate_prev_blind_review is None:
        detail = _SECTION_GATE_IMPORT_ERROR or "section_gate or prewrite_gate unavailable"
        if is_final:
            return (
                {
                    "ok": False,
                    "error": "section_gate_unavailable",
                    "mode": "final",
                    "detail": detail,
                    "message": "Final merge blocked: section_gate or prewrite_gate module is unavailable.",
                },
                None,
                None,
            )
        try:
            proj_str = str(Path(manuscript_dir).resolve().parent)
        except (OSError, RuntimeError):
            proj_str = str(Path(manuscript_dir).parent)
        return (
            None,
            {
                "ok": False,
                "mode": "non_final",
                "project_root": proj_str,
                "sections_checked": [],
                "unverified_sections": [],
                "warning_code": "section_gate_unavailable",
                "warning": f"section_gate_unavailable: {detail}",
            },
            "SECTION_GATE_WARN: non-final merge proceeded without section_gate module (section_gate_unavailable)",
        )

    dir_ok, project_root, m_dir, expected_manuscripts, dir_detail = resolve_project_root(manuscript_dir)
    if not dir_ok:
        if is_final:
            return (
                {
                    "ok": False,
                    "error": "manuscript_dir_mismatch",
                    "mode": "final",
                    "manuscript_dir": str(m_dir),
                    "expected_manuscripts_dir": str(expected_manuscripts),
                    "message": "Final merge blocked: --manuscript-dir must resolve to <project_root>/manuscripts.",
                },
                None,
                None,
            )
        return (
            None,
            {
                "ok": False,
                "mode": "non_final",
                "project_root": str(project_root),
                "sections_checked": [],
                "unverified_sections": [],
                "warning_code": "manuscript_dir_mismatch",
                "warning": f"manuscript_dir_mismatch: {dir_detail}",
            },
            "SECTION_GATE_WARN: non-final merge proceeded with non-standard manuscript_dir (manuscript_dir_mismatch)",
        )

    try:
        sections_checked = load_validated_storyline_ids(project_root)
    except GateEnvError as exc:
        detail = str(exc)
        storyline_path = str(project_root / "storyline.json")
        if is_final:
            return (
                {
                    "ok": False,
                    "error": "storyline_unreadable",
                    "mode": "final",
                    "project_root": str(project_root),
                    "storyline_path": storyline_path,
                    "detail": detail,
                    "message": "Final merge blocked: storyline.json is missing or invalid.",
                },
                None,
                None,
            )
        return (
            None,
            {
                "ok": False,
                "mode": "non_final",
                "project_root": str(project_root),
                "sections_checked": [],
                "unverified_sections": [],
                "warning_code": "storyline_unreadable",
                "warning": f"storyline_unreadable: {detail}",
            },
            "SECTION_GATE_WARN: non-final merge proceeded without valid storyline.json (storyline_unreadable)",
        )

    failed_sections = []
    for sid in sections_checked:
        sec_ok, reason, resolved_draft, _marker = _evaluate_prev_blind_review(
            project_root, sid, sections_checked
        )
        if sec_ok:
            continue

        reason_str = str(reason or "gate_missing")
        draft_file = None
        draft_missing = False
        conflict_files = []

        if resolved_draft is not None:
            draft_file = _hint_draft_rel(project_root, sid, resolved_draft, sections_checked)
            draft_missing = False
        else:
            candidates = locate_section_drafts(project_root, sid, sections_checked)
            if len(candidates) == 1:
                draft_file = _hint_draft_rel(project_root, sid, candidates[0], sections_checked)
                draft_missing = False
            elif len(candidates) == 0:
                draft_file = None
                draft_missing = True
            else:
                draft_file = None
                draft_missing = False
                for cand in candidates:
                    try:
                        conflict_files.append(cand.relative_to(project_root).as_posix())
                    except ValueError:
                        conflict_files.append(cand.name)

        next_cmd = _build_section_next_command(
            project_root=project_root,
            section=sid,
            reason=reason_str,
            draft_file=draft_file,
            draft_missing=draft_missing,
            conflict_files=conflict_files,
            all_sections=sections_checked,
        )
        failed_sections.append(
            {
                "section": sid,
                "reason": reason_str,
                "draft_file": draft_file,
                "draft_missing": draft_missing,
                "next_command": next_cmd,
            }
        )

    if failed_sections:
        failed_names = ", ".join(item["section"] for item in failed_sections)
        summary_pairs = ", ".join(
            f"{item['section']}({item['reason']})" for item in failed_sections
        )
        if is_final:
            return (
                {
                    "ok": False,
                    "error": "section_gate_not_passed",
                    "mode": "final",
                    "project_root": str(project_root),
                    "sections_checked": sections_checked,
                    "failed_sections": failed_sections,
                    "message": (
                        f"Final merge blocked: {len(failed_sections)} section(s) "
                        f"failed review_pass gate ({failed_names})."
                    ),
                },
                None,
                None,
            )
        return (
            None,
            {
                "ok": False,
                "mode": "non_final",
                "project_root": str(project_root),
                "sections_checked": sections_checked,
                "unverified_sections": failed_sections,
                "warning_code": "section_gate_not_passed",
                "warning": (
                    f"section_gate_not_passed: {len(failed_sections)} "
                    f"unverified section(s) ({summary_pairs})"
                ),
            },
            (
                f"SECTION_GATE_WARN: non-final merge proceeded with "
                f"{len(failed_sections)} unverified section(s): {summary_pairs}"
            ),
        )

    return (
        None,
        {
            "ok": True,
            "mode": mode,
            "project_root": str(project_root),
            "sections_checked": sections_checked,
            "unverified_sections": [],
            "warning_code": None,
            "warning": None,
        },
        None,
    )


def run_merge(
    manuscript_dir,
    output_md,
    output_docx,
    patterns,
    generate_docx,
    reference_doc=None,
    allow_empty=False,
    skip_precheck=False,
):
    if not os.path.isdir(manuscript_dir):
        return {"ok": False, "error": f"manuscript_dir not found: {manuscript_dir}"}

    blocked_report, section_gate_info, warn_line = check_sections_review_pass(
        manuscript_dir=manuscript_dir,
        output_md=output_md,
        generate_docx=generate_docx,
    )
    if blocked_report is not None:
        return blocked_report

    files = discover_markdown_files(manuscript_dir, patterns)
    if not files and not allow_empty:
        return {
            "ok": False,
            "error": "no manuscript markdown files matched patterns",
            "patterns": patterns,
            "section_gate": section_gate_info,
        }

    index_file = os.path.join(os.path.dirname(output_md) or ".", "literature_index.json")
    if not os.path.exists(index_file):
        index_file = "literature_index.json"

    precheck = validate_merge_precheck(files, index_file=index_file) if not skip_precheck else {
        "ok": True,
        "skipped": True,
        "reason": "skip_precheck",
    }
    if not precheck.get("ok", False):
        return {
            "ok": False,
            "error": "merge_precheck_failed",
            "precheck": precheck,
            "files_merged_count": len(files),
            "files_merged": files,
            "section_gate": section_gate_info,
        }

    merged, local_refs = merge_markdown_files(files, relocate_references=True)
    global_refs = load_references(index_file)
    if not global_refs:
        global_refs = load_references("literature_index.json")

    reference_lines = []
    if global_refs:
        reference_lines = [format_reference_entry(ref, i + 1, style="vancouver") for i, ref in enumerate(global_refs)]
    elif local_refs:
        # fallback: de-duplicate local references while keeping order
        seen = set()
        for r in local_refs:
            key = r.strip().lower()
            if key and key not in seen:
                seen.add(key)
                reference_lines.append(f"{len(reference_lines) + 1}. {r.strip()}")

    if reference_lines:
        merged = merged.rstrip() + "\n\n# References\n\n" + "\n".join(reference_lines) + "\n"
    os.makedirs(os.path.dirname(output_md) or ".", exist_ok=True)
    banner = "<!-- AUTO-GENERATED by merge_manuscript.py — DO NOT EDIT MANUALLY; run /merge to regenerate -->\n\n"
    with open(output_md, "w", encoding="utf-8") as f:
        f.write(banner + merged)

    if warn_line:
        print(warn_line, file=sys.stderr)

    result = {
        "ok": True,
        "manuscript_dir": manuscript_dir,
        "output_md": output_md,
        "files_merged_count": len(files),
        "files_merged": files,
        "precheck": precheck,
        "references_relocated": True,
        "references_count": len(reference_lines),
        "docx": {"attempted": False, "ok": False},
        "section_gate": section_gate_info,
    }

    if generate_docx:
        # 模板是样式资产，缺失=部署不全。硬失败让用户重生成，
        # 不要 silently 产出字体不受控的 docx。仅 docx 步骤失败，md 已落盘不受影响。
        resolved = resolve_reference_doc(reference_doc)
        if resolved is None:
            looked = ([reference_doc] if reference_doc
                      else [str(p) for p in reference_doc_candidates()])
            result["ok"] = False
            result["docx"] = {
                "attempted": False,
                "ok": False,
                "reason": "reference_doc_missing",
                "searched": looked,
                "message": (
                    f"reference.docx 模板在这些位置都找不到: {', '.join(looked)}。"
                    "在项目根跑 `python scripts/make_reference_docx.py` 生成一份"
                    "（缺基准模板时它会用 pandoc 自动产生，不需要你先有这个文件），"
                    "生成的 ./reference.docx 会被本命令自动认出。"
                    "（md 已生成，未产出 docx）"
                ),
            }
            return result
        docx_report = convert_docx(output_md=output_md, output_docx=output_docx, reference_doc=resolved)
        docx_report["reference_doc"] = resolved
        result["docx"] = docx_report
    return result


def parse_args():
    parser = argparse.ArgumentParser(description="Merge manuscript markdown files and optionally generate docx")
    parser.add_argument("--manuscript-dir", default="manuscripts", help="Directory containing section markdown files")
    parser.add_argument("--output-md", default=None, help="Output merged markdown path")
    parser.add_argument("--output-docx", default=None, help="Output docx path")
    parser.add_argument("--patterns", default=",".join(DEFAULT_PATTERNS), help="Comma-separated glob patterns")
    parser.add_argument("--skip-docx", action="store_true", help="Skip docx conversion")
    parser.add_argument("--skip-precheck", action="store_true", help="Skip merge consistency precheck")
    parser.add_argument(
        "--reference-doc",
        default=None,
        help="Pandoc reference docx template (defaults to bundled templates/reference.docx if present)",
    )
    parser.add_argument("--allow-empty", action="store_true", help="Allow producing an empty merged file")
    return parser.parse_args()


def main():
    args = parse_args()
    output_md = args.output_md or os.path.join(args.manuscript_dir, "Full_Manuscript.md")
    output_docx = args.output_docx or os.path.join(args.manuscript_dir, "Full_Manuscript.docx")
    patterns = [p.strip() for p in args.patterns.split(",") if p.strip()]

    # 模板解析放在 run_merge 里统一做（要按候选位置逐个找），这里只把用户显式
    # 指定的透传下去。找不到时 run_merge 硬失败，绝不产字体不受控的 docx。
    reference_doc = args.reference_doc
    report = run_merge(
        manuscript_dir=args.manuscript_dir,
        output_md=output_md,
        output_docx=output_docx,
        patterns=patterns,
        generate_docx=(not args.skip_docx),
        reference_doc=reference_doc,
        allow_empty=args.allow_empty,
        skip_precheck=args.skip_precheck,
    )
    print(json.dumps(report, ensure_ascii=False))
    if not report.get("ok", False):
        sys.exit(2)


if __name__ == "__main__":
    main()
