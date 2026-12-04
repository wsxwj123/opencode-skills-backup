#!/usr/bin/env python3
"""Scan for high-risk phrases suggesting fabricated claims or overpromises."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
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


_TABLE_P_HEADER_STRIP_RE = re.compile(r"[\s*:：.,;†‡§¶]+$")
_TABLE_P_HEADER_RE = re.compile(r"^p(?:\s+value|\s*[-\u2011\u2013]\s*value)?$", re.IGNORECASE)
_TABLE_BARE_P_STRIP_RE = re.compile(r"[\s*†‡§¶]+$")
_TABLE_BARE_P_RE = re.compile(r"^(?P<op><=|>=|≤|≥|<|>|=)?\s*(?P<num>0\.\d+)\s*$")
_TABLE_OP_MAP = {
    None: "=",
    "": "=",
    "=": "=",
    "<": "<",
    ">": ">",
    "<=": "<=",
    "≤": "<=",
    ">=": ">=",
    "≥": ">=",
}


def _extract_table_stat_expressions(tables: list[list[list[dict[str, Any]]]]) -> set[str]:
    """Extract trusted statistics from parsed DOCX tables via full-text and P-column tracks."""
    out: set[str] = set()
    for table in tables:
        if not isinstance(table, list):
            continue
        for row in table:
            if not isinstance(row, list):
                continue
            for cell in row:
                if not isinstance(cell, dict):
                    continue
                all_text = cell.get("all_text")
                if isinstance(all_text, str) and all_text:
                    out.update(_extract_stat_expressions(all_text))

        if len(table) < 2 or not isinstance(table[0], list):
            continue
        p_cols: set[int] = set()
        for cell in table[0]:
            if not isinstance(cell, dict):
                continue
            if cell.get("col_span") != 1:
                continue
            col_start = cell.get("col_start")
            if not isinstance(col_start, int) or isinstance(col_start, bool):
                continue
            lines = cell.get("lines")
            if not isinstance(lines, list) or not lines:
                continue
            joined = " ".join(x for x in lines if isinstance(x, str))
            header_norm = re.sub(r"\s+", " ", joined).strip()
            header_norm = _TABLE_P_HEADER_STRIP_RE.sub("", header_norm).strip()
            if header_norm and _TABLE_P_HEADER_RE.fullmatch(header_norm):
                p_cols.add(col_start)

        if not p_cols:
            continue

        for row in table[1:]:
            if not isinstance(row, list):
                continue
            for cell in row:
                if not isinstance(cell, dict):
                    continue
                if cell.get("col_span") != 1:
                    continue
                col_start = cell.get("col_start")
                if col_start not in p_cols:
                    continue
                lines = cell.get("lines")
                if not isinstance(lines, list):
                    continue
                for line in lines:
                    if not isinstance(line, str):
                        continue
                    cleaned = _TABLE_BARE_P_STRIP_RE.sub("", line.strip()).strip()
                    if not cleaned:
                        continue
                    m = _TABLE_BARE_P_RE.fullmatch(cleaned)
                    if not m:
                        continue
                    op = _TABLE_OP_MAP.get(m.group("op"))
                    if op is None:
                        continue
                    out.add(_normalize_stat_expr(f"p{op}{m.group('num')}"))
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


_ABSENT_SENTINEL = "absent:v1"
_COMMENT_FINGERPRINT_RE = re.compile(r"^sha256:v1:[0-9a-f]{64}$")


def _clean_id_list(raw: Any) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        if isinstance(item, str):
            val = item.strip()
            if val:
                out.append(val)
    return out


def _clean_meta_str(raw: Any) -> str:
    if isinstance(raw, bool):
        return ""
    if isinstance(raw, (str, int)):
        return str(raw).strip()
    return ""


def _clean_raw_meta_str(raw: Any) -> str:
    if isinstance(raw, bool):
        return ""
    if isinstance(raw, (str, int)):
        return str(raw)
    return ""


def _clean_order(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


def _build_user_stat_set(user_stats: list[str]) -> set[str]:
    trusted: set[str] = set()
    for u_stat in user_stats:
        if not isinstance(u_stat, str):
            continue
        norm_st = _normalize_stat_expr(u_stat)
        if norm_st:
            trusted.add(norm_st)
        trusted.update(_extract_stat_expressions(u_stat))
    return trusted


def _has_uncovered_statistics(
    text: str,
    user_stats: set[str] | frozenset[str] | None = None,
) -> bool:
    """Return True iff text contains any statistical match not covered by user_stats."""
    if not text:
        return False
    for pat in RISK_PATTERNS["fabricated_statistics"]:
        for m in re.finditer(pat, text, flags=re.IGNORECASE):
            if not _stat_grounded_in_text(text, m, "", user_stats):
                return True
    return False


class _SourceTrustLoader:
    """Lazily verify source DOCX files against project_state.json and cache trusted statistics."""

    def __init__(self, project_root: Path, comment_units: list[dict[str, Any]]) -> None:
        self.project_root = project_root
        self.comment_units = comment_units
        self.project_errors: list[tuple[str, str, str]] = []
        self._project_error_codes: set[str] = set()
        self.project_notices: list[str] = []
        self._project_notice_codes: set[str] = set()

        self._state_loaded = False
        self._identity_ok = False
        self._ms_path: Path | None = None
        self._ms_expected_hash = ""
        self._ms_expected_raw_hash = ""
        self._comments_path: Path | None = None
        self._comments_expected_hash = ""
        self._si_absent = True
        self._si_path: Path | None = None
        self._si_expected_hash = ""
        self._si_expected_raw_hash = ""

        self._bfp_attempted = False
        self._bfp: Any = None

        self._ms_loaded = False
        self._ms_cache: dict[str, set[str]] = {}

        self._si_loaded = False
        self._si_cache: dict[str, set[str]] = {}

        self._comments_loaded = False
        self._comments_ready = False
        self._comment_row_stats: list[set[str]] = []
        self._comment_map_by_obj: dict[int, tuple[int | None, str | None, str | None]] = {}

    def _record_project_error(self, reason_code: str, detail: str) -> None:
        if reason_code in self._project_error_codes:
            return
        self._project_error_codes.add(reason_code)
        self.project_errors.append(("project", "source_verification_error", f"{reason_code}: {detail}"))

    def _record_table_skip_notice(self, reason_code: str, detail: str) -> None:
        if reason_code in self._project_notice_codes:
            return
        self._project_notice_codes.add(reason_code)
        self.project_notices.append(f"INFO: [project] table_stats_skipped: {reason_code}: {detail}")

    def _resolve_source_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        if not p.is_absolute():
            p = self.project_root / p
        return p

    def _read_regular_file_bytes(self, path: Path, missing_code: str, label: str) -> bytes | None:
        try:
            st = os.stat(path)
        except OSError as exc:
            self._record_project_error(missing_code, f"{label} source missing or unreadable ({path}): {exc}")
            return None
        if not stat.S_ISREG(st.st_mode):
            self._record_project_error(missing_code, f"{label} source is not a regular file ({path})")
            return None
        try:
            return path.read_bytes()
        except OSError as exc:
            self._record_project_error(missing_code, f"{label} source unreadable ({path}): {exc}")
            return None

    def _ensure_bfp(self) -> Any:
        if self._bfp_attempted:
            return self._bfp
        self._bfp_attempted = True
        try:
            import build_full_package as bfp
        except ImportError as exc:
            self._record_project_error("docx_dependency_missing", f"python-docx dependency unavailable: {exc}")
            return None
        self._bfp = bfp
        return bfp

    def _ensure_identity(self) -> bool:
        if self._state_loaded:
            return self._identity_ok
        self._state_loaded = True
        state_path = self.project_root / "project_state.json"
        try:
            st = os.stat(state_path)
        except FileNotFoundError:
            self._record_project_error("project_state_missing", f"project_state.json not found ({state_path})")
            return False
        except NotADirectoryError:
            self._record_project_error("project_state_missing", f"project_state.json path invalid ({state_path})")
            return False
        except OSError as exc:
            self._record_project_error("project_state_invalid", f"project_state.json unreadable ({state_path}): {exc}")
            return False
        if not stat.S_ISREG(st.st_mode):
            self._record_project_error("project_state_missing", f"project_state.json is not a regular file ({state_path})")
            return False

        try:
            raw_text = state_path.read_bytes().decode("utf-8")
            state = json.loads(raw_text)
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._record_project_error("project_state_invalid", f"invalid project_state.json ({state_path}): {exc}")
            return False
        if not isinstance(state, dict):
            self._record_project_error("project_state_invalid", "project_state.json top-level must be an object")
            return False

        identity = state.get("input_identity")
        if not isinstance(identity, dict):
            self._record_project_error("input_identity_missing_or_invalid", "missing or invalid input_identity")
            return False
        semantic = identity.get("semantic")
        if not isinstance(semantic, dict):
            self._record_project_error("input_identity_missing_or_invalid", "missing or invalid input_identity.semantic")
            return False

        parsed: dict[str, tuple[Path, str]] = {}
        for key in ("manuscript", "comments"):
            rec = identity.get(key)
            sem_hash = semantic.get(f"{key}_sha256")
            if not isinstance(rec, dict):
                self._record_project_error("input_identity_missing_or_invalid", f"input_identity.{key} must be an object")
                return False
            raw_p = rec.get("path")
            if not isinstance(raw_p, str) or not raw_p.strip():
                self._record_project_error("input_identity_missing_or_invalid", f"input_identity.{key}.path must be a non-empty string")
                return False
            if not isinstance(sem_hash, str) or not sem_hash.strip() or sem_hash == _ABSENT_SENTINEL:
                self._record_project_error("input_identity_missing_or_invalid", f"input_identity.semantic.{key}_sha256 is missing or invalid")
                return False
            parsed[key] = (self._resolve_source_path(raw_p.strip()), sem_hash.strip())

        si_rec = identity.get("si")
        si_sem = semantic.get("si_sha256")
        si_expected_raw = ""
        if si_rec == _ABSENT_SENTINEL and si_sem == _ABSENT_SENTINEL:
            self._si_absent = True
            self._si_path = None
            self._si_expected_hash = _ABSENT_SENTINEL
        elif (
            isinstance(si_rec, dict)
            and isinstance(si_rec.get("path"), str)
            and si_rec["path"].strip()
            and isinstance(si_sem, str)
            and si_sem.strip()
            and si_sem != _ABSENT_SENTINEL
        ):
            self._si_absent = False
            self._si_path = self._resolve_source_path(si_rec["path"].strip())
            self._si_expected_hash = si_sem.strip()
            raw_si_hash = si_rec.get("raw_sha256")
            if isinstance(raw_si_hash, str) and raw_si_hash.strip():
                si_expected_raw = raw_si_hash.strip().lower()
        else:
            self._record_project_error("input_identity_missing_or_invalid", "input_identity.si and semantic.si_sha256 are invalid or inconsistent")
            return False

        self._ms_path, self._ms_expected_hash = parsed["manuscript"]
        ms_raw_hash = identity["manuscript"].get("raw_sha256")
        self._ms_expected_raw_hash = (
            ms_raw_hash.strip().lower()
            if isinstance(ms_raw_hash, str) and ms_raw_hash.strip()
            else ""
        )
        self._si_expected_raw_hash = si_expected_raw
        self._comments_path, self._comments_expected_hash = parsed["comments"]
        self._identity_ok = True
        return True

    @staticmethod
    def _extract_unit_cache(units: list[dict[str, Any]]) -> dict[str, set[str]]:
        cache: dict[str, set[str]] = {}
        for u in units:
            uid = str(u.get("unit_id") or "").strip()
            if not uid:
                continue
            parts: list[str] = []
            txt = u.get("text")
            if isinstance(txt, str) and txt.strip():
                parts.append(txt)
            caps = u.get("figure_captions")
            if isinstance(caps, list):
                parts.extend(c for c in caps if isinstance(c, str) and c.strip())
            cache[uid] = _extract_stat_expressions("\n".join(parts))
        return cache

    def _merge_table_stats_if_raw_verified(
        self,
        *,
        bfp: Any,
        raw: bytes,
        prefix: str,
        units: list[dict[str, Any]],
        unit_cache: dict[str, set[str]],
        expected_raw_hash: str,
        missing_code: str,
        mismatch_code: str,
        unparsable_code: str,
        label: str,
        source_path: Path,
    ) -> None:
        if not expected_raw_hash:
            self._record_table_skip_notice(
                missing_code,
                f"{label} raw_sha256 missing or empty in project_state.json ({source_path})",
            )
            return
        actual_raw = "sha256:" + hashlib.sha256(raw).hexdigest()
        if actual_raw != expected_raw_hash:
            self._record_table_skip_notice(
                mismatch_code,
                f"{label} raw_sha256 mismatch ({source_path}); table statistics skipped",
            )
            return
        try:
            tables_by_unit = bfp.extract_docx_tables_by_unit_in_memory(raw, prefix, units=units)
        except Exception as exc:
            self._record_project_error(
                unparsable_code,
                f"failed to extract tables from {label} docx ({source_path}): {exc}",
            )
            return
        for uid, tables in tables_by_unit.items():
            table_stats = _extract_table_stat_expressions(tables)
            if table_stats:
                unit_cache.setdefault(uid, set()).update(table_stats)

    def _ensure_manuscript(self) -> dict[str, set[str]]:
        if self._ms_loaded:
            return self._ms_cache
        self._ms_loaded = True
        if not self._ensure_identity() or self._ms_path is None:
            return self._ms_cache
        bfp = self._ensure_bfp()
        if bfp is None:
            return self._ms_cache

        raw = self._read_regular_file_bytes(self._ms_path, "manuscript_source_missing_or_unreadable", "manuscript")
        if raw is None:
            return self._ms_cache
        try:
            actual_hash = bfp.docx_semantic_sha256(raw)
        except Exception as exc:
            self._record_project_error("manuscript_source_unparsable", f"failed to parse manuscript docx ({self._ms_path}): {exc}")
            return self._ms_cache
        if actual_hash != self._ms_expected_hash:
            self._record_project_error("manuscript_semantic_hash_mismatch", f"manuscript semantic hash mismatch ({self._ms_path})")
            return self._ms_cache
        try:
            ms_units = bfp.atomize_docx_units_in_memory(raw, "m")
        except Exception as exc:
            self._record_project_error("manuscript_source_unparsable", f"failed to atomize manuscript docx ({self._ms_path}): {exc}")
            return self._ms_cache
        self._ms_cache = self._extract_unit_cache(ms_units)
        self._merge_table_stats_if_raw_verified(
            bfp=bfp,
            raw=raw,
            prefix="m",
            units=ms_units,
            unit_cache=self._ms_cache,
            expected_raw_hash=self._ms_expected_raw_hash,
            missing_code="manuscript_raw_sha256_missing",
            mismatch_code="manuscript_raw_sha256_mismatch",
            unparsable_code="manuscript_source_unparsable",
            label="manuscript",
            source_path=self._ms_path,
        )
        return self._ms_cache

    def _ensure_si(self) -> dict[str, set[str]]:
        if self._si_loaded:
            return self._si_cache
        self._si_loaded = True
        if not self._ensure_identity():
            return self._si_cache
        if self._si_absent or self._si_path is None:
            self._record_project_error("si_source_missing_or_unreadable", "si_unit_ids referenced in project without SI source (absent:v1)")
            return self._si_cache
        bfp = self._ensure_bfp()
        if bfp is None:
            return self._si_cache

        raw = self._read_regular_file_bytes(self._si_path, "si_source_missing_or_unreadable", "si")
        if raw is None:
            return self._si_cache
        try:
            actual_hash = bfp.docx_semantic_sha256(raw)
        except Exception as exc:
            self._record_project_error("si_source_unparsable", f"failed to parse si docx ({self._si_path}): {exc}")
            return self._si_cache
        if actual_hash != self._si_expected_hash:
            self._record_project_error("si_semantic_hash_mismatch", f"si semantic hash mismatch ({self._si_path})")
            return self._si_cache
        try:
            si_units = bfp.atomize_docx_units_in_memory(raw, "s")
        except Exception as exc:
            self._record_project_error("si_source_unparsable", f"failed to atomize si docx ({self._si_path}): {exc}")
            return self._si_cache
        self._si_cache = self._extract_unit_cache(si_units)
        self._merge_table_stats_if_raw_verified(
            bfp=bfp,
            raw=raw,
            prefix="s",
            units=si_units,
            unit_cache=self._si_cache,
            expected_raw_hash=self._si_expected_raw_hash,
            missing_code="si_raw_sha256_missing",
            mismatch_code="si_raw_sha256_mismatch",
            unparsable_code="si_source_unparsable",
            label="si",
            source_path=self._si_path,
        )
        return self._si_cache

    def _ensure_comments(self) -> bool:
        if self._comments_loaded:
            return self._comments_ready
        self._comments_loaded = True
        if not self._ensure_identity() or self._comments_path is None:
            return False
        bfp = self._ensure_bfp()
        if bfp is None:
            return False

        raw = self._read_regular_file_bytes(self._comments_path, "comments_source_missing_or_unreadable", "comments")
        if raw is None:
            return False
        try:
            comments_text = bfp.read_docx_text_from_bytes(raw)
            ordered_rows = bfp.collect_comment_pairs(comments_text)
            sem_email = bfp.extract_semantic_email(comments_text)
            actual_hash = bfp.comments_semantic_sha256(ordered_rows, sem_email)
        except Exception as exc:
            self._record_project_error("comments_source_unparsable", f"failed to parse comments docx ({self._comments_path}): {exc}")
            return False
        if actual_hash != self._comments_expected_hash:
            self._record_project_error("comments_semantic_hash_mismatch", f"comments semantic hash mismatch ({self._comments_path})")
            return False

        simplify_ws = bfp.simplify_ws
        fp_to_indices: dict[str, list[int]] = {}
        key_to_indices: dict[tuple[str, str, str], list[int]] = {}
        self._comment_row_stats = []
        for idx, row in enumerate(ordered_rows):
            fp = bfp.comment_fingerprint(row.reviewer, row.section, row.number, row.comment_en)
            fp_to_indices.setdefault(fp, []).append(idx)
            triple = (
                simplify_ws(row.reviewer).lower(),
                simplify_ws(row.section).lower(),
                simplify_ws(row.number).lower(),
            )
            key_to_indices.setdefault(triple, []).append(idx)
            self._comment_row_stats.append(_extract_stat_expressions(row.comment_en))

        total_rows = len(ordered_rows)
        total_comment_units = len(self.comment_units)

        def _resolve_by_order(
            u_order: int | None,
            u_rev: str,
            u_sec: str,
            u_num: str,
            candidates: list[int] | None,
        ) -> int | None:
            if u_order is None or total_comment_units != total_rows:
                return None
            if not (1 <= u_order <= total_rows):
                return None
            idx = u_order - 1
            if candidates is not None and idx not in candidates:
                return None
            row = ordered_rows[idx]
            if u_rev and simplify_ws(u_rev).lower() != simplify_ws(row.reviewer).lower():
                return None
            if u_sec and simplify_ws(u_sec).lower() != simplify_ws(row.section).lower():
                return None
            if u_num and simplify_ws(u_num).lower() != simplify_ws(row.number).lower():
                return None
            return idx

        preliminary: dict[int, tuple[int | None, str | None, str | None]] = {}
        row_hits: dict[int, int] = {}

        for unit in self.comment_units:
            source = unit.get("source") if isinstance(unit.get("source"), dict) else {}
            content = unit.get("content") if isinstance(unit.get("content"), dict) else {}
            u_rev = _clean_meta_str(unit.get("reviewer"))
            u_sec = _clean_meta_str(unit.get("section"))
            u_num = _clean_meta_str(unit.get("comment_number"))
            u_order = _clean_order(unit.get("order"))

            fp_raw = source.get("reviewer_comment_fingerprint")
            has_fp = fp_raw is not None and not (isinstance(fp_raw, str) and not fp_raw.strip())

            mapped_idx: int | None = None
            err_code: str | None = None
            err_msg: str | None = None

            if has_fp:
                if not isinstance(fp_raw, str):
                    err_code = "comment_fingerprint_invalid_or_missing_in_source"
                    err_msg = "source.reviewer_comment_fingerprint must be a string"
                else:
                    fp = fp_raw.strip()
                    if not _COMMENT_FINGERPRINT_RE.fullmatch(fp):
                        err_code = "comment_fingerprint_invalid_or_missing_in_source"
                        err_msg = "source.reviewer_comment_fingerprint has invalid format"
                    elif fp not in fp_to_indices:
                        err_code = "comment_fingerprint_invalid_or_missing_in_source"
                        err_msg = "source.reviewer_comment_fingerprint not found in comments source"
                    else:
                        rc_en_raw = content.get("reviewer_comment_en")
                        if not isinstance(rc_en_raw, str):
                            err_code = "reviewer_comment_tampered"
                            err_msg = "content.reviewer_comment_en is missing or not a string"
                        else:
                            recomputed = bfp.comment_fingerprint(
                                _clean_raw_meta_str(unit.get("reviewer")),
                                _clean_raw_meta_str(unit.get("section")),
                                _clean_raw_meta_str(unit.get("comment_number")),
                                rc_en_raw,
                            )
                            if recomputed != fp:
                                err_code = "reviewer_comment_tampered"
                                err_msg = "recomputed comment fingerprint does not match source.reviewer_comment_fingerprint"
                            else:
                                indices = fp_to_indices[fp]
                                if len(indices) == 1:
                                    mapped_idx = indices[0]
                                else:
                                    mapped_idx = _resolve_by_order(u_order, u_rev, u_sec, u_num, indices)
                                    if mapped_idx is None:
                                        err_code = "comment_mapping_unresolvable"
                                        err_msg = "duplicate source comment fingerprints cannot be disambiguated by order"
            else:
                if u_rev and u_sec and u_num:
                    triple = (
                        simplify_ws(u_rev).lower(),
                        simplify_ws(u_sec).lower(),
                        simplify_ws(u_num).lower(),
                    )
                    candidates = key_to_indices.get(triple, [])
                    if len(candidates) == 1:
                        mapped_idx = candidates[0]
                    elif len(candidates) > 1:
                        mapped_idx = _resolve_by_order(u_order, u_rev, u_sec, u_num, candidates)
                else:
                    mapped_idx = _resolve_by_order(u_order, u_rev, u_sec, u_num, None)

                if mapped_idx is None:
                    err_code = "comment_mapping_unresolvable"
                    err_msg = "comment unit without fingerprint cannot be uniquely mapped to comments source"
                else:
                    src_comment = simplify_ws(ordered_rows[mapped_idx].comment_en)
                    if src_comment:
                        rc_en_raw = content.get("reviewer_comment_en")
                        if (
                            not isinstance(rc_en_raw, str)
                            or not simplify_ws(rc_en_raw)
                            or simplify_ws(rc_en_raw) != src_comment
                        ):
                            mapped_idx = None
                            err_code = "reviewer_comment_tampered"
                            err_msg = "content.reviewer_comment_en does not match comments source"

            preliminary[id(unit)] = (mapped_idx, err_code, err_msg)
            if mapped_idx is not None and err_code is None:
                row_hits[mapped_idx] = row_hits.get(mapped_idx, 0) + 1

        self._comment_map_by_obj = {}
        for obj_id, (mapped_idx, err_code, err_msg) in preliminary.items():
            if mapped_idx is not None and err_code is None and row_hits.get(mapped_idx, 0) > 1:
                self._comment_map_by_obj[obj_id] = (
                    None,
                    "comment_mapping_duplicate",
                    f"multiple comment units map to source comment index {mapped_idx}",
                )
            else:
                self._comment_map_by_obj[obj_id] = (mapped_idx, err_code, err_msg)

        self._comments_ready = True
        return True

    def collect_trusted_stats_for_unit(
        self,
        unit: dict[str, Any],
        uid: str,
        *,
        is_email: bool,
        links: dict[str, Any],
    ) -> tuple[set[str], list[tuple[str, str, str]]]:
        """Collect source-verified statistics for one unit with uncovered statistics."""
        trusted: set[str] = set()
        unit_errors: list[tuple[str, str, str]] = []

        # 1. Manuscript source (independent).
        ms_cache = self._ensure_manuscript()
        for mid in _clean_id_list(links.get("manuscript_unit_ids")):
            if mid in ms_cache:
                trusted.update(ms_cache[mid])

        # 2. SI source (independent, triggered only when si_unit_ids is non-empty).
        si_links = _clean_id_list(links.get("si_unit_ids"))
        if si_links:
            si_cache = self._ensure_si()
            for sid in si_links:
                if sid in si_cache:
                    trusted.update(si_cache[sid])

        # 3. Comments source (independent, non-email units only).
        if not is_email and self._ensure_comments():
            mapped_idx, err_code, err_msg = self._comment_map_by_obj.get(
                id(unit),
                (None, "comment_mapping_unresolvable", "comment unit missing from comments mapping"),
            )
            if err_code is not None:
                unit_errors.append((uid, "source_verification_error", f"{err_code}: {err_msg}"))
            elif mapped_idx is not None:
                trusted.update(self._comment_row_stats[mapped_idx])

        return trusted, unit_errors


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


_HARD_CATEGORIES = (
    FABRICATION_CATEGORIES
    | {"overpromise"}
    | HARD_STYLE_CATEGORIES
    | {"source_verification_error"}
)


def _format_risk_lines(
    all_hits: list[tuple[str, str, str]],
    notices: list[str] | None = None,
) -> tuple[int, list[str]]:
    hard_hits = [(s, c, p) for s, c, p in all_hits if c in _HARD_CATEGORIES]
    soft_hits = [(s, c, p) for s, c, p in all_hits if c not in _HARD_CATEGORIES]
    extra_notices = list(notices or [])

    if hard_hits:
        lines = ["RISK_CHECK: FAIL (hard risk detected)"]
        for source, category, pattern in hard_hits:
            if category == "source_verification_error":
                lines.append(f"- [{source}] {category}: {pattern}")
            else:
                lines.append(f"- [{source}] {category}: matched /{pattern}/")
        if soft_hits:
            lines.append("Additional warnings:")
            for source, category, pattern in soft_hits:
                lines.append(f"- [{source}] {category}: matched /{pattern}/")
        lines.extend(extra_notices)
        return 1, lines

    if soft_hits:
        lines = ["RISK_CHECK: WARN (non-blocking)"]
        for source, category, pattern in soft_hits:
            lines.append(f"- [{source}] {category}: matched /{pattern}/")
        lines.extend(extra_notices)
        return 0, lines

    lines = ["RISK_CHECK: PASS"]
    lines.extend(extra_notices)
    return 0, lines


def evaluate_project_risk(project_root: Path) -> tuple[int, list[str]]:
    """Run project-mode risk evaluation and return exit code with formatted lines."""
    root = Path(project_root)
    ledger, ledger_err = load_user_confirmations(root)
    if ledger_err is not None:
        return 1, [
            "RISK_CHECK: FAIL (hard risk detected)",
            f"- [project] ledger_or_source_error: {ledger_err}",
        ]

    units_dir = root / "units"
    if not units_dir.exists():
        return 0, [f"RISK_CHECK: SKIP (no units dir: {units_dir})"]

    loaded_entries: list[tuple[Path, dict[str, Any], bool]] = []
    comment_units: list[dict[str, Any]] = []
    for p, unit in iter_units(units_dir):
        is_email = unit.get("section") == "email" or "email" in str(unit.get("unit_id", "")).lower()
        loaded_entries.append((p, unit, is_email))
        if not is_email:
            comment_units.append(unit)

    source_loader = _SourceTrustLoader(root, comment_units)
    all_hits: list[tuple[str, str, str]] = []

    for p, unit, is_email in loaded_entries:
        uid = str(unit.get("unit_id") or p.name)
        content = unit.get("content") if isinstance(unit.get("content"), dict) else {}
        links = unit.get("links") if isinstance(unit.get("links"), dict) else {}

        response_en = str(content.get("response_en", "") or "")
        revised_en = str(content.get("revised_excerpt_en", "") or "")
        reviewer_comment_en = str(content.get("reviewer_comment_en", "") or "")
        reviewer_comment_zh = str(content.get("reviewer_comment_zh", "") or "")
        response_zh = str(content.get("response_zh", "") or "")
        revised_zh = str(content.get("revised_excerpt_zh", "") or "")

        user_stat_set = _build_user_stat_set(get_valid_user_confirmed_stats(unit, ledger=ledger))
        trusted_stats: set[str] = set(user_stat_set)

        if _has_uncovered_statistics(response_en, user_stat_set):
            verified_stats, unit_source_errors = source_loader.collect_trusted_stats_for_unit(
                unit,
                uid,
                is_email=is_email,
                links=links,
            )
            trusted_stats.update(verified_stats)
            all_hits.extend(unit_source_errors)

        for cat, pat in scan_text(
            response_en,
            skip_ai_style=is_email,
            cross_check_text="",
            trusted_stats=trusted_stats,
            reviewer_comment_text=reviewer_comment_en,
            allow_reviewer_quote_exempt=not is_email,
        ):
            all_hits.append((uid, cat, pat))

        for cat, pat in scan_text(
            revised_en,
            skip_ai_style=is_email,
            allow_reviewer_quote_exempt=False,
        ):
            if cat not in FABRICATION_CATEGORIES:
                all_hits.append((uid, cat, pat))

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

    if source_loader.project_errors:
        all_hits = source_loader.project_errors + all_hits

    for cat, msg in _check_structural_repetition(comment_units):
        all_hits.append(("cross-unit", cat, msg))
    for uid, cat, msg in _check_en_sentence_length(comment_units):
        all_hits.append((uid, cat, msg))
    for uid, cat, msg in _check_zh_sentence_length(comment_units):
        all_hits.append((uid, cat, msg))

    return _format_risk_lines(all_hits, source_loader.project_notices)


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Risk phrase checker")
    parser.add_argument("file", nargs="?", help="Path to a single text/HTML file (legacy mode)")
    parser.add_argument("--project-root", default="", help="Scan all units/*.json in a project")
    args = parser.parse_args()

    if args.project_root:
        rc, lines = evaluate_project_risk(Path(args.project_root))
        for line in lines:
            print(line)
        return rc

    all_hits: list[tuple[str, str, str]] = []
    if args.file:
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

    rc, lines = _format_risk_lines(all_hits)
    for line in lines:
        print(line)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
