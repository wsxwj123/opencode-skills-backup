#!/usr/bin/env python3
"""Citation Remapper and Sequence Validator.

Provides sequential remapping of citation IDs in draft documents and/or consolidated
manuscripts according to their order of first appearance [1..M], alongside subset-tolerant
sequence verification.

Key capabilities:
1. Scan markdown documents (or drafts/ directory) for citations [n], [n,m], [n-m].
2. --remap needs --drafts-dir and --index and takes no --file. Index and matrix must sit in the
   data/ directory next to --drafts-dir. Files are processed in numeric file-name order.
3. Each draft is split into body and `References` blocks. A body bracket counts as a citation
   only when every number is registered in the index and, if the draft has a reference block,
   listed in that block. Anything else stops the run: zero writes, exit 2, each place reported
   with file and line.
4. One mapping covers every registered id: cited ids get 1..k by first appearance, the rest
   follow in ascending order. Body, reference blocks, index and matrix use this mapping once each.
5. Writes go through same-directory temp files. All temp files are written first, then the
   targets are replaced one by one. A failure restores the targets already replaced.
6. Verify sequence continuity (--check is strictly read-only; --allow-subset permits gaps).
   With --index, --check also lists the brackets that --remap would refuse.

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


def _remove_quietly(path: Path) -> None:
    try:
        os.unlink(str(path))
    except OSError:
        pass


def _write_temp_sibling(dest: Path, content: str) -> Path:
    """Write UTF-8 content to a new `.<name>.<random>.tmp` file next to dest and flush it to disk.

    Bytes are written as given, so line endings stay untouched on every platform.
    """
    fd, tmp_name = tempfile.mkstemp(dir=str(dest.parent), prefix=f".{dest.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content.encode("utf-8"))
            handle.flush()
            os.fsync(handle.fileno())
    except OSError:
        _remove_quietly(tmp_path)
        raise
    try:
        # mkstemp creates the file with owner-only permissions. Keep the mode of the target.
        os.chmod(str(tmp_path), os.stat(str(dest)).st_mode & 0o7777)
    except OSError:
        pass
    return tmp_path


def _replace_with_text(dest: Path, content: str) -> None:
    """Replace dest with content through a temp file. Leaves no temp file behind on failure."""
    tmp_path = _write_temp_sibling(dest, content)
    try:
        os.replace(str(tmp_path), str(dest))
    except OSError:
        _remove_quietly(tmp_path)
        raise


def _commit_with_rollback(pending: List[Tuple[Path, str, str]]) -> None:
    """Write every (path, new text, original text) item, or leave all targets as they were.

    Stage 1 writes one temp file per target. Any failure removes all temp files and raises
    RemapRefused("not_writable"), so this stage also serves as the writability check.
    Stage 2 replaces the targets in the given order. On a failure the targets already replaced
    are written back from the original text held in memory, the remaining temp files are
    removed, and RemapRefused("write_failed") is raised. No backup file is created.
    """
    staged: List[Tuple[Path, Path, str]] = []
    not_writable: List[str] = []
    for dest, new_text, original in pending:
        try:
            staged.append((dest, _write_temp_sibling(dest, new_text), original))
        except OSError:
            not_writable.append(str(dest))
    if not_writable:
        for _, tmp_path, _ in staged:
            _remove_quietly(tmp_path)
        raise RemapRefused(
            "not_writable",
            f"Cannot create a temporary file next to: {', '.join(not_writable)}. No file was changed.",
            paths=not_writable,
        )

    replaced: List[Tuple[Path, str]] = []
    for position, (dest, tmp_path, original) in enumerate(staged):
        try:
            os.replace(str(tmp_path), str(dest))
        except OSError as exc:
            restore_failed: List[str] = []
            for done_dest, done_original in replaced:
                try:
                    _replace_with_text(done_dest, done_original)
                except OSError:
                    restore_failed.append(str(done_dest))
            for _, leftover_tmp, _ in staged[position:]:
                _remove_quietly(leftover_tmp)
            outcome = (
                "All files were restored."
                if not restore_failed
                else f"Could not restore: {', '.join(restore_failed)}."
            )
            raise RemapRefused(
                "write_failed",
                f"Cannot replace {dest}: {exc}. {outcome}",
                rolled_back=not restore_failed,
                restore_failed=restore_failed,
            ) from exc
        replaced.append((dest, original))


class RemapRefused(Exception):
    """Raised when --remap refuses or fails. error_type and extra fields go to the JSON error object."""

    def __init__(
        self,
        error_type: str,
        message: str,
        detail_lines: Optional[List[str]] = None,
        **extra: Any,
    ) -> None:
        super().__init__(message)
        self.error_type = error_type
        self.detail_lines = detail_lines or []
        self.extra = extra


def _emit_error(
    message: str,
    json_output: bool,
    error_type: str = "invalid_input",
    extra: Optional[Dict[str, Any]] = None,
    detail_lines: Optional[List[str]] = None,
) -> None:
    if json_output:
        payload: Dict[str, Any] = {
            "status": "error",
            "error_type": error_type,
            "message": message,
        }
        payload.update(extra or {})
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    print(f"[ERROR] {message}", file=sys.stderr)
    for line in detail_lines or []:
        print(line, file=sys.stderr)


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


_BRACKET_GROUP_RE = re.compile(
    r"\[((?:\s*\d+(?:\s*[-–]\s*\d+)?\s*)(?:[,;]\s*\d+(?:\s*[-–]\s*\d+)?\s*)*)\]"
)
# Heading and entry patterns follow consolidate_references.py, so both scripts see the same blocks.
_REFERENCES_HEADING_RE = re.compile(r"^#{1,6}\s+references\s*$", re.IGNORECASE)
_HEADING_RE = re.compile(r"^#{1,6}\s+\S")
_REF_ENTRY_RE = re.compile(r"^(\s*(?:[-*]\s*)?)(?:\[(\d+)\]|(\d+)\.)(?=\s)")
_LINE_RE = re.compile(r"[^\n]*\n|[^\n]+")

# (kind, 1-based first line number, text). kind is "body" or "ref".
Segment = Tuple[str, int, str]


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _unique_in_order(numbers: List[int]) -> List[int]:
    return list(dict.fromkeys(numbers))


def _parse_bracket_group(body: str) -> List[Tuple[int, int]]:
    """Return one (start, end) pair per item of a bracket group. A single number gives start == end."""
    pairs: List[Tuple[int, int]] = []
    for token in _split_citation_items(body):
        m = re.fullmatch(r"(\d+)(?:\s*[-–]\s*(\d+))?", token)
        if m is None:
            continue
        start = int(m.group(1))
        pairs.append((start, int(m.group(2)) if m.group(2) is not None else start))
    return pairs


def _split_body_and_refs(text: str) -> Tuple[List[Segment], bool]:
    """Split a draft into body chunks and reference-block lines.

    A block starts after a `References` heading and ends before the next heading. Heading lines
    count as body. Consecutive body lines form one chunk, each block line is its own segment.
    Joining every segment text in order gives back the input. The flag tells whether the draft
    has a reference block.
    """
    segments: List[Segment] = []
    has_block = False
    in_refs = False
    body_start = 0
    body_lines: List[str] = []
    for number, line in enumerate(_LINE_RE.findall(text), start=1):
        bare = line.rstrip("\r\n")
        if _REFERENCES_HEADING_RE.match(bare):
            in_refs = True
            has_block = True
            is_ref_line = False
        elif in_refs and _HEADING_RE.match(bare):
            in_refs = False
            is_ref_line = False
        else:
            is_ref_line = in_refs
        if is_ref_line:
            if body_lines:
                segments.append(("body", body_start, "".join(body_lines)))
                body_lines = []
            segments.append(("ref", number, line))
        else:
            if not body_lines:
                body_start = number
            body_lines.append(line)
    if body_lines:
        segments.append(("body", body_start, "".join(body_lines)))
    return segments, has_block


def _registered_ids(entries: List[Any]) -> Tuple[Set[int], List[int]]:
    """Return the integer global_id set of the index and the ids that appear more than once."""
    counts = Counter(
        entry["global_id"]
        for entry in entries
        if isinstance(entry, dict) and _is_int(entry.get("global_id"))
    )
    return set(counts), sorted(gid for gid, count in counts.items() if count > 1)


def _display_name(path: Path, drafts_dir: Optional[Path]) -> str:
    """Path shown in reports. Files under --drafts-dir are shown relative to the project root."""
    if drafts_dir is not None:
        try:
            return path.resolve().relative_to(drafts_dir.resolve().parent).as_posix()
        except ValueError:
            pass
    return str(path)


def _judge_bracket_group(
    pairs: List[Tuple[int, int]],
    registered: Set[int],
    max_id: int,
    listed: Optional[Set[int]],
) -> Tuple[Optional[str], List[int]]:
    """Return (None, expanded ids) for a valid citation group, else (reason, offending ids).

    `listed` holds the entry numbers of the draft's reference block, or None without a block.
    """
    descending = [n for start, end in pairs if start > end for n in (start, end)]
    if descending:
        return "descending_range", _unique_in_order(descending)
    expanded: List[int] = []
    unregistered: List[int] = []
    for start, end in pairs:
        over_max = [n for n in (start, end) if n > max_id]
        if over_max:
            # Report the endpoint only. A range such as [1-100000] is never expanded.
            unregistered.extend(over_max)
            continue
        for number in range(start, end + 1):
            (expanded if number in registered else unregistered).append(number)
    if unregistered:
        return "unregistered", _unique_in_order(unregistered)
    if listed is not None:
        missing = [n for n in expanded if n not in listed]
        if missing:
            return "not_in_section_references", _unique_in_order(missing)
    return None, expanded


def _validate_brackets(
    parsed: List[Tuple[Path, str, List[Segment], bool]],
    registered: Set[int],
    drafts_dir: Optional[Path],
) -> Tuple[List[Dict[str, Any]], List[int], List[int]]:
    """Check every body bracket and reference-entry number against the registered ids.

    Returns the unresolved places, the cited ids in order of first appearance, and every body
    mention in reading order.
    """
    max_id = max(registered)
    unresolved: List[Dict[str, Any]] = []
    first_appearance: List[int] = []
    seen: Set[int] = set()
    mentions: List[int] = []
    for path, _, segments, has_block in parsed:
        shown = _display_name(path, drafts_dir)
        listed: Optional[Set[int]] = None
        if has_block:
            listed = set()
            for kind, _, chunk in segments:
                entry = _REF_ENTRY_RE.match(chunk.rstrip("\r\n")) if kind == "ref" else None
                if entry is not None:
                    listed.add(int(entry.group(2) or entry.group(3)))
        for kind, start_line, chunk in segments:
            if kind == "ref":
                entry = _REF_ENTRY_RE.match(chunk.rstrip("\r\n"))
                if entry is None:
                    continue
                number = int(entry.group(2) or entry.group(3))
                if number not in registered:
                    unresolved.append(
                        {
                            "file": shown,
                            "line": start_line,
                            "text": entry.group(0)[len(entry.group(1)):],
                            "ids": [number],
                            "reason": "unregistered",
                        }
                    )
                continue
            for match in _BRACKET_GROUP_RE.finditer(chunk):
                reason, ids = _judge_bracket_group(
                    _parse_bracket_group(match.group(1)), registered, max_id, listed
                )
                if reason is not None:
                    unresolved.append(
                        {
                            "file": shown,
                            "line": start_line + chunk.count("\n", 0, match.start()),
                            "text": match.group(0),
                            "ids": ids,
                            "reason": reason,
                        }
                    )
                    continue
                mentions.extend(ids)
                for number in ids:
                    if number not in seen:
                        seen.add(number)
                        first_appearance.append(number)
    return unresolved, first_appearance, mentions


def _format_unresolved(item: Dict[str, Any]) -> str:
    return f"{item['file']}:{item['line']}: {item['text']} ids={item['ids']} reason={item['reason']}"


def _remap_body_chunk(chunk: str, mapping: Dict[int, int]) -> Tuple[str, int]:
    """Renumber every bracket group of a validated body chunk, e.g. [3] or [1,4-5]."""
    changed = 0

    def repl(match: re.Match) -> str:
        nonlocal changed
        numbers = [
            mapping[n]
            for start, end in _parse_bracket_group(match.group(1))
            for n in range(start, end + 1)
        ]
        replacement = f"[{_compress_citation_numbers(numbers)}]"
        if replacement != match.group(0):
            changed += 1
        return replacement

    return _BRACKET_GROUP_RE.sub(repl, chunk), changed


def _remap_reference_line(line: str, mapping: Dict[int, int]) -> Tuple[str, int]:
    """Renumber the leading entry number of one reference-block line. The rest of the line stays."""
    entry = _REF_ENTRY_RE.match(line.rstrip("\r\n"))
    if entry is None:
        return line, 0
    old = int(entry.group(2) or entry.group(3))
    new = mapping[old]
    if new == old:
        return line, 0
    label = f"[{new}]" if entry.group(2) is not None else f"{new}."
    return f"{entry.group(1)}{label}{line[entry.end():]}", 1


def _read_markdown_texts(files: List[Path]) -> List[Tuple[Path, str]]:
    """Preflight-read all markdown files as UTF-8. Raises PreflightInputError on failure."""
    loaded: List[Tuple[Path, str]] = []
    for path in files:
        if not path.exists() or not path.is_file():
            raise PreflightInputError(f"Markdown file not found: {path}")
        try:
            # Decode bytes directly so that line endings survive a rewrite unchanged.
            text = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise PreflightInputError(f"Cannot read markdown file {path}: {exc}") from exc
        loaded.append((path, text))
    return loaded


def _read_json_file(path: Path, label: str) -> Tuple[str, Any]:
    """Preflight-read and parse a JSON file. Raises PreflightInputError on failure."""
    if not path.exists() or not path.is_file():
        raise PreflightInputError(f"{label} file not found: {path}")
    try:
        raw = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise PreflightInputError(f"Cannot read {label} file {path}: {exc}") from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise PreflightInputError(f"Corrupt JSON in {label} file {path}: {exc}") from exc
    return raw, data


def _check_brackets_against_index(
    loaded_md: List[Tuple[Path, str]],
    index_path: Path,
    drafts_dir: Optional[Path],
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Read-only bracket validation for --check.

    Returns the unresolved places. When the index cannot serve as a registry, returns an empty
    list and the reason the validation was skipped.
    """
    try:
        _, idx_data = _read_json_file(index_path, "index")
        _, idx_list = _extract_json_list_container(idx_data, ("papers",), "index", index_path)
    except PreflightInputError as exc:
        return [], str(exc)
    registered, _ = _registered_ids(idx_list)
    if not registered:
        return [], f"Index {index_path} has no entry with an integer global_id."
    parsed = [(path, text, *_split_body_and_refs(text)) for path, text in loaded_md]
    unresolved, _, _ = _validate_brackets(parsed, registered, drafts_dir)
    return unresolved, None


