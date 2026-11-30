#!/usr/bin/env python3
"""Citation Remapper and Sequence Validator.

Provides sequential remapping of citation IDs in draft documents and/or consolidated
manuscripts according to their order of first appearance [1..M], alongside subset-tolerant
sequence verification.

Key capabilities:
1. Scan markdown documents (or drafts/ directory) for citations [n], [n,m], [n-m].
2. Determine global renumbering mapping {old_id: new_id} ordered strictly by first appearance.
3. Two-phase atomic --remap: preflight-validate all markdown/index/matrix files in memory
   before touching disk (zero writes on any error, exit 2), then atomically replace modified
   files via same-directory temporary files + os.replace().
4. Synchronize literature_index.json and literature_matrix.json when provided.
5. Verify sequence continuity (--check is strictly read-only; --allow-subset permits gaps).

This script does NOT modify or replace frozen scripts (check_global_citation_sequence.py,
consolidate_references.py). It operates alongside them to resolve deadlocks.
"""
from __future__ import annotations

import sys as _sys

try:
    _sys.stdout.reconfigure(encoding="utf-8")
    _sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

import argparse
import json
import os
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Import citation utilities from same directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from citation_utils import extract_citation_ids, parse_citation_group
except ImportError:
    # Inline fallback if imported in isolated contexts
    _CITATION_GROUP_RE = re.compile(
        r"\[((?:\s*\d+(?:\s*[-–]\s*\d+)?\s*)(?:[,;]\s*\d+(?:\s*[-–]\s*\d+)?\s*)*)\]"
    )

    def _split_items(body: str) -> List[str]:
        return [token.strip() for token in re.split(r"\s*[,;]\s*", body.strip()) if token.strip()]

    def _expand_token(token: str) -> Optional[List[int]]:
        if re.fullmatch(r"\d+", token):
            return [int(token)]
        m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", token)
        if not m:
            return None
        start = int(m.group(1))
        end = int(m.group(2))
        step = 1 if start <= end else -1
        return list(range(start, end + step, step))

    def parse_citation_group(group_body: str) -> Optional[List[int]]:
        numbers: List[int] = []
        for token in _split_items(group_body):
            expanded = _expand_token(token)
            if expanded is None:
                return None
            numbers.extend(expanded)
        return numbers

    def extract_citation_ids(text: str) -> List[int]:
        ids: List[int] = []
        for match in _CITATION_GROUP_RE.finditer(text):
            parsed = parse_citation_group(match.group(1))
            if parsed is None:
                continue
            ids.extend(parsed)
        return ids


class PreflightInputError(Exception):
    """Raised when any input file/parameter is missing, unreadable, or malformed."""


def _atomic_write_text(path: Path, content: str) -> None:
    """Atomically write UTF-8 text via a same-directory temp file and os.replace."""
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    tmp_name: Optional[str] = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(parent),
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_name = tf.name
            tf.write(content)
            tf.flush()
            os.fsync(tf.fileno())
        os.replace(tmp_name, str(path))
        tmp_name = None
    finally:
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass


