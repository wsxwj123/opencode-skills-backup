#!/usr/bin/env python3
"""Citation reference number tracker for reviewer-response-sci.

Scans all non-email unit JSONs for:
- Bracketed numeric citations: [1], [1,2], [1-5], [1, 3-5, 7]
- Explicit registry refs: Ref #N / citation_registry Ref #N (case-insensitive)
- DOIs: DOI:10.xxxx/... (case-insensitive, trailing punctuation trimmed)

Cross-checks against citation_registry.json and original_ref_count.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from rebuttal_rules import configure_utf8_stdio  # noqa: E402

# Regex: matches [1], [1,2], [1-5], [1, 3-5, 7]
_CITATION_GROUP_RE = re.compile(
    r"\[((?:\s*\d+(?:\s*[-–]\s*\d+)?\s*)(?:[,;]\s*\d+(?:\s*[-–]\s*\d+)?\s*)*)\]"
)

# Regex: matches "Ref #43", "citation_registry Ref #43", "ref#0"
_REF_HASH_RE = re.compile(r"(?:citation_registry\s+)?Ref\s*#\s*(\d+)", re.IGNORECASE)

# Regex: matches "DOI: 10.1038/s41586-023-00001-x"
_DOI_RE = re.compile(r"DOI\s*:\s*(10\.\d{4,9}/[^\s,;\]\)]+)", re.IGNORECASE)


def _normalize_doi(raw: str) -> str:
    s = raw.strip()
    s = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^doi\s*:\s*", "", s, flags=re.IGNORECASE)
    return s.rstrip(".,;)]").lower()


def _expand_token(token: str) -> list[int] | None:
    token = token.strip()
    if re.fullmatch(r"\d+", token):
        return [int(token)]
    m = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)", token)
    if not m:
        return None
    start, end = int(m.group(1)), int(m.group(2))
    step = 1 if start <= end else -1
    return list(range(start, end + step, step))


def extract_citation_ids(text: str) -> list[int]:
    """Extract all [N] and Ref #N citation numbers from text, expanding ranges."""
    ids: list[int] = []
    for match in _CITATION_GROUP_RE.finditer(text):
        body = match.group(1)
        for token in re.split(r"\s*[,;]\s*", body.strip()):
            if not token.strip():
                continue
            expanded = _expand_token(token)
            if expanded:
                ids.extend(expanded)
    for match in _REF_HASH_RE.finditer(text):
        ids.append(int(match.group(1)))
    return ids


def extract_dois(text: str) -> list[str]:
    """Extract normalized lowercase DOI strings from DOI:... mentions in text."""
    out: list[str] = []
    for match in _DOI_RE.finditer(text):
        cleaned = _normalize_doi(match.group(1))
        if cleaned:
            out.append(cleaned)
    return out


def _fail_corrupt(msg: str) -> int:
    line = f"CITATION_REF_TRACKER: FAIL ({msg})"
    print(line)
    print(line, file=sys.stderr)
    return 1