def _remap_hint_command(drafts_dir_arg: Optional[str]) -> str:
    """Build the --remap command shown by --check. --matrix is added when a matrix file holds rows."""
    data_dir = Path(drafts_dir_arg).resolve().parent / "data" if drafts_dir_arg is not None else Path("data")
    command = "python3 scripts/citation_remapper.py --drafts-dir drafts --index data/literature_index.json"
    for name in _CANDIDATE_MATRIX_NAMES:
        if _matrix_nonempty(data_dir / name):
            command += f" --matrix data/{name}"
            break
    return command + " --remap"


def _remap_argument_problem(args: argparse.Namespace) -> Optional[str]:
    """Return why the --remap arguments are refused, or None when they are acceptable."""
    if args.files:
        return "--remap does not accept --file. It rewrites every markdown file under --drafts-dir."
    if args.drafts_dir is None:
        return "--remap requires --drafts-dir."
    if not args.index:
        return "--remap requires --index."
    data_dir = Path(args.drafts_dir).resolve().parent / "data"
    for flag, value in (("--index", args.index), ("--matrix", args.matrix)):
        if value and Path(value).resolve().parent != data_dir:
            return f"{flag} must point to a file inside the data/ directory next to --drafts-dir: {data_dir}"
    return None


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


def _build_full_mapping(first_appearance: List[int], registered: Set[int]) -> Dict[int, int]:
    """Map every registered id. Cited ids get 1..k by first appearance, the rest follow in ascending order."""
    ordered = first_appearance + sorted(registered - set(first_appearance))
    return {old_id: new_id for new_id, old_id in enumerate(ordered, start=1)}