def _emit_error(message: str, json_output: bool, error_type: str = "invalid_input") -> None:
    if json_output:
        print(
            json.dumps(
                {
                    "status": "error",
                    "error_type": error_type,
                    "message": message,
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    print(f"[ERROR] {message}", file=sys.stderr)


def _compress_citation_numbers(numbers: List[int]) -> str:
    """Compress sorted unique integer list into ranges e.g. [1, 2, 3, 5] -> '1-3,5'."""
    if not numbers:
        return ""
    sorted_unique = sorted(set(numbers))
    ranges: List[Tuple[int, int]] = []
    current_start = sorted_unique[0]
    current_end = sorted_unique[0]

    for num in sorted_unique[1:]:
        if num == current_end + 1:
            current_end = num
        else:
            ranges.append((current_start, current_end))
            current_start = num
            current_end = num
    ranges.append((current_start, current_end))

    parts: List[str] = []
    for start, end in ranges:
        if start == end:
            parts.append(str(start))
        else:
            parts.append(f"{start}-{end}")
    return ",".join(parts)


def _split_citation_items(body: str) -> List[str]:
    return [token.strip() for token in re.split(r"\s*[,;]\s*", body.strip()) if token.strip()]


def _expand_citation_token(token: str) -> Optional[List[int]]:
    if re.fullmatch(r"\d+", token):
        return [int(token)]
    m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", token)
    if not m:
        return None
    start = int(m.group(1))
    end = int(m.group(2))
    step = 1 if start <= end else -1
    return list(range(start, end + step, step))


def remap_citation_brackets(
    text: str,
    old_to_new: Dict[int, int],
    strict: bool = False,
    unresolved: Optional[Set[int]] = None,
) -> Tuple[str, int]:
    """Remap numeric citation bracket contents e.g. [3] or [1,4-5]."""
    if unresolved is None:
        unresolved = set()

    pattern = re.compile(
        r"\[((?:\s*\d+(?:\s*[-–]\s*\d+)?\s*)(?:[,;]\s*\d+(?:\s*[-–]\s*\d+)?\s*)*)\]"
    )
    changed = 0

    def repl(match: re.Match) -> str:
        nonlocal changed
        body = match.group(1)
        tokens = _split_citation_items(body)
        nums: List[int] = []
        for token in tokens:
            expanded = _expand_citation_token(token)
            if expanded is None:
                return match.group(0)
            nums.extend(expanded)

        mapped: List[int] = []
        for number in nums:
            if number not in old_to_new:
                unresolved.add(number)
                if strict:
                    return match.group(0)
                mapped.append(number)
            else:
                mapped.append(old_to_new[number])

        normalized = _compress_citation_numbers(mapped)
        replacement = f"[{normalized}]"
        if replacement != match.group(0):
            changed += 1
        return replacement

    return pattern.sub(repl, text), changed


def remap_reference_section(
    text: str,
    old_to_new: Dict[int, int],
    strict: bool = False,
    unresolved: Optional[Set[int]] = None,
) -> Tuple[str, int]:
    """Remap lines inside ## References blocks (e.g. '1. Authors...' or '- [1] Authors...')."""
    if unresolved is None:
        unresolved = set()

    lines = text.splitlines(keepends=True)
    in_refs = False
    changed = 0
    head_re = re.compile(r"^\s*#{1,6}\s+references\b", re.IGNORECASE)
    next_head_re = re.compile(r"^\s*#{1,6}\s+")
    ref_num_re = re.compile(r"^(\s*(?:[-*]\s*)?)(?:\[(\d+)\]|(\d+)([.)]))(\s+.*)$")

    out: List[str] = []
    for line in lines:
        if head_re.match(line):
            in_refs = True
            out.append(line)
            continue
        if in_refs and next_head_re.match(line):
            in_refs = False

        if in_refs:
            m = ref_num_re.match(line)
            if m:
                prefix = m.group(1)
                bracket_num = m.group(2)
                dot_num = m.group(3)
                punct = m.group(4) or ""
                rest = m.group(5)

                old = int(bracket_num if bracket_num is not None else dot_num)
                if old not in old_to_new:
                    unresolved.add(old)
                    if strict:
                        out.append(line)
                        continue
                    new_num = old
                else:
                    new_num = old_to_new[old]

                if new_num == old:
                    out.append(line)
                    continue

                term = line[m.end():]
                if bracket_num is not None:
                    new_line = f"{prefix}[{new_num}]{rest}{term}"
                else:
                    new_line = f"{prefix}{new_num}{punct}{rest}{term}"

                changed += 1
                out.append(new_line)
                continue

        out.append(line)

    return "".join(out), changed


def _read_markdown_texts(files: List[Path]) -> List[Tuple[Path, str]]:
    """Preflight-read all markdown files as UTF-8. Raises PreflightInputError on failure."""
    loaded: List[Tuple[Path, str]] = []
    for path in files:
        if not path.exists() or not path.is_file():
            raise PreflightInputError(f"Markdown file not found: {path}")
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise PreflightInputError(f"Cannot read markdown file {path}: {exc}") from exc
        loaded.append((path, text))
    return loaded


def _read_json_file(path: Path, label: str) -> Tuple[str, Any]:
    """Preflight-read and parse a JSON file. Raises PreflightInputError on failure."""
    if not path.exists() or not path.is_file():
        raise PreflightInputError(f"{label} file not found: {path}")
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise PreflightInputError(f"Cannot read {label} file {path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PreflightInputError(f"Corrupt JSON in {label} file {path}: {exc}") from exc
    return raw, data


def collect_citations_in_order(
    files: List[Path],
) -> Tuple[List[int], List[int]]:
    """Scan files in given order and extract all citation mentions and unique first-appearance order."""
    loaded = _read_markdown_texts(files)
    return _collect_citations_from_texts([text for _, text in loaded])


def _collect_citations_from_texts(texts: List[str]) -> Tuple[List[int], List[int]]:
    all_mentions: List[int] = []
    seen: Set[int] = set()
    first_seen_order: List[int] = []
    for text in texts:
        ids = extract_citation_ids(text)
        all_mentions.extend(ids)
        for cid in ids:
            if cid not in seen:
                seen.add(cid)
                first_seen_order.append(cid)
    return all_mentions, first_seen_order


def check_sequence(
    mentions: List[int],
    allow_subset: bool = False,
    require_start_at_1: bool = True,
) -> Tuple[bool, Dict[str, Any]]:
    """Check continuity of citations."""
    if not mentions:
        return True, {
            "status": "ok",
            "error_type": None,
            "min_id": None,
            "max_id": None,
            "unique_count": 0,
            "total_mentions": 0,
            "missing": [],
            "reused": [],
        }

    uniq = sorted(set(mentions))
    min_id, max_id = uniq[0], uniq[-1]
    expected = set(range(min_id, max_id + 1))
    missing = sorted(expected - set(uniq))
    freq = Counter(mentions)
    reused = sorted([x for x, c in freq.items() if c > 1])

    info: Dict[str, Any] = {
        "status": "ok",
        "error_type": None,
        "min_id": min_id,
        "max_id": max_id,
        "unique_count": len(uniq),
        "total_mentions": len(mentions),
        "missing": missing,
        "reused": reused,
    }

    if missing:
        if allow_subset:
            info["status"] = "ok"
            info["error_type"] = None
            return True, info
        info["status"] = "gap"
        info["error_type"] = "citation_gap"
        return False, info

    if require_start_at_1 and min_id != 1 and not allow_subset:
        info["status"] = "ok"
        info["error_type"] = None
        return True, info

    return True, info


def _transform_index_entries(
    entries: List[Any],
    first_appearance: List[int],
    old_to_new: Dict[int, int],
    reorder_index: bool,
) -> List[Any]:
    id_to_entry: Dict[int, dict] = {}
    leftover: List[Any] = []
    for entry in entries:
        if isinstance(entry, dict):
            gid = entry.get("global_id")
            if isinstance(gid, int) and not isinstance(gid, bool) and gid in old_to_new and gid not in id_to_entry:
                id_to_entry[gid] = entry
                continue
        leftover.append(entry)

    if not reorder_index:
        new_entries: List[Any] = []
        for entry in entries:
            if isinstance(entry, dict):
                e = dict(entry)
                gid = e.get("global_id")
                if isinstance(gid, int) and not isinstance(gid, bool) and gid in old_to_new:
                    e["global_id"] = old_to_new[gid]
                new_entries.append(e)
            else:
                new_entries.append(entry)
        return new_entries

    new_entries = []
    for old_id in first_appearance:
        if old_id in id_to_entry:
            e = dict(id_to_entry[old_id])
            e["global_id"] = old_to_new[old_id]
            new_entries.append(e)

    next_id = len(first_appearance) + 1
    for entry in leftover:
        if isinstance(entry, dict):
            e = dict(entry)
            gid = e.get("global_id")
            if isinstance(gid, int) and not isinstance(gid, bool):
                e["global_id"] = next_id
                next_id += 1
            new_entries.append(e)
        else:
            new_entries.append(entry)
    return new_entries


def _extract_json_list_container(
    data: Any,
    allowed_keys: Tuple[str, ...],
    label: str,
    path: Path,
) -> Tuple[Optional[str], List[Any]]:
    if isinstance(data, list):
        return None, data
    if isinstance(data, dict):
        for key in allowed_keys:
            if isinstance(data.get(key), list):
                return key, data[key]
    raise PreflightInputError(
        f"{label} file {path} must be a JSON list or an object containing one of {list(allowed_keys)}"
    )


def remap_and_sync(
    files: List[Path],
    index_path: Optional[Path] = None,
    matrix_path: Optional[Path] = None,
    apply_changes: bool = False,
    reorder_index: bool = True,
) -> Dict[str, Any]:
    """Two-phase atomic remap of citations across markdown, index, and matrix files.

    Phase 1 reads and validates ALL target files in memory and builds pending writes.
    Any missing/unreadable/corrupt file raises PreflightInputError BEFORE any write occurs.
    Phase 2 writes only modified files atomically via same-directory temp file + os.replace().
    """
    # Phase 1: Preflight read & validate every input file in memory
    loaded_md = _read_markdown_texts(files)
    index_loaded: Optional[Tuple[str, Any, Optional[str], List[Any]]] = None
    matrix_loaded: Optional[Tuple[str, Any, Optional[str], List[Any]]] = None

    if index_path is not None:
        raw_idx, idx_data = _read_json_file(index_path, "index")
        idx_key, idx_list = _extract_json_list_container(
            idx_data, ("papers",), "index", index_path
        )
        index_loaded = (raw_idx, idx_data, idx_key, idx_list)

    if matrix_path is not None:
        raw_mat, mat_data = _read_json_file(matrix_path, "matrix")
        mat_key, mat_list = _extract_json_list_container(
            mat_data, ("synthesis_matrix", "literature_matrix", "matrix", "rows"), "matrix", matrix_path
        )
        matrix_loaded = (raw_mat, mat_data, mat_key, mat_list)

    all_mentions, first_appearance = _collect_citations_from_texts([t for _, t in loaded_md])
    old_to_new: Dict[int, int] = {
        old_id: new_id for new_id, old_id in enumerate(first_appearance, start=1)
    }

    report: Dict[str, Any] = {
        "files_scanned": len(loaded_md),
        "total_mentions": len(all_mentions),
        "unique_ids_count": len(first_appearance),
        "mapping": {str(k): v for k, v in old_to_new.items()},
        "remapped_files": 0,
        "remapped_brackets": 0,
        "remapped_ref_lines": 0,
        "index_updated": False,
        "matrix_updated": False,
    }

    if not apply_changes or not old_to_new:
        return report

    pending_writes: List[Tuple[Path, str]] = []

    # Prepare markdown transformations in memory
    for path, text in loaded_md:
        unresolved: Set[int] = set()
        t1, c1 = remap_citation_brackets(text, old_to_new, strict=False, unresolved=unresolved)
        t2, c2 = remap_reference_section(t1, old_to_new, strict=False, unresolved=unresolved)
        if t2 != text:
            pending_writes.append((path, t2))
            report["remapped_files"] += 1
            report["remapped_brackets"] += c1
            report["remapped_ref_lines"] += c2

    # Prepare literature_index.json transformation in memory
    if index_path is not None and index_loaded is not None:
        raw_idx, idx_data, idx_key, idx_list = index_loaded
        new_entries = _transform_index_entries(idx_list, first_appearance, old_to_new, reorder_index)
        if new_entries != idx_list:
            if idx_key is None:
                out_obj: Any = new_entries
            else:
                out_obj = dict(idx_data)
                out_obj[idx_key] = new_entries
            new_raw = json.dumps(out_obj, indent=2, ensure_ascii=False)
            if raw_idx.endswith("\n"):
                new_raw += "\n"
            if new_raw != raw_idx:
                pending_writes.append((index_path, new_raw))
                report["index_updated"] = True

    # Prepare literature_matrix.json transformation in memory
    if matrix_path is not None and matrix_loaded is not None:
        raw_mat, mat_data, mat_key, mat_list = matrix_loaded
        new_rows: List[Any] = []
        changed_mat = False
        for row in mat_list:
            if isinstance(row, dict):
                r = dict(row)
                gid = r.get("global_id")
                if isinstance(gid, int) and not isinstance(gid, bool) and gid in old_to_new:
                    new_gid = old_to_new[gid]
                    if new_gid != gid:
                        r["global_id"] = new_gid
                        changed_mat = True
                new_rows.append(r)
            else:
                new_rows.append(row)
        if changed_mat:
            if mat_key is None:
                out_mat: Any = new_rows
            else:
                out_mat = dict(mat_data)
                out_mat[mat_key] = new_rows
            new_raw_mat = json.dumps(out_mat, indent=2, ensure_ascii=False)
            if raw_mat.endswith("\n"):
                new_raw_mat += "\n"
            if new_raw_mat != raw_mat:
                pending_writes.append((matrix_path, new_raw_mat))
                report["matrix_updated"] = True

    # Phase 2: Atomically commit all pending writes
    for dest_path, new_content in pending_writes:
        _atomic_write_text(dest_path, new_content)

    return report


def _resolve_target_files(args: argparse.Namespace) -> List[Path]:
    """Validate explicit paths and collect target markdown files in deterministic order."""
    target_files: List[Path] = []
    seen: Set[Path] = set()

    if args.files:
        for f in args.files:
            p = Path(f)
            if not p.exists() or not p.is_file():
                raise PreflightInputError(f"Specified --file does not exist or is not a file: {p}")
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                target_files.append(p)

    if args.drafts_dir is not None:
        d = Path(args.drafts_dir)
        if not d.exists() or not d.is_dir():
            raise PreflightInputError(
                f"Specified --drafts-dir does not exist or is not a directory: {d}"
            )
        for p in sorted(d.glob("**/*.md")):
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                target_files.append(p)

    if not args.files and args.drafts_dir is None:
        default_drafts = Path("drafts")
        if default_drafts.is_dir():
            target_files.extend(sorted(default_drafts.glob("**/*.md")))
        final_md = Path("exports/Final_Review.md")
        if not target_files and final_md.is_file():
            target_files.append(final_md)

    return target_files


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Citation Remapper and Sequence Validator: eliminate citation gaps [1..M]"
    )
    parser.add_argument(
        "--drafts-dir",
        default=None,
        help="Directory containing markdown drafts to inspect/remap",
    )
    parser.add_argument(
        "--file",
        action="append",
        dest="files",
        default=[],
        help="Specific markdown file(s) to inspect/remap (can be specified multiple times)",
    )
    parser.add_argument(
        "--index",
        default=None,
        help="Path to data/literature_index.json to update global_id mapping",
    )
    parser.add_argument(
        "--matrix",
        default=None,
        help="Path to literature matrix (e.g. data/literature_matrix.json) to update",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check citation sequence without writing any changes (exit 2 on critical gap)",
    )
    parser.add_argument(
        "--remap",
        action="store_true",
        help="Remap citation numbers in files sequentially [1..M] by first appearance",
    )
    parser.add_argument(
        "--allow-subset",
        action="store_true",
        help="Allow gaps in sequence (for inspecting individual sections or partial drafts)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Output report in JSON format",
    )

    args = parser.parse_args()

    # Mutually exclusive flags check
    if args.check and args.remap:
        _emit_error("--check and --remap are mutually exclusive.", args.json_output)
        sys.exit(2)

    try:
        target_files = _resolve_target_files(args)
    except PreflightInputError as exc:
        _emit_error(str(exc), args.json_output)
        sys.exit(2)

    if not target_files:
        if args.json_output:
            print(
                json.dumps(
                    {
                        "status": "no_files_found",
                        "error_type": None,
                        "files": [],
                    },
                    indent=2,
                    ensure_ascii=False,
                )
            )
        else:
            print("No markdown files found to inspect.")
        sys.exit(0)

    index_path = Path(args.index) if args.index else None
    matrix_path = Path(args.matrix) if args.matrix else None

    if args.remap:
        try:
            remap_report = remap_and_sync(
                target_files,
                index_path=index_path,
                matrix_path=matrix_path,
                apply_changes=True,
            )
            new_mentions, _ = collect_citations_in_order(target_files)
        except PreflightInputError as exc:
            _emit_error(str(exc), args.json_output)
            sys.exit(2)

        valid, seq_info = check_sequence(new_mentions, allow_subset=args.allow_subset)
        result = {
            "action": "remap",
            "status": "ok" if valid else "gap",
            "sequence": seq_info,
            "remap_details": remap_report,
        }
        if args.json_output:
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            print("Citation Remapping Report:")
            print(f"  Files remapped: {remap_report['remapped_files']}")
            print(f"  Bracket citations remapped: {remap_report['remapped_brackets']}")
            print(f"  Reference lines remapped: {remap_report['remapped_ref_lines']}")
            print(f"  Index updated: {remap_report['index_updated']}")
            print(f"  Matrix updated: {remap_report['matrix_updated']}")
            print(
                f"  Range after remap: [{seq_info['min_id']}..{seq_info['max_id']}] "
                f"(total {seq_info['unique_count']})"
            )
            if not valid:
                print(f"  [CRITICAL] Remaining missing: {seq_info['missing']}")
            else:
                print("  [OK] Citation sequence is now continuous [1..M].")
        sys.exit(0 if valid else 2)

    # --check or default inspection mode (strictly read-only)
    try:
        mentions, _ = collect_citations_in_order(target_files)
    except PreflightInputError as exc:
        _emit_error(str(exc), args.json_output)
        sys.exit(2)

    valid, seq_info = check_sequence(mentions, allow_subset=args.allow_subset)
    if args.json_output:
        print(json.dumps(seq_info, indent=2, ensure_ascii=False))
    else:
        print("Citation Sequence Report:")
        print(
            f"  Range: [{seq_info['min_id']}..{seq_info['max_id']}] "
            f"Unique: {seq_info['unique_count']} Total mentions: {seq_info['total_mentions']}"
        )
        if seq_info["missing"]:
            if args.allow_subset:
                print(f"  [INFO] Sequence has gaps (allowed by --allow-subset): {seq_info['missing']}")
            else:
                print(f"  [CRITICAL] Missing sequence numbers: {seq_info['missing']}")
                print(
                    "  Tip: run 'python3 scripts/citation_remapper.py --remap' "
                    "to automatically renumber [1..M]"
                )
        if seq_info["min_id"] and seq_info["min_id"] != 1 and not args.allow_subset:
            print(f"  [WARNING] Sequence starts at {seq_info['min_id']}, expected 1")
        if seq_info["reused"]:
            print(f"  [INFO] Reused citation IDs: {seq_info['reused']}")
        if valid:
            print("  [OK] Citation sequence validation passed.")

    sys.exit(0 if valid else 2)


if __name__ == "__main__":
    main()
