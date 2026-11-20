#!/usr/bin/env python3
"""Citation Remapper and Sequence Validator.

Provides sequential remapping of citation IDs in draft documents and/or consolidated
manuscripts according to their order of first appearance [1..M], alongside subset-tolerant
sequence verification.

Key capabilities:
1. Scan markdown documents (or drafts/ directory) for citations [n], [n,m], [n-m].
2. Determine global renumbering mapping {old_id: new_id} ordered strictly by first appearance.
3. Remap citation brackets [n] and per-section ## References blocks (or global reference lists).
4. Synchronize literature_index.json and literature_matrix.json when provided.
5. Verify sequence continuity:
   - Default mode: verify continuous [1..M] without gaps.
   - Subset mode (--allow-subset): verify that whatever IDs appear form a valid monotonic
     sequence or subset without blocking when only a section or partial draft is inspected.
   - Dry-run mode (--check): inspect and report without modifying files.

This script does NOT modify or replace frozen scripts (check_global_citation_sequence.py,
consolidate_references.py). It operates alongside them to resolve deadlocks.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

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
    # Matches '1. ...', '1) ...', or '- [1] ...', '[1] ...'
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


def collect_citations_in_order(
    files: List[Path],
) -> Tuple[List[int], List[int]]:
    """Scan files in given order and extract all citation mentions and unique first-appearance order."""
    all_mentions: List[int] = []
    seen: Set[int] = set()
    first_seen_order: List[int] = []

    for path in files:
        if not path.exists() or not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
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
) -> Tuple[bool, Dict[str, any]]:
    """Check continuity of citations."""
    if not mentions:
        return True, {
            "status": "empty",
            "unique_count": 0,
            "total_mentions": 0,
            "min_id": None,
            "max_id": None,
            "missing": [],
            "reused": [],
        }

    uniq = sorted(set(mentions))
    min_id, max_id = uniq[0], uniq[-1]
    expected = set(range(min_id, max_id + 1))
    missing = sorted(expected - set(uniq))
    freq = Counter(mentions)
    reused = sorted([x for x, c in freq.items() if c > 1])

    info = {
        "status": "ok",
        "unique_count": len(uniq),
        "total_mentions": len(mentions),
        "min_id": min_id,
        "max_id": max_id,
        "missing": missing,
        "reused": reused,
    }

    if missing:
        if allow_subset:
            info["status"] = "subset_gaps"
            return True, info
        else:
            info["status"] = "missing_numbers"
            return False, info

    if require_start_at_1 and min_id != 1 and not allow_subset:
        info["status"] = "non_one_start"
        # Warning, typically not fatal unless strictly required
        return True, info

    return True, info


def remap_and_sync(
    files: List[Path],
    index_path: Optional[Path] = None,
    matrix_path: Optional[Path] = None,
    apply_changes: bool = False,
    reorder_index: bool = True,
) -> Dict[str, any]:
    """Calculate first-appearance mapping [1..M] and optionally apply to files and index."""
    all_mentions, first_appearance = collect_citations_in_order(files)
    old_to_new: Dict[int, int] = {
        old_id: new_id for new_id, old_id in enumerate(first_appearance, start=1)
    }

    report = {
        "files_scanned": len(files),
        "total_mentions": len(all_mentions),
        "unique_ids_count": len(first_appearance),
        "mapping": old_to_new,
        "remapped_files": 0,
        "remapped_brackets": 0,
        "remapped_ref_lines": 0,
        "index_updated": False,
        "matrix_updated": False,
    }

    if not apply_changes or not old_to_new:
        return report

    # 1. Update text files
    for path in files:
        if not path.exists() or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except Exception:
            continue

        unresolved: Set[int] = set()
        t1, c1 = remap_citation_brackets(text, old_to_new, strict=False, unresolved=unresolved)
        t2, c2 = remap_reference_section(t1, old_to_new, strict=False, unresolved=unresolved)

        if t2 != text:
            path.write_text(t2, encoding="utf-8")
            report["remapped_files"] += 1
            report["remapped_brackets"] += c1
            report["remapped_ref_lines"] += c2

    # 2. Update literature_index.json if present
    if index_path and index_path.exists():
        try:
            index_data = json.loads(index_path.read_text(encoding="utf-8"))
            if isinstance(index_data, list):
                # Map entries
                id_to_entry: Dict[int, dict] = {}
                leftover: List[dict] = []
                for entry in index_data:
                    gid = entry.get("global_id")
                    if isinstance(gid, int) and gid in old_to_new:
                        id_to_entry[gid] = entry
                    else:
                        leftover.append(entry)

                new_entries: List[dict] = []
                for old_id in first_appearance:
                    if old_id in id_to_entry:
                        entry = dict(id_to_entry[old_id])
                        entry["global_id"] = old_to_new[old_id]
                        new_entries.append(entry)

                if not reorder_index:
                    # Keep original order, just replace global_id
                    new_entries = []
                    for entry in index_data:
                        e = dict(entry)
                        gid = e.get("global_id")
                        if isinstance(gid, int) and gid in old_to_new:
                            e["global_id"] = old_to_new[gid]
                        new_entries.append(e)
                else:
                    # Append leftover items with subsequent numbers or unchanged
                    next_id = len(new_entries) + 1
                    for entry in leftover:
                        e = dict(entry)
                        gid = e.get("global_id")
                        if isinstance(gid, int):
                            e["global_id"] = next_id
                            next_id += 1
                        new_entries.append(e)

                index_path.write_text(
                    json.dumps(new_entries, indent=2, ensure_ascii=False), encoding="utf-8"
                )
                report["index_updated"] = True
        except Exception as e:
            report["index_error"] = str(e)

    # 3. Update matrix if present
    if matrix_path and matrix_path.exists():
        try:
            matrix_data = json.loads(matrix_path.read_text(encoding="utf-8"))
            if isinstance(matrix_data, list):
                matrix_updated = False
                for row in matrix_data:
                    if isinstance(row, dict):
                        gid = row.get("global_id")
                        if isinstance(gid, int) and gid in old_to_new:
                            row["global_id"] = old_to_new[gid]
                            matrix_updated = True
                if matrix_updated:
                    matrix_path.write_text(
                        json.dumps(matrix_data, indent=2, ensure_ascii=False), encoding="utf-8"
                    )
                    report["matrix_updated"] = True
        except Exception as e:
            report["matrix_error"] = str(e)

    return report


def main():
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

    target_files: List[Path] = []
    if args.files:
        for f in args.files:
            p = Path(f)
            if p.is_file():
                target_files.append(p)
    elif args.drafts_dir:
        d = Path(args.drafts_dir)
        if d.is_dir():
            target_files.extend(sorted(d.glob("**/*.md")))
    else:
        # Default to drafts/ if it exists, otherwise Final_Review.md if exists
        default_drafts = Path("drafts")
        if default_drafts.is_dir():
            target_files.extend(sorted(default_drafts.glob("**/*.md")))
        final_md = Path("exports/Final_Review.md")
        if not target_files and final_md.is_file():
            target_files.append(final_md)

    if not target_files:
        if args.json_output:
            print(json.dumps({"status": "no_files_found", "files": []}))
        else:
            print("No markdown files found to inspect.")
        return

    index_path = Path(args.index) if args.index else None
    matrix_path = Path(args.matrix) if args.matrix else None

    # Step 1: Check existing sequence
    mentions, first_seen = collect_citations_in_order(target_files)
    valid, seq_info = check_sequence(mentions, allow_subset=args.allow_subset)

    if args.remap:
        remap_report = remap_and_sync(
            target_files,
            index_path=index_path,
            matrix_path=matrix_path,
            apply_changes=True,
        )
        # Re-check after remapping
        new_mentions, new_first_seen = collect_citations_in_order(target_files)
        valid, seq_info = check_sequence(new_mentions, allow_subset=args.allow_subset)
        result = {
            "action": "remap",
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
            print(f"  Range after remap: [{seq_info['min_id']}..{seq_info['max_id']}] (total {seq_info['unique_count']})")
            if seq_info["missing"]:
                print(f"  [CRITICAL] Remaining missing: {seq_info['missing']}")
                sys.exit(2)
            else:
                print("  [OK] Citation sequence is now continuous [1..M].")
        sys.exit(0)

    # If --check or default mode
    if args.json_output:
        print(json.dumps(seq_info, indent=2, ensure_ascii=False))
    else:
        print("Citation Sequence Report:")
        print(f"  Range: [{seq_info['min_id']}..{seq_info['max_id']}] Unique: {seq_info['unique_count']} Total mentions: {seq_info['total_mentions']}")
        if seq_info["missing"]:
            if args.allow_subset:
                print(f"  [INFO] Sequence has gaps (allowed by --allow-subset): {seq_info['missing']}")
            else:
                print(f"  [CRITICAL] Missing sequence numbers: {seq_info['missing']}")
                print("  Tip: run 'python3 scripts/citation_remapper.py --remap' to automatically renumber [1..M]")
                sys.exit(2)
        if seq_info["min_id"] and seq_info["min_id"] != 1 and not args.allow_subset:
            print(f"  [WARNING] Sequence starts at {seq_info['min_id']}, expected 1")
        if seq_info["reused"]:
            print(f"  [INFO] Reused citation IDs: {seq_info['reused']}")
        print("  [OK] Citation sequence validation passed.")

    sys.exit(0)


if __name__ == "__main__":
    main()