def _transform_index_entries(entries: List[Any], old_to_new: Dict[int, int]) -> List[Any]:
    """Renumber every registered entry and order them by new id.

    Entries without an integer global_id keep their relative order after the numbered ones.
    """
    numbered: List[dict] = []
    unnumbered: List[Any] = []
    for entry in entries:
        if isinstance(entry, dict) and _is_int(entry.get("global_id")):
            renumbered = dict(entry)
            renumbered["global_id"] = old_to_new[entry["global_id"]]
            numbered.append(renumbered)
        else:
            unnumbered.append(entry)
    numbered.sort(key=lambda item: item["global_id"])
    return numbered + unnumbered


_CANDIDATE_MATRIX_NAMES = ("synthesis_matrix.json", "literature_matrix.json")
_MATRIX_LIST_KEYS = ("synthesis_matrix", "literature_matrix", "matrix", "rows")


def _matrix_nonempty(path: Path) -> bool:
    """True when a matrix file holds at least one row. A file that cannot be parsed counts as non-empty."""
    if not path.is_file():
        return False
    try:
        data = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return True
    if isinstance(data, list):
        return len(data) > 0
    if isinstance(data, dict):
        for key in _MATRIX_LIST_KEYS:
            if isinstance(data.get(key), list):
                return len(data[key]) > 0
    return False