def _write_report(root: Path, report: dict) -> Path:
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    report_path = root / "logs" / "citation_ref_report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(payload, encoding="utf-8")
    (root / "citation_ref_report.json").write_text(payload, encoding="utf-8")
    return report_path


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Citation reference number tracker")
    parser.add_argument("--project-root", required=True, help="Project root directory")
    parser.add_argument("--fail-on-undefined", action="store_true", help="Exit non-zero if undefined refs/DOIs found")
    parser.add_argument("--fail-on-gap", action="store_true", help="Exit non-zero if numbering gaps found (A2 hard gate)")
    args = parser.parse_args()

    root = Path(args.project_root)
    units_dir = root / "units"

    if not units_dir.exists() or not units_dir.is_dir():
        print("CITATION_REF_TRACKER: SKIP (no units dir)")
        return 0

    # Load citation registry (fail-closed exit 1 on corrupt JSON)
    registry_path = root / "citation_registry.json"
    registry_refs: set[int] = set()
    doi_to_ref: dict[str, int] = {}
    original_ref_count = 0
    has_registry = False
    if registry_path.exists():
        has_registry = True
        try:
            registry = json.loads(registry_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return _fail_corrupt(f"invalid JSON in {registry_path}: {exc}")
        if isinstance(registry, list):
            entries = registry
        elif isinstance(registry, dict):
            try:
                original_ref_count = int(registry.get("original_ref_count", 0))
            except (TypeError, ValueError) as exc:
                return _fail_corrupt(f"invalid original_ref_count in {registry_path}: {exc}")
            if "entries" in registry:
                entries = registry.get("entries")
            elif "references" in registry:
                entries = registry.get("references")
            elif "citations" in registry:
                entries = registry.get("citations")
            else:
                entries = []
        else:
            return _fail_corrupt(f"invalid JSON in {registry_path}: top-level must be object or list")
        if not isinstance(entries, list):
            return _fail_corrupt(f"invalid entries in {registry_path}: must be list")
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            rn = entry.get("ref_number")
            if isinstance(rn, int) and not isinstance(rn, bool) and rn >= 1:
                registry_refs.add(rn)
                raw_doi = entry.get("doi")
                if isinstance(raw_doi, str) and raw_doi.strip():
                    norm_doi = _normalize_doi(raw_doi)
                    if norm_doi:
                        doi_to_ref[norm_doi] = rn

    # Load all unit JSONs strictly (fail-closed exit 1 on corrupt JSON)
    loaded_units: list[tuple[Path, dict]] = []
    for p in sorted(units_dir.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return _fail_corrupt(f"invalid JSON in {p}: {exc}")
        if not isinstance(data, dict):
            return _fail_corrupt(f"invalid JSON in {p}: top-level must be object")
        if "unit_id" not in data:
            sys.stderr.write(
                f"[citation_ref_tracker] skip non-unit json {p.name} "
                f"(no 'unit_id'; not a reviewer-response unit)\n"
            )
            continue
        loaded_units.append((p, data))

    # Scan all non-email units for [N], Ref #N, and DOI:...
    unit_citations: dict[str, set[int]] = {}
    unit_undefined_dois: dict[str, set[str]] = {}
    all_cited: set[int] = set()
    all_mentioned_dois: set[str] = set()
    undefined_dois: set[str] = set()

    for p, unit in loaded_units:
        if unit.get("section") == "email":
            continue
        uid = str(unit.get("unit_id", p.stem))
        content = unit.get("content", {})
        if not isinstance(content, dict):
            continue
        combined = " ".join(
            str(content.get(k, "") or "")
            for k in ("response_en", "revised_excerpt_en", "revised_excerpt_zh")
        )
        refs = set(extract_citation_ids(combined))
        dois = extract_dois(combined)
        undef_dois_here: set[str] = set()
        for d in dois:
            all_mentioned_dois.add(d)
            if has_registry:
                mapped_rn = doi_to_ref.get(d)
                if mapped_rn is not None:
                    refs.add(mapped_rn)
                else:
                    undef_dois_here.add(d)
                    undefined_dois.add(d)
        if refs:
            unit_citations[uid] = refs
            all_cited.update(refs)
        if undef_dois_here:
            unit_undefined_dois[uid] = undef_dois_here

    if not all_cited and not all_mentioned_dois:
        report = {
            "status": "pass",
            "total_citations_found": 0,
            "original_ref_count": original_ref_count,
            "new_citations_count": 0,
            "registry_entries": len(registry_refs),
            "cited_numbers": [],
            "undefined_refs": [],
            "undefined_dois": [],
            "orphaned_registry_entries": sorted(registry_refs),
            "numbering_gaps": [],
            "max_cited_number": 0,
            "units_with_issues": [],
        }
        _write_report(root, report)
        print("CITATION_REF_TRACKER: PASS (no citations found in units)")
        return 0

    # If citations found but no registry exists, warn and skip validation
    if not has_registry:
        total_found = len(all_cited) + len(all_mentioned_dois)
        print(
            f"CITATION_REF_TRACKER: WARN (found {total_found} citation(s) "
            f"but no citation_registry.json to validate against)"
        )
        report = {
            "status": "warn",
            "total_citations_found": total_found,
            "original_ref_count": 0,
            "note": "no citation_registry.json found; cannot validate references",
            "cited_numbers": sorted(all_cited),
            "undefined_refs": [],
            "undefined_dois": sorted(all_mentioned_dois),
            "orphaned_registry_entries": [],
            "numbering_gaps": [],
            "units_with_issues": [],
        }
        _write_report(root, report)
        return 0

    # Determine known references: original [1..N] + registry entries
    known_refs = set(range(1, original_ref_count + 1)) | registry_refs

    undefined = all_cited - known_refs
    orphaned = registry_refs - all_cited
    max_cited = max(all_cited) if all_cited else 0

    # Check for numbering gaps in new citations (above original_ref_count)
    new_citations = {n for n in all_cited if n > original_ref_count}
    new_registry = {n for n in registry_refs if n > original_ref_count}
    gaps: list[int] = []
    if new_registry:
        expected_range = set(range(original_ref_count + 1, max(new_registry) + 1))
        gaps = sorted(expected_range - new_registry)

    # Build per-unit report
    issues: list[dict] = []
    issue_uids = sorted(set(unit_citations.keys()) | set(unit_undefined_dois.keys()))
    for uid in issue_uids:
        undef_in_unit = unit_citations.get(uid, set()) - known_refs
        undef_dois_in_unit = unit_undefined_dois.get(uid, set())
        if undef_in_unit or undef_dois_in_unit:
            item: dict = {"unit_id": uid}
            if undef_in_unit:
                item["undefined_refs"] = sorted(undef_in_unit)
            if undef_dois_in_unit:
                item["undefined_dois"] = sorted(undef_dois_in_unit)
            issues.append(item)

    report = {
        "status": "pass" if not undefined and not undefined_dois and not gaps else "warn",
        "total_citations_found": len(all_cited),
        "original_ref_count": original_ref_count,
        "new_citations_count": len(new_citations),
        "registry_entries": len(registry_refs),
        "cited_numbers": sorted(all_cited),
        "undefined_refs": sorted(undefined),
        "undefined_dois": sorted(undefined_dois),
        "orphaned_registry_entries": sorted(orphaned),
        "numbering_gaps": gaps,
        "max_cited_number": max_cited,
        "units_with_issues": issues,
    }

    _write_report(root, report)

    # Print summary
    if undefined or undefined_dois:
        print("CITATION_REF_TRACKER: WARN")
        if undefined:
            print(f"  Undefined references: {sorted(undefined)}")
        if undefined_dois:
            print(f"  Undefined DOIs: {sorted(undefined_dois)}")
        for item in issues:
            parts = []
            if "undefined_refs" in item:
                parts.append(f"undefined {item['undefined_refs']}")
            if "undefined_dois" in item:
                parts.append(f"undefined DOIs {item['undefined_dois']}")
            print(f"  - [{item['unit_id']}]: {'; '.join(parts)}")
    elif gaps:
        print(f"CITATION_REF_TRACKER: WARN (numbering gaps: {gaps})")
    elif orphaned:
        print(f"CITATION_REF_TRACKER: PASS (note: {len(orphaned)} orphaned registry entries)")
    else:
        print(f"CITATION_REF_TRACKER: PASS ({len(all_cited)} refs, all defined)")

    if args.fail_on_undefined and (undefined or undefined_dois):
        return 1
    if args.fail_on_gap and gaps:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
