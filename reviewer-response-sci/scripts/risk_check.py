#!/usr/bin/env python3
"""Scan for high-risk phrases suggesting fabricated claims or overpromises."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from rebuttal_rules import (  # noqa: E402
    configure_utf8_stdio,
    get_valid_user_confirmed_stats,
    load_user_confirmations,
)
from unit_glob import iter_units  # noqa: E402

# ---------------------------------------------------------------------------
# Sentence-length and -ing clause helpers
# ---------------------------------------------------------------------------
EN_SENTENCE_WORD_LIMIT = 30
ZH_SENTENCE_CHAR_LIMIT = 50


def _split_en_sentences(text: str) -> list[str]:
    """Very conservative English sentence splitter (period/!/?).
    Avoids splitting "Fig. 3A", "vs.", "et al.", "e.g.", "i.e." etc.
    """
    # Protect common abbreviations
    text = re.sub(r'\b(Fig|fig|No|no|vs|Vol|vol|et al|e\.g|i\.e|Dr|Prof|Mr|Mrs|Ms|Jr|Sr|etc)\.',
                  r'\1<DOT>', text)
    parts = re.split(r'(?<=[.!?])\s+(?=[A-Z])', text)
    return [p.replace('<DOT>', '.').strip() for p in parts if p.strip()]


def _count_words(sentence: str) -> int:
    return len(sentence.split())


def _split_zh_sentences(text: str) -> list[str]:
    """Split Chinese text on sentence-ending punctuation."""
    parts = re.split(r'(?<=[。！？；])', text)
    return [p.strip() for p in parts if p.strip()]


def _count_zh_chars(sentence: str) -> int:
    """Count only CJK + ASCII non-space chars (excludes punctuation-only spans)."""
    return len(re.sub(r'\s', '', sentence))

# Categories prefixed with "ai_" are only applied to comment units, not email units.
RISK_PATTERNS = {
    "fabricated_experiment": [
        r"we (have )?conducted additional experiments",
        r"new experiments? (were|was) performed",
    ],
    "fabricated_statistics": [
        r"p\s*[<=>]\s*0\.0[0-9]",
        r"significant at p\s*[<=>]",
        r"we now report .* confidence interval",
    ],
    "overpromise": [
        r"we will definitely",
        r"this proves that",
        r"without any doubt",
    ],
    "ai_hedging": [
        r"it is important to note that",
        r"it should be noted that",
        r"it is worth (noting|mentioning) that",
        r"importantly,",
        r"notably,",
        r"it is crucial to",
        r"needless to say",
    ],
    "ai_appreciation": [
        r"we (greatly|sincerely|deeply) (appreciate|thank)",
        r"we are (deeply |truly )?(grateful|thankful) for",
        r"thank you for (your )?(insightful|valuable|constructive|thoughtful) (comments?|suggestions?|feedback)",
    ],
    "ai_filler": [
        r"in order to\b",
        r"as a matter of fact",
        r"it is worth noting that",
        r"we would like to (point out|emphasize|highlight|note) that",
        r"as (the reviewer )?(rightly|correctly) (pointed out|noted|observed|suggested)",
        r"we completely agree with the reviewer",
        r"this is (indeed )?an excellent (point|suggestion|observation)",
    ],
    # Comma + -ing participial dangling clause (AI signature pattern).
    # Match ", <word(s)> <verb>ing" where the -ing verb is at the clause start.
    # Excludes legitimate list items and figure labels by requiring lowercase after comma.
    "ai_ing_clause": [
        r",\s+(?:thus|thereby|hence|therefore\s+)?(?:\w+\s+){0,3}\b\w+ing\b(?:\s+(?:that|the|our|its|this|a|an)\b)",
        r",\s+(?:reflecting|ensuring|highlighting|demonstrating|confirming|indicating|suggesting|showing|providing|allowing|enabling|supporting|strengthening|underscoring|emphasizing)\b",
    ],
    # Decorative em-dash ban: U+2014/U+2015 used as pause/parenthetical/emphasis.
    # Excludes hyphens (-) and en-dash numeric ranges (e.g. 1-10, 1–10).
    "ai_em_dash": [
        r"(?<=[a-zA-Z\u4e00-\u9fff,;，；）)])\s*[\u2014\u2015]{1,2}\s*(?=[a-zA-Z\u4e00-\u9fff（(])",
    ],
    # Scare-quote ban: ordinary phrases wrapped in quotation marks to imply novelty/irony.
    # Excludes first-use term definitions with adjacent prefix and verified reviewer verbatim quotes.
    "ai_scare_quote": [
        r'(?<!termed\s)(?<!called\s)(?<!so-called\s)(?<!defined as\s)(?<!称为)(?<!所谓)(?<!定义为)"(?![\d])[A-Za-z\u4e00-\u9fff][^"]{1,30}"(?!\s+(?:et al\.|(?-i:[A-Z])))',
        r'(?<!termed\s)(?<!called\s)(?<!so-called\s)(?<!defined as\s)(?<!称为)(?<!所谓)(?<!定义为)\u201c(?![\d])[A-Za-z\u4e00-\u9fff][^\u201c\u201d]{0,30}\u201d',
    ],
    # Explanatory-colon ban: decorative inline explanation colon (EN ASCII ':' and ZH fullwidth '：').
    # Legitimate ratios, times, URLs, figure/table labels, and list lead-ins are exempted via _is_exempt_colon.
    "ai_explanatory_colon": [
        r'(?<!\d)(?::\s+(?=[a-z\u4e00-\u9fff])|：\s*(?=[^\s\r\n]))(?!(?:\d|\w+://|//))(?!(?:e\.g\.|i\.e\.|etc\.|vs\.))',
    ],
    # AI cliché phrase blacklist (EN + ZH). Aligned with general-sci-writing
    # style_checker.py FORBIDDEN_EXACT. Only phrases NOT already covered by
    # ai_hedging / ai_filler above are listed here, to avoid double-flagging
    # one sentence under two categories.
    "forbidden_ai_phrase": [
        # ── English (gsw FORBIDDEN_EXACT, minus hedging/filler overlaps) ──
        r"\bmoreover\b",
        r"\bfurthermore\b",
        r"\bdelve into\b",
        r"\bcomprehensive landscape\b",
        r"\bpivotal role\b",
        r"\brealm\b",
        r"\btapestry\b",
        r"\bunderscore[sd]?\b",
        r"\ba testament to\b",
        r"\btestament\b",
        r"\binterestingly\b",
        r"\bremarkably\b",
        r"\bin recent years\b",
        r"\ba growing body of evidence\b",
        r"\bhas garnered significant attention\b",
        r"\bplays? a crucial role\b",
        r"\ba plethora of\b",
        r"\bmyriad of\b",
        r"\bin the context of\b",
        r"\bshed[s]? light on\b",
        r"\bpave[sd]? the way\b",
        r"\bof paramount importance\b",
        r"\ba key player\b",
        # ── Chinese AI cliché ──
        r"值得注意的是",
        r"综上所述",
        r"众所周知",
        r"不言而喻",
        r"显而易见",
        r"毋庸置疑",
        r"总而言之",
        r"总的来说",
        r"在.{0,8}的背景下",
        r"发挥着?(?:至关重要|关键|重要|举足轻重)的作用",
        r"扮演着?(?:重要|关键)的角色",
        r"日益(?:增长|凸显|受到)",
        r"近年来",
    ],
}

AI_STYLE_CATEGORIES = {"ai_hedging", "ai_appreciation", "ai_filler", "ai_ing_clause",
                       "ai_em_dash", "ai_scare_quote", "ai_explanatory_colon",
                       "forbidden_ai_phrase"}
FABRICATION_CATEGORIES = {"fabricated_experiment", "fabricated_statistics"}
# 去AI必禁三项(破折号/scare quotes/解释性冒号)硬门禁、禁止使用：命中即 pipeline-blocking(return 1)。
# 其余 AI 风格项(hedging/appreciation/filler/-ing 从句/句长等)仍为软提示(WARN-only)。
HARD_STYLE_CATEGORIES = {"ai_em_dash", "ai_scare_quote", "ai_explanatory_colon"}


def _check_en_sentence_length(units: list[dict]) -> list[tuple[str, str, str]]:
    """Flag English sentences exceeding EN_SENTENCE_WORD_LIMIT words (WARN)."""
    hits: list[tuple[str, str, str]] = []
    for unit in units:
        uid = unit.get("unit_id", "?")
        content = unit.get("content", {})
        for field in ("response_en", "revised_excerpt_en"):
            text = str(content.get(field, ""))
            if not text or text in ("无", "N/A", ""):
                continue
            for sent in _split_en_sentences(text):
                wc = _count_words(sent)
                if wc > EN_SENTENCE_WORD_LIMIT:
                    preview = sent[:80] + ("…" if len(sent) > 80 else "")
                    hits.append((uid, "en_sentence_too_long",
                                 f"{field}: {wc} words: \"{preview}\""))
    return hits


def _check_zh_sentence_length(units: list[dict]) -> list[tuple[str, str, str]]:
    """Flag Chinese sentences exceeding ZH_SENTENCE_CHAR_LIMIT chars (WARN)."""
    hits: list[tuple[str, str, str]] = []
    for unit in units:
        uid = unit.get("unit_id", "?")
        content = unit.get("content", {})
        for field in ("response_zh", "revised_excerpt_zh"):
            text = str(content.get(field, ""))
            if not text or text in ("无", "N/A", ""):
                continue
            for sent in _split_zh_sentences(text):
                cc = _count_zh_chars(sent)
                if cc > ZH_SENTENCE_CHAR_LIMIT:
                    preview = sent[:60] + ("…" if len(sent) > 60 else "")
                    hits.append((uid, "zh_sentence_too_long",
                                 f"{field}: {cc} chars: \"{preview}\""))
    return hits


def _check_structural_repetition(units: list[dict]) -> list[tuple[str, str]]:
    """Detect cross-unit response opening repetition (>=3 same pattern)."""
    openings: dict[str, list[str]] = {}
    for unit in units:
        uid = unit.get("unit_id", "")
        response = str(unit.get("content", {}).get("response_en", "")).strip()
        if not response:
            continue
        # Extract first sentence, normalize to pattern
        first = response.split(".")[0].strip().lower() if "." in response else response[:80].strip().lower()
        # Remove specific nouns/numbers to get structural template
        pattern = re.sub(r"\b(figure|table|section|page|line|paragraph)\s*\d+\w*", "REF", first)
        pattern = re.sub(r"\b(reviewer|comment)\s*#?\d+", "REVIEWER", pattern)
        pattern = re.sub(r"\d+", "N", pattern)
        openings.setdefault(pattern, []).append(uid)

    hits: list[tuple[str, str]] = []
    for pattern, uids in openings.items():
        if len(uids) >= 3:
            hits.append(("structural_repetition", f"{len(uids)} units share opening pattern: {uids[:5]}"))
    return hits


def _normalize_stat_expr(expr: str) -> str:
    """Normalize a statistical expression for spacing-insensitive equality checks."""
    s = " ".join(expr.strip().lower().split())
    s = re.sub(r"\s*([<=>])\s*", r"\1", s)
    return s


def _extract_stat_expressions(text: str) -> set[str]:
    """Pre-extract normalized statistical expressions from a trusted text block."""
    if not text:
        return set()
    out: set[str] = set()
    for pat in RISK_PATTERNS["fabricated_statistics"]:
        for m in re.finditer(pat, text, flags=re.IGNORECASE):
            end = m.end()
            while end < len(text) and text[end].isdigit():
                end += 1
            val = text[m.start() : end]
            norm = _normalize_stat_expr(val)
            if norm:
                out.add(norm)
    return out


def _stat_grounded_in_text(
    text: str,
    match: re.Match[str],
    cross_check_text: str = "",
    trusted_stats: set[str] | frozenset[str] | None = None,
) -> bool:
    """Return True iff the matched statistical expression is backed by trusted sources."""
    end = match.end()
    while end < len(text) and text[end].isdigit():
        end += 1
    full_val = text[match.start() : end]
    norm_val = _normalize_stat_expr(full_val)

    if trusted_stats and norm_val in trusted_stats:
        return True

    if not cross_check_text:
        return False

    trailing_guard = r"(?!\d)" if full_val and full_val[-1].isdigit() else ""
    if re.search(re.escape(full_val) + trailing_guard, cross_check_text, flags=re.IGNORECASE):
        return True
    tokens = re.findall(r"[<=>]|[^\s<=>]+", full_val)
    if not tokens:
        return False
    parts: list[str] = []
    for idx, tok in enumerate(tokens):
        if idx > 0:
            prev = tokens[idx - 1]
            parts.append(r"\s*" if (tok in "<=>" or prev in "<=>") else r"\s+")
        parts.append(re.escape(tok))
    flex_pat = "".join(parts) + trailing_guard
    return bool(re.search(flex_pat, cross_check_text, flags=re.IGNORECASE))


_EN_REVIEWER_SUBJECT_RE = re.compile(
    r"\b(?:reviewers?(?:'s)?|referees?(?:'s)?|editors?(?:'s)?)\b",
    re.IGNORECASE,
)
_ZH_REVIEWER_SUBJECT_RE = re.compile(r"(?:审稿人|评审人|评审专家|编辑)")
_EN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9'-]*")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_ABBREV_DOT_RE = re.compile(
    r"\b(Fig|fig|No|no|vs|Vol|vol|et al|e\.g|i\.e|cf|Dr|Prof|Mr|Mrs|Ms|Jr|Sr|etc)\."
)

_FIG_TABLE_PREFIX_RE = re.compile(
    r"(?:(?:supplementary\s+)?(?:fig\.?|figure|table|panel|appendix|scheme|box)\s*s?\d+[a-z]?"
    r"|(?:附?[图表]|图版|表附)\s*[sS]?\d+[A-Za-z]?)\s*$",
    re.IGNORECASE,
)
_URL_PREFIX_RE = re.compile(r"\b(?:https?|ftp|mailto|doi)$", re.IGNORECASE)
_LIST_INTRO_PREFIX_RE = re.compile(
    r"(?:如下|以下[^\n。！？；:：]{0,12}|包括以下[^\n。！？；:：]{0,12}|as\s+follows|the\s+following)\s*$",
    re.IGNORECASE,
)
_LIST_ITEM_FOLLOW_RE = re.compile(r"^\s*(?:\r?\n|\s*(?:\(?\d+[.)]|[-*•]))")


def _is_exempt_colon(text: str, match: re.Match[str]) -> bool:
    """Exempt legitimate colons: ratios, times, URLs, figure/table labels, and list lead-ins."""
    pos = match.start()
    before = text[max(0, pos - 40) : pos]
    after = text[pos + 1 : min(len(text), pos + 40)]

    # 1. Ratio or time (digits on both sides, allowing optional whitespace).
    if re.search(r"\d\s*$", before) and re.match(r"^\s*\d", after):
        return True
    # 2. URL scheme or protocol.
    if after.startswith("//") or _URL_PREFIX_RE.search(before):
        return True
    # 3. Figure or table label (EN/ZH).
    if _FIG_TABLE_PREFIX_RE.search(before):
        return True
    # 4. List lead-in: colon at line/text end, followed by newline, or explicit list intro.
    if not after.strip() or after.startswith(("\n", "\r")):
        return True
    if _LIST_INTRO_PREFIX_RE.search(before) and _LIST_ITEM_FOLLOW_RE.match(after):
        return True
    return False


def _phrase_in_reviewer_comment(inner: str, reviewer_comment_text: str, *, is_zh: bool) -> bool:
    if not reviewer_comment_text or not inner:
        return False
    cleaned = inner.strip(" \t\r\n.,;!?()[]{}")
    if not cleaned:
        return False
    if is_zh:
        zh_chars = _CJK_RE.findall(cleaned)
        en_words = _EN_WORD_RE.findall(cleaned)
        if len(zh_chars) < 2 and len(en_words) < 2:
            return False
        norm_phrase = re.sub(r"\s+", "", cleaned)
        norm_src = re.sub(r"\s+", "", reviewer_comment_text)
        return bool(norm_phrase) and norm_phrase.lower() in norm_src.lower()
    words = _EN_WORD_RE.findall(cleaned)
    if not (2 <= len(words) <= 8):
        return False
    pat = r"\b" + r"\s+".join(re.escape(w) for w in words) + r"\b"
    return bool(re.search(pat, reviewer_comment_text, flags=re.IGNORECASE))


def _is_reviewer_quote_context(
    text: str,
    match: re.Match[str],
    *,
    reviewer_comment_text: str = "",
    allow_reviewer_quote_exempt: bool = False,
) -> bool:
    """Return True iff match is a verbatim quote verified in reviewer_comment_text
    with explicit reviewer/referee/editor attribution in the same sentence.
    """
    if not allow_reviewer_quote_exempt or not reviewer_comment_text:
        return False
    inner = match.group(0).strip('"\u201c\u201d').strip()
    if not inner:
        return False

    is_zh = bool(_CJK_RE.search(inner))
    if not is_zh:
        words = _EN_WORD_RE.findall(inner)
        if not (2 <= len(words) <= 8):
            return False

    prefix_raw = text[max(0, match.start() - 180) : match.start()]
    prefix_safe = _ABBREV_DOT_RE.sub(r"\1<DOT>", prefix_raw)
    sent_parts = re.split(r"(?<=[.!?])\s+|(?<=[。！？；])\s*|\n", prefix_safe)
    same_sent_prefix = (sent_parts[-1] if sent_parts else prefix_safe).replace("<DOT>", ".")

    suffix_raw = text[match.end() : min(len(text), match.end() + 120)]
    suffix_safe = _ABBREV_DOT_RE.sub(r"\1<DOT>", suffix_raw)
    same_sent_suffix = re.split(
        r"(?<=[.!?])\s+|(?<=[。！？；])\s*|\n", suffix_safe, maxsplit=1
    )[0].replace("<DOT>", ".")

    same_sent = same_sent_prefix + " " + same_sent_suffix
    has_attribution = (
        bool(_EN_REVIEWER_SUBJECT_RE.search(same_sent))
        or bool(_ZH_REVIEWER_SUBJECT_RE.search(same_sent))
    )
    if not has_attribution:
        return False

    return _phrase_in_reviewer_comment(inner, reviewer_comment_text, is_zh=is_zh)


def _load_source_stat_cache(
    source_dir: Path,
    label: str,
    fatal_errors: list[str],
    *,
    optional: bool = False,
) -> dict[str, set[str]]:
    """Pre-extract normalized statistics per unit_id from manuscript_units or si_units."""
    cache: dict[str, set[str]] = {}
    if not source_dir.exists():
        if not optional:
            return cache
        return cache
    if not source_dir.is_dir():
        fatal_errors.append(f"{label} path is not a directory: {source_dir}")
        return cache
    try:
        files = sorted(source_dir.glob("*.json"))
    except OSError as exc:
        fatal_errors.append(f"failed to list {label} directory ({source_dir}): {exc}")
        return cache

    for fp in files:
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            fatal_errors.append(f"invalid JSON in {label} ({fp.name}): {exc}")
            continue
        if not isinstance(data, dict):
            fatal_errors.append(f"invalid JSON in {label} ({fp.name}): top-level must be object")
            continue
        uid = str(data.get("unit_id") or fp.stem).strip()
        if not uid:
            continue
        parts: list[str] = []
        txt = data.get("text")
        if isinstance(txt, str) and txt.strip():
            parts.append(txt)
        caps = data.get("figure_captions")
        if isinstance(caps, list):
            parts.extend(str(c) for c in caps if isinstance(c, str) and c.strip())
        cache[uid] = _extract_stat_expressions("\n".join(parts))
    return cache


def scan_text(
    text: str,
    *,
    skip_ai_style: bool = False,
    cross_check_text: str = "",
    trusted_stats: set[str] | frozenset[str] | None = None,
    reviewer_comment_text: str = "",
    allow_reviewer_quote_exempt: bool = False,
) -> list[tuple[str, str]]:
    """Scan text for risk patterns with strict attribution and trusted statistics grounding."""
    hits: list[tuple[str, str]] = []
    for category, patterns in RISK_PATTERNS.items():
        if skip_ai_style and category in AI_STYLE_CATEGORIES:
            continue
        for pattern in patterns:
            if category == "fabricated_statistics":
                matches = list(re.finditer(pattern, text, flags=re.IGNORECASE))
                if not matches:
                    continue
                if (cross_check_text or trusted_stats) and all(
                    _stat_grounded_in_text(text, m, cross_check_text, trusted_stats)
                    for m in matches
                ):
                    continue
                hits.append((category, pattern))
            elif category == "ai_scare_quote":
                matches = list(re.finditer(pattern, text, flags=re.IGNORECASE))
                if not matches:
                    continue
                if all(
                    _is_reviewer_quote_context(
                        text,
                        m,
                        reviewer_comment_text=reviewer_comment_text,
                        allow_reviewer_quote_exempt=allow_reviewer_quote_exempt,
                    )
                    for m in matches
                ):
                    continue
                hits.append((category, pattern))
            elif category == "ai_explanatory_colon":
                matches = list(re.finditer(pattern, text, flags=re.IGNORECASE))
                if not matches:
                    continue
                if all(_is_exempt_colon(text, m) for m in matches):
                    continue
                hits.append((category, pattern))
            else:
                if re.search(pattern, text, flags=re.IGNORECASE):
                    hits.append((category, pattern))
    return hits


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Risk phrase checker")
    parser.add_argument("file", nargs="?", help="Path to a single text/HTML file (legacy mode)")
    parser.add_argument("--project-root", default="", help="Scan all units/*.json in a project")
    args = parser.parse_args()

    _HARD = FABRICATION_CATEGORIES | {"overpromise"} | HARD_STYLE_CATEGORIES
    all_hits: list[tuple[str, str, str]] = []  # (source, category, pattern)
    fatal_errors: list[str] = []

    if args.project_root:
        root = Path(args.project_root)
        ledger, ledger_err = load_user_confirmations(root)
        if ledger_err is not None:
            fatal_errors.append(ledger_err)

        ms_stat_cache = _load_source_stat_cache(root / "manuscript_units", "manuscript_units", fatal_errors, optional=True)
        si_stat_cache = _load_source_stat_cache(root / "si_units", "si_units", fatal_errors, optional=True)

        if fatal_errors:
            print("RISK_CHECK: FAIL (hard risk detected)")
            for err in fatal_errors:
                print(f"- [project] ledger_or_source_error: {err}")
            return 1

        units_dir = root / "units"
        if not units_dir.exists():
            print(f"RISK_CHECK: SKIP (no units dir: {units_dir})")
            return 0
        loaded_units = []
        comment_units = []
        for p, unit in iter_units(units_dir):
            loaded_units.append(unit)
            is_email = unit.get("section") == "email" or "email" in str(unit.get("unit_id", "")).lower()
            if not is_email:
                comment_units.append(unit)
            uid = unit.get("unit_id", p.name)
            content = unit.get("content") if isinstance(unit.get("content"), dict) else {}
            links = unit.get("links") if isinstance(unit.get("links"), dict) else {}

            response_en = str(content.get("response_en", "") or "")
            revised_en = str(content.get("revised_excerpt_en", "") or "")
            original_en = str(content.get("original_excerpt_en", "") or "")
            reviewer_comment_en = str(content.get("reviewer_comment_en", "") or "")
            reviewer_comment_zh = str(content.get("reviewer_comment_zh", "") or "")
            response_zh = str(content.get("response_zh", "") or "")
            revised_zh = str(content.get("revised_excerpt_zh", "") or "")

            # Trusted statistics pool: current unit original_excerpt_en + reviewer_comment_en +
            # linked manuscript_units + linked si_units + fingerprint-verified user_stat ledger entries.
            trusted_stats: set[str] = set()
            trusted_stats.update(_extract_stat_expressions(original_en))
            trusted_stats.update(_extract_stat_expressions(reviewer_comment_en))
            m_links = links.get("manuscript_unit_ids")
            if isinstance(m_links, list):
                for mid in m_links:
                    if isinstance(mid, str) and mid in ms_stat_cache:
                        trusted_stats.update(ms_stat_cache[mid])
            s_links = links.get("si_unit_ids")
            if isinstance(s_links, list):
                for sid in s_links:
                    if isinstance(sid, str) and sid in si_stat_cache:
                        trusted_stats.update(si_stat_cache[sid])
            for u_stat in get_valid_user_confirmed_stats(unit, ledger=ledger):
                norm_st = _normalize_stat_expr(u_stat)
                if norm_st:
                    trusted_stats.add(norm_st)
                trusted_stats.update(_extract_stat_expressions(u_stat))

            cross_check_en = "\n".join(x for x in (original_en, reviewer_comment_en) if x)

            # response_en: full scan including fabrication + hard style; verbatim reviewer quote allowed.
            for cat, pat in scan_text(
                response_en,
                skip_ai_style=is_email,
                cross_check_text=cross_check_en,
                trusted_stats=trusted_stats,
                reviewer_comment_text=reviewer_comment_en,
                allow_reviewer_quote_exempt=not is_email,
            ):
                all_hits.append((uid, cat, pat))

            # revised_excerpt_en: AI style + overpromise + hard style; no reviewer quote exemption.
            for cat, pat in scan_text(
                revised_en,
                skip_ai_style=is_email,
                allow_reviewer_quote_exempt=False,
            ):
                if cat not in FABRICATION_CATEGORIES:
                    all_hits.append((uid, cat, pat))

            # Chinese response and revised excerpt skip pure system skeleton placeholders.
            zh_comment_pool = "\n".join(x for x in (reviewer_comment_zh, reviewer_comment_en) if x)
            for zh_text, allow_quote in ((response_zh, not is_email), (revised_zh, False)):
                zh_stripped = zh_text.strip()
                if (
                    not zh_stripped
                    or zh_stripped in {"无", "N/A", "None", "无修改", "无需修改"}
                    or re.fullmatch(r"【待AI[^】\r\n]*】", zh_stripped)
                ):
                    continue
                for cat, pat in scan_text(
                    zh_text,
                    skip_ai_style=is_email,
                    reviewer_comment_text=zh_comment_pool if allow_quote else "",
                    allow_reviewer_quote_exempt=allow_quote,
                ):
                    if cat not in FABRICATION_CATEGORIES:
                        all_hits.append((uid, cat, pat))

        # Structural repetition check across comment units only
        for cat, msg in _check_structural_repetition(comment_units):
            all_hits.append(("cross-unit", cat, msg))
        # Sentence-length checks (WARN-level, both EN and ZH)
        for uid, cat, msg in _check_en_sentence_length(comment_units):
            all_hits.append((uid, cat, msg))
        for uid, cat, msg in _check_zh_sentence_length(comment_units):
            all_hits.append((uid, cat, msg))
    elif args.file:
        target_file = Path(args.file)
        if not target_file.exists() or not target_file.is_file():
            sys.stderr.write(f"ERROR: input file not found or not a regular file: {target_file}\n")
            return 2
        try:
            text = target_file.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            sys.stderr.write(f"ERROR: failed to read input file ({target_file}): {exc}\n")
            return 2
        for cat, pat in scan_text(text, allow_reviewer_quote_exempt=False):
            all_hits.append((args.file, cat, pat))
    else:
        text = sys.stdin.read()
        for cat, pat in scan_text(text, allow_reviewer_quote_exempt=False):
            all_hits.append(("stdin", cat, pat))

    # Separate hard risks (pipeline-blocking) from soft risks (warn-only)
    hard_hits = [(s, c, p) for s, c, p in all_hits if c in _HARD]
    soft_hits = [(s, c, p) for s, c, p in all_hits if c not in _HARD]

    if hard_hits:
        print("RISK_CHECK: FAIL (hard risk detected)")
        for source, category, pattern in hard_hits:
            print(f"- [{source}] {category}: matched /{pattern}/")
        if soft_hits:
            print("Additional warnings:")
            for source, category, pattern in soft_hits:
                print(f"- [{source}] {category}: matched /{pattern}/")
        return 1

    if soft_hits:
        print("RISK_CHECK: WARN (non-blocking)")
        for source, category, pattern in soft_hits:
            print(f"- [{source}] {category}: matched /{pattern}/")
        return 0

    print("RISK_CHECK: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