def _natural_file_key(path: Path) -> Tuple[int, List[int], str]:
    """Sort key by the integers in the file name, same rule as compile_manuscript.py.

    section_1_2.md sorts before section_1_10.md. Names without digits go last, by name.
    """
    numbers = [int(x) for x in re.findall(r"\d+", path.stem)]
    return (0, numbers, path.name) if numbers else (1, [], path.name)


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
    index_path: Optional[Path],
    matrix_path: Optional[Path] = None,
    drafts_dir: Optional[Path] = None,
) -> Tuple[Dict[str, Any], List[int]]:
    """Remap citations across drafts, index and matrix with one mapping.

    Every input is read and validated in memory first. A missing or corrupt file raises
    PreflightInputError and a rule violation raises RemapRefused, both before any write.
    Each draft is split into body and reference blocks, and each part is mapped once.
    Returns the report and the body citation mentions as they read after the remap.
    """
    if index_path is None:
        raise PreflightInputError("--remap requires --index.")
    loaded_md = _read_markdown_texts(files)
    raw_idx, idx_data = _read_json_file(index_path, "index")
    idx_key, idx_list = _extract_json_list_container(idx_data, ("papers",), "index", index_path)
    matrix_loaded: Optional[Tuple[str, Any, Optional[str], List[Any]]] = None
    if matrix_path is not None:
        raw_mat, mat_data = _read_json_file(matrix_path, "matrix")
        mat_key, mat_list = _extract_json_list_container(
            mat_data, _MATRIX_LIST_KEYS, "matrix", matrix_path
        )
        matrix_loaded = (raw_mat, mat_data, mat_key, mat_list)

    # A matrix that holds rows must be remapped together with the index, and only one may hold rows.
    data_dir = drafts_dir.resolve().parent / "data" if drafts_dir is not None else index_path.resolve().parent
    nonempty_candidates = [
        data_dir / name for name in _CANDIDATE_MATRIX_NAMES if _matrix_nonempty(data_dir / name)
    ]
    if matrix_path is None:
        if nonempty_candidates:
            names = [candidate.name for candidate in nonempty_candidates]
            raise RemapRefused(
                "invalid_input",
                f"--remap needs --matrix because data/ holds a matrix file with rows: {', '.join(names)}. "
                f"Add --matrix data/{names[0]}.",
            )
    else:
        other_candidates = [
            candidate for candidate in nonempty_candidates if candidate.resolve() != matrix_path.resolve()
        ]
        if other_candidates:
            paths = [str(matrix_path)] + [str(candidate) for candidate in other_candidates]
            raise RemapRefused(
                "ambiguous_matrix",
                f"More than one matrix file holds rows: {', '.join(paths)}. Keep the rows in one file only.",
                paths=paths,
            )

    registered, duplicates = _registered_ids(idx_list)
    if not registered:
        raise RemapRefused(
            "empty_index", f"Index {index_path} has no entry with an integer global_id."
        )
    if duplicates:
        raise RemapRefused(
            "duplicate_global_id",
            f"Index {index_path} repeats global_id {duplicates}.",
            duplicates=duplicates,
        )

    parsed = [(path, text, *_split_body_and_refs(text)) for path, text in loaded_md]
    unresolved, first_appearance, mentions = _validate_brackets(parsed, registered, drafts_dir)
    if unresolved:
        raise RemapRefused(
            "unresolved_bracket",
            f"{len(unresolved)} bracket group(s) or reference entry number(s) do not match "
            "registered citations. No file was changed.",
            detail_lines=[_format_unresolved(item) for item in unresolved],
            unresolved=unresolved,
        )

    if matrix_loaded is not None:
        unknown_matrix_ids = sorted(
            {
                row["global_id"]
                for row in matrix_loaded[3]
                if isinstance(row, dict) and _is_int(row.get("global_id"))
            }
            - registered
        )
        if unknown_matrix_ids:
            raise RemapRefused(
                "unregistered_matrix_id",
                f"Matrix {matrix_path} holds global_id values missing from the index: {unknown_matrix_ids}.",
                ids=unknown_matrix_ids,
            )

    # One mapping for body, reference blocks, index and matrix.
    old_to_new = _build_full_mapping(first_appearance, registered)
    cited = set(first_appearance)

    report: Dict[str, Any] = {
        "files_scanned": len(loaded_md),
        "total_mentions": len(mentions),
        "unique_ids_count": len(first_appearance),
        "mapping": {str(old_id): old_to_new[old_id] for old_id in first_appearance},
        "unused_mapping": {
            str(old_id): old_to_new[old_id] for old_id in sorted(registered - cited)
        },
        "files_without_reference_block": [
            _display_name(path, drafts_dir) for path, _, _, has_block in parsed if not has_block
        ],
        "remapped_files": 0,
        "remapped_brackets": 0,
        "remapped_ref_lines": 0,
        "index_updated": False,
        "matrix_updated": False,
    }
    new_mentions = [old_to_new[number] for number in mentions]

    pending_writes: List[Tuple[Path, str]] = []

    # Prepare markdown transformations in memory. Body and reference lines are mapped once each.
    for path, text, segments, _ in parsed:
        pieces: List[str] = []
        bracket_changes = 0
        ref_line_changes = 0
        for kind, _, chunk in segments:
            if kind == "body":
                new_chunk, count = _remap_body_chunk(chunk, old_to_new)
                bracket_changes += count
            else:
                new_chunk, count = _remap_reference_line(chunk, old_to_new)
                ref_line_changes += count
            pieces.append(new_chunk)
        new_text = "".join(pieces)
        if new_text != text:
            pending_writes.append((path, new_text))
            report["remapped_files"] += 1
            report["remapped_brackets"] += bracket_changes
            report["remapped_ref_lines"] += ref_line_changes

    # Prepare literature_index.json transformation in memory
    new_entries = _transform_index_entries(idx_list, old_to_new)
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
                if _is_int(gid):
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

    # Commit drafts first, then index, then matrix. A failure restores every target.
    originals: Dict[Path, str] = {path: text for path, text in loaded_md}
    originals[index_path] = raw_idx
    if matrix_path is not None and matrix_loaded is not None:
        originals[matrix_path] = matrix_loaded[0]
    _commit_with_rollback(
        [(dest_path, new_content, originals[dest_path]) for dest_path, new_content in pending_writes]
    )

    return report, new_mentions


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
        for p in sorted(d.glob("**/*.md"), key=_natural_file_key):
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                target_files.append(p)

    if not args.files and args.drafts_dir is None:
        default_drafts = Path("drafts")
        if default_drafts.is_dir():
            target_files.extend(sorted(default_drafts.glob("**/*.md"), key=_natural_file_key))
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

    if args.remap:
        argument_problem = _remap_argument_problem(args)
        if argument_problem is not None:
            _emit_error(argument_problem, args.json_output)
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
            remap_report, new_mentions = remap_and_sync(
                target_files,
                index_path=index_path,
                matrix_path=matrix_path,
                drafts_dir=Path(args.drafts_dir) if args.drafts_dir is not None else None,
            )
        except PreflightInputError as exc:
            _emit_error(str(exc), args.json_output)
            sys.exit(2)
        except RemapRefused as exc:
            _emit_error(str(exc), args.json_output, exc.error_type, exc.extra, exc.detail_lines)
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
        loaded_md = _read_markdown_texts(target_files)
    except PreflightInputError as exc:
        _emit_error(str(exc), args.json_output)
        sys.exit(2)

    mentions, _ = _collect_citations_from_texts([text for _, text in loaded_md])
    valid, seq_info = check_sequence(mentions, allow_subset=args.allow_subset)

    # With --index, list brackets that --remap would refuse. The exit code stays as it was.
    unresolved: List[Dict[str, Any]] = []
    skipped_reason: Optional[str] = None
    if index_path is not None:
        unresolved, skipped_reason = _check_brackets_against_index(
            loaded_md, index_path, Path(args.drafts_dir) if args.drafts_dir is not None else None
        )
        seq_info["unresolved"] = unresolved
        if skipped_reason is not None:
            seq_info["unresolved_skipped"] = skipped_reason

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
                    f"  Tip: run '{_remap_hint_command(args.drafts_dir)}' "
                    "to automatically renumber [1..M]"
                )
        for item in unresolved:
            print(f"  [WARN] {_format_unresolved(item)}")
        if skipped_reason is not None:
            print(f"  [WARN] bracket validation skipped: {skipped_reason}")
        if seq_info["min_id"] and seq_info["min_id"] != 1 and not args.allow_subset:
            print(f"  [WARNING] Sequence starts at {seq_info['min_id']}, expected 1")
        if seq_info["reused"]:
            print(f"  [INFO] Reused citation IDs: {seq_info['reused']}")
        if valid:
            print("  [OK] Citation sequence validation passed.")

    sys.exit(0 if valid else 2)


if __name__ == "__main__":
    main()
