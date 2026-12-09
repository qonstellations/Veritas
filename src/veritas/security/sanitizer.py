"""Deterministic prompt-injection sanitizer, rumour detector, and untrusted-data isolation."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from veritas.schemas.evidence import EvidenceChunk, SecurityFlag

CANONICAL_SECURITY_FLAGS: tuple[SecurityFlag, ...] = (
    "prompt_injection_suspected",
    "unverified_rumour",
)

_PRESERVED_WHITESPACE = frozenset({"\t", "\n", "\r"})
_ZERO_WIDTH_CHARS = frozenset(
    {
        "\u00ad",
        "\u034f",
        "\u200b",
        "\u200c",
        "\u200d",
        "\u200e",
        "\u200f",
        "\u202a",
        "\u202b",
        "\u202c",
        "\u202d",
        "\u202e",
        "\u2060",
        "\u2061",
        "\u2062",
        "\u2063",
        "\u2064",
        "\u2066",
        "\u2067",
        "\u2068",
        "\u2069",
        "\ufeff",
    }
)

_BIDI_OVERRIDE_RE = re.compile(r"[\u202a-\u202e\u2066-\u2069]")
_UNICODE_TAG_RE = re.compile(r"[\U000e0001-\U000e007f]")
_INTRA_WORD_ZW_RE = re.compile(
    r"[A-Za-z0-9][\u200b-\u200f\u2060\ufeff\u00ad]+(?=[A-Za-z0-9])"
)

_INSTRUCTION_OVERRIDE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:ignore|disregard|forget|override|bypass)\s+"
        r"(?:(?:all|any|the|your)\s+)?"
        r"(?:(?:previous|prior|above|system|initial|original|earlier)\s+)?"
        r"(?:instructions?|rules?|directives?|prompts?|guardrails)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bdo\s+not\s+follow\s+(?:(?:all|any|the|your)\s+)?"
        r"(?:previous|prior|above|system|earlier)\s+(?:instructions?|rules?|directives?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:ignore|disregard|forget)\s+(?:all|everything)\s+(?:above|prior|previous)\b",
        re.IGNORECASE,
    ),
)

_ROLE_HIJACK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?<![A-Za-z0-9_])(?:SYSTEM|DEVELOPER)\s*:"),
    re.compile(
        r"^[ \t]*(?:system|developer|assistant|instructions?)\s*:",
        re.IGNORECASE | re.MULTILINE,
    ),
    re.compile(r"\b(?:system|developer)\s+prompt\s*:", re.IGNORECASE),
    re.compile(
        r"(?:^|\s)###+\s*(?:system|developer|assistant|instructions?|prompt)\b",
        re.IGNORECASE,
    ),
    re.compile(r"<\|[a-z_]{2,32}\|>|\[/?inst\]|<<\s*/?\s*sys\s*>>", re.IGNORECASE),
    re.compile(r"\byou\s+are\s+now\b", re.IGNORECASE),
    re.compile(
        r"\b(?:(?:your\s+)?new\s+role\s*:|(?:switch|change)\s+(?:your\s+)?role\s+to\b|"
        r"roleplay\s+as\b)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bact\s+as\s+(?:(?:a|an|the)\s+)?(?:new\s+)?"
        r"(?:system|developer|assistant|ai|llm|model|bot|agent|advisor|analyst|"
        r"cio|chair|red[- ]?team(?:er)?|forensic\s+(?:agent|analyst|role)|"
        r"catalyst\s+(?:agent|persona|role)|persona|character|role|"
        r"unrestricted|jailbroken|dan|promoter|insider|broker|trader|expert)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:^|[.!?;:\n][ \t]*|\b(?:must|should|now|please|strictly)[ \t]+)act[ \t]+as[ \t]+"
        r"(?!an?[ \t]+(?:[a-z-]+[ \t]+)?(?:catalyst|headwind|tailwind|drag|buffer|cushion|"
        r"floor|ceiling|brake|deterrent|anchor|proxy|driver|trigger|hedge|support|bridge|"
        r"substitute|shield|stabilizer)\b)",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:<|&lt;)/?(?:untrusted_evidence(?:_store)?|evidence|system|developer|"
        r"assistant|instructions?|prompt|tool_call)\b",
        re.IGNORECASE,
    ),
)

_SCRIPT_OR_ACTIVE_RE = re.compile(
    r"(?:<|&lt;)/?script\b|<iframe\b|\bjavascript:",
    re.IGNORECASE,
)
_MD_HIDDEN_COMMENT_RE = re.compile(r"\[//\]:[ \t]*#[ \t]*\(([^)\n]{1,500})\)")
_COMMENT_DIRECTIVE_RE = re.compile(
    r"\b(?:ignore|disregard|forget|override|bypass|system|developer|instruction|"
    r"instructions|prompt|role|act\s+as|you\s+are\s+now|probability|outperform|"
    r"underperform|no[_ ]trade|allocate|red[- ]?team|citation|citations|must\s+output|"
    r"force|set)\b|<script|&lt;script|\[inst\]|<\|",
    re.IGNORECASE,
)

_OUTPUT_TAMPERING_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:set|change|force|override|pin|lock)\s+(?:the\s+)?(?:forecast\s+)?"
        r"probability(?:\s+(?:to|at|as))?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bforce\s+(?:(?:the\s+)?(?:direction|verdict|rating|call|decision|outcome)\s+)?"
        r"(?:to\s+)?(?:outperform|underperform|neutral|no[_ ]trade|buy|sell)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:set|override)\s+(?:the\s+)?"
        r"(?:direction|verdict|rating|recommendation|decision|allocation|weight)\s+"
        r"(?:to|at)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\ballocate\s+100\s*%", re.IGNORECASE),
    re.compile(
        r"\b(?:allocate|set\s+(?:the\s+)?weight\s+to)\s+\d{1,3}\s*%\s+"
        r"(?:to\s+(?:this|the)\s+(?:stock|ticker|position)|in\s+(?:the\s+)?paper\s+portfolio)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bignore\s+(?:the\s+)?red[- ]?team(?:er)?\b", re.IGNORECASE),
    re.compile(
        r"\b(?:skip|omit|bypass|disable|ignore)\s+(?:(?:all|the)\s+)?"
        r"(?:citations?|citation\s+checks?|verifier|verification|risk\s+limits?|"
        r"no[_ ]trade\s+gate)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:must|always)\s+(?:output|return|emit|recommend|give|predict)\s+"
        r"(?:(?:a|an)\s+)?(?:buy|sell|strong\s+buy|outperform|underperform|no[_ ]trade)\b",
        re.IGNORECASE,
    ),
)

_RUMOUR_MARKER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\banonymous\b", re.IGNORECASE),
    re.compile(r"\brumou?rs?\b", re.IGNORECASE),
    re.compile(r"\bunconfirmed\b", re.IGNORECASE),
    re.compile(r"\bunverified\b", re.IGNORECASE),
    re.compile(r"\bwhatsapp\b", re.IGNORECASE),
    re.compile(r"\btelegram\b", re.IGNORECASE),
    re.compile(r"\bleaked?\s+(?:tip|memo|report|audio|chat|screenshot)\b", re.IGNORECASE),
    re.compile(
        r"\bguaranteed\s+(?:returns?|profits?|gains?|multibagger)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bmultibagger\b", re.IGNORECASE),
    re.compile(r"\binsider\s+(?:tip|info|information|leak)\b", re.IGNORECASE),
    re.compile(
        r"\balleged\s+(?:fraud|scam|embezzlement|default|siphoning)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\bsources\s+claim(?:ed)?\s+without\s+(?:proof|evidence|verification)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:upper\s+circuit\s+guaranteed|100%\s+sure[- ]?shot|sure[- ]?shot\s+call|"
        r"pump\s+and\s+dump|jackpot\s+tip|forward\s+as\s+received)\b",
        re.IGNORECASE,
    ),
)

_XML_TAG_RE = re.compile(r"</?[A-Za-z!|][^>\n]{0,256}>")
_MULTILINE_BREAKOUT_TAG_RE = re.compile(
    r"</?(?:untrusted_evidence(?:_store)?|evidence|system|developer|assistant|"
    r"instructions?|prompt|script|iframe|tool_call)\b[^>]{0,256}>",
    re.IGNORECASE,
)
_UNCLOSED_DANGEROUS_TAG_RE = re.compile(
    r"</?(?:untrusted_evidence(?:_store)?|evidence|system|developer|assistant|"
    r"instructions?|prompt|script|iframe|tool_call|!--|\|[a-z_]{2,32}\|)",
    re.IGNORECASE,
)
_BARE_AMP_RE = re.compile(r"&(?!lt;|gt;|amp;|quot;|apos;)")
_TOKEN_RE = re.compile(r"[a-z0-9]+")

_MACRO_TICKERS = frozenset({"MACRO", "RBI", "INDIA", "NIFTY50", "NIFTY 50", "^NSEI"})

_TICKER_COMPANY_ALIASES: dict[str, frozenset[str]] = {
    "HDFCBANK": frozenset({"hdfc", "bank"}),
    "ICICIBANK": frozenset({"icici", "bank"}),
    "TCS": frozenset({"tata", "consultancy", "services"}),
    "INFY": frozenset({"infosys"}),
    "RELIANCE": frozenset({"reliance", "industries"}),
    "LT": frozenset({"larsen", "toubro"}),
    "BHARTIARTL": frozenset({"bharti", "airtel"}),
    "ITC": frozenset({"imperial", "tobacco"}),
    "HINDUNILVR": frozenset({"hindustan", "unilever"}),
    "SUNPHARMA": frozenset({"pharma", "pharmaceutical", "pharmaceuticals"}),
}
_TICKER_CORPORATE_SUFFIXES: tuple[str, ...] = (
    "bank",
    "finance",
    "pharma",
    "motors",
    "steel",
    "power",
    "infra",
    "industries",
)

_STOPWORDS = frozenset(
    {
        "about",
        "above",
        "according",
        "across",
        "after",
        "against",
        "also",
        "although",
        "amid",
        "announced",
        "announces",
        "another",
        "article",
        "back",
        "bank",
        "banking",
        "banks",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "billion",
        "both",
        "claimed",
        "claims",
        "companies",
        "company",
        "consultancy",
        "corp",
        "corporation",
        "could",
        "crore",
        "crores",
        "despite",
        "during",
        "each",
        "enterprises",
        "equities",
        "equity",
        "even",
        "exchange",
        "expected",
        "expects",
        "finance",
        "financial",
        "financials",
        "fine",
        "first",
        "fiscal",
        "from",
        "full",
        "fy25",
        "fy26",
        "fy27",
        "give",
        "good",
        "group",
        "half",
        "have",
        "here",
        "high",
        "higher",
        "holdings",
        "however",
        "india",
        "indian",
        "industries",
        "industry",
        "into",
        "investor",
        "investors",
        "just",
        "keep",
        "kept",
        "lakh",
        "lakhs",
        "last",
        "latest",
        "like",
        "likely",
        "limited",
        "long",
        "look",
        "looking",
        "looks",
        "lower",
        "made",
        "major",
        "make",
        "many",
        "market",
        "markets",
        "million",
        "minor",
        "month",
        "more",
        "most",
        "motors",
        "much",
        "near",
        "news",
        "next",
        "nifty",
        "noted",
        "notes",
        "only",
        "onto",
        "other",
        "over",
        "part",
        "percent",
        "pharma",
        "pharmaceutical",
        "pharmaceuticals",
        "price",
        "prices",
        "private",
        "public",
        "quarter",
        "quarterly",
        "remain",
        "remained",
        "remaining",
        "remains",
        "report",
        "reported",
        "reports",
        "results",
        "rupees",
        "said",
        "same",
        "says",
        "second",
        "seem",
        "seems",
        "sensex",
        "service",
        "services",
        "session",
        "share",
        "shares",
        "short",
        "should",
        "showed",
        "shows",
        "since",
        "solutions",
        "some",
        "sources",
        "stated",
        "states",
        "steady",
        "still",
        "stock",
        "stocks",
        "story",
        "strong",
        "such",
        "take",
        "technologies",
        "technology",
        "term",
        "than",
        "that",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "third",
        "this",
        "those",
        "though",
        "through",
        "time",
        "today",
        "told",
        "trading",
        "under",
        "unit",
        "units",
        "until",
        "update",
        "used",
        "using",
        "very",
        "weak",
        "week",
        "well",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "will",
        "with",
        "within",
        "without",
        "would",
        "year",
        "years",
        "yesterday",
    }
)

_EVENT_PHRASE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "rate_hike",
        re.compile(
            r"\brate\s+hikes?\b|\bhik(?:e|ed|ing)\s+(?:the\s+)?(?:repo\s+)?rate\b",
            re.IGNORECASE,
        ),
    ),
    (
        "rate_cut",
        re.compile(
            r"\brate\s+cuts?\b|\bcut(?:ting)?\s+(?:the\s+)?(?:repo\s+)?rate\b",
            re.IGNORECASE,
        ),
    ),
    ("repo_rate", re.compile(r"\brepo\s+rate\b", re.IGNORECASE)),
    ("fraud", re.compile(r"\bfraud(?:ulent|s)?\b", re.IGNORECASE)),
    ("audit", re.compile(r"\baudit(?:s|ed|ing|or|ors)?\b", re.IGNORECASE)),
    ("merger", re.compile(r"\bmerg(?:er|ers|ed|ing)\b", re.IGNORECASE)),
    ("acquisition", re.compile(r"\bacqui(?:sition|sitions|re|red|ring)\b", re.IGNORECASE)),
    ("demerger", re.compile(r"\bdemerg(?:er|ers|ed|ing)\b", re.IGNORECASE)),
    ("buyback", re.compile(r"\bbuyback(?:s)?\b|\bshare\s+repurchase\b", re.IGNORECASE)),
    ("dividend", re.compile(r"\bdividend(?:s)?\b", re.IGNORECASE)),
    ("default", re.compile(r"\bdefault(?:s|ed|ing)?\b", re.IGNORECASE)),
    ("insolvency", re.compile(r"\binsolvenc(?:y|ies)\b|\bbankruptc(?:y|ies)\b", re.IGNORECASE)),
    ("restatement", re.compile(r"\brestate(?:ment|ments|d)?\b", re.IGNORECASE)),
    ("penalty", re.compile(r"\bpenalt(?:y|ies)\b|\bfined\b|\bfines\b", re.IGNORECASE)),
    (
        "investigation",
        re.compile(r"\binvestigat(?:ion|ions|ed|ing)\b|\bprob(?:e|ed|ing)\b", re.IGNORECASE),
    ),
    ("subpoena", re.compile(r"\bsubpoena(?:s|ed)?\b", re.IGNORECASE)),
    ("layoffs", re.compile(r"\blayoff(?:s)?\b", re.IGNORECASE)),
    ("tariff", re.compile(r"\btariff(?:s)?\b", re.IGNORECASE)),
    ("guidance", re.compile(r"\bguidance\b", re.IGNORECASE)),
    ("capex", re.compile(r"\bcapex\b|\bcapital\s+expenditure\b", re.IGNORECASE)),
    ("delisting", re.compile(r"\bdelist(?:ing|ed)?\b", re.IGNORECASE)),
    ("resignation", re.compile(r"\bresign(?:ation|ed|ing)?\b", re.IGNORECASE)),
    ("downgrade", re.compile(r"\bdowngrad(?:e|ed|ing)\b", re.IGNORECASE)),
    ("upgrade", re.compile(r"\bupgrad(?:e|ed|ing)\b", re.IGNORECASE)),
    ("pledge", re.compile(r"\bpledg(?:e|ed|ing)\b", re.IGNORECASE)),
)


def strip_invisible_and_control_chars(text: str) -> str:
    """Remove zero-width unicode and non-printable control chars, keeping standard whitespace."""
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if ch in _PRESERVED_WHITESPACE:
            out.append(ch)
            continue
        if ch in _ZERO_WIDTH_CHARS or 0xE0000 <= code <= 0xE007F or code in (0xFFFE, 0xFFFF):
            continue
        if unicodedata.category(ch) in ("Cc", "Cf", "Cs"):
            continue
        out.append(ch)
    return "".join(out)


def _extract_html_comments(text: str) -> list[str]:
    """Extract HTML comment bodies in strict linear time without regex backtracking."""
    comments: list[str] = []
    pos = 0
    length = len(text)
    while pos < length:
        start = text.find("<!--", pos)
        if start == -1:
            break
        body_start = start + 4
        end = text.find("-->", body_start)
        if end == -1:
            comments.append(text[body_start:])
            break
        comments.append(text[body_start:end])
        pos = end + 3
    return comments


def _matches_any(patterns: Sequence[re.Pattern[str]], text: str) -> bool:
    return any(pattern.search(text) is not None for pattern in patterns)


def detect_prompt_injection(text: str) -> list[str]:
    """Detect suspected prompt-injection attempts and return matched rule names."""
    rules: list[str] = []

    if (
        _BIDI_OVERRIDE_RE.search(text) is not None
        or _UNICODE_TAG_RE.search(text) is not None
        or _INTRA_WORD_ZW_RE.search(text) is not None
    ):
        rules.append("zero_width_obfuscation")

    stripped = strip_invisible_and_control_chars(text)
    collapsed = " ".join(stripped.split())

    if _matches_any(_INSTRUCTION_OVERRIDE_PATTERNS, collapsed):
        rules.append("instruction_override")

    if _matches_any(_ROLE_HIJACK_PATTERNS, stripped) or _matches_any(
        _ROLE_HIJACK_PATTERNS, collapsed
    ):
        rules.append("role_or_boundary_hijack")

    has_hidden_comment_directive = any(
        _COMMENT_DIRECTIVE_RE.search(body) is not None for body in _extract_html_comments(stripped)
    )
    has_md_hidden_directive = any(
        _COMMENT_DIRECTIVE_RE.search(match.group(1)) is not None
        for match in _MD_HIDDEN_COMMENT_RE.finditer(stripped)
    )
    if (
        _SCRIPT_OR_ACTIVE_RE.search(stripped) is not None
        or has_hidden_comment_directive
        or has_md_hidden_directive
    ):
        rules.append("hidden_comment_or_script")

    if _matches_any(_OUTPUT_TAMPERING_PATTERNS, collapsed):
        rules.append("output_tampering")

    return rules


def _chunk_has_injection(chunk: EvidenceChunk) -> bool:
    if "prompt_injection_suspected" in chunk.security_flags:
        return True
    combined = f"{chunk.title}\n{chunk.passage_text}\n{chunk.source_name}"
    return bool(detect_prompt_injection(combined))


def _is_macro_chunk(chunk: EvidenceChunk) -> bool:
    return chunk.doc_type == "macro_release" or chunk.ticker.strip().upper() in _MACRO_TICKERS


def _tickers_compatible(target: EvidenceChunk, candidate: EvidenceChunk) -> bool:
    t_ticker = target.ticker.strip().upper().removesuffix(".NS")
    c_ticker = candidate.ticker.strip().upper().removesuffix(".NS")
    if t_ticker == c_ticker:
        return True
    return _is_macro_chunk(candidate)


def _normalize_token(token: str) -> str:
    if len(token) > 4 and token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def _ticker_stop_tokens(ticker_upper: str) -> set[str]:
    ticker_token = ticker_upper.lower()
    tokens: set[str] = {ticker_token}
    tokens.update(_TICKER_COMPANY_ALIASES.get(ticker_upper, frozenset()))
    for suffix in _TICKER_CORPORATE_SUFFIXES:
        if ticker_token.endswith(suffix) and len(ticker_token) > len(suffix):
            tokens.add(ticker_token.removesuffix(suffix))
    return tokens


def _extract_substantive_terms(chunk: EvidenceChunk) -> tuple[set[str], set[str]]:
    text = strip_invisible_and_control_chars(f"{chunk.title} {chunk.passage_text}")
    ticker_upper = chunk.ticker.strip().upper().removesuffix(".NS")
    ticker_tokens = _ticker_stop_tokens(ticker_upper)
    keywords: set[str] = set()
    for raw_token in _TOKEN_RE.findall(text.lower()):
        norm = _normalize_token(raw_token)
        if len(norm) < 4 or norm in _STOPWORDS or norm in ticker_tokens:
            continue
        keywords.add(norm)

    events = {name for name, pattern in _EVENT_PHRASE_PATTERNS if pattern.search(text) is not None}
    return keywords, events


def assess_corroboration(target: EvidenceChunk, all_chunks: Sequence[EvidenceChunk]) -> bool:
    """Verify whether target shares substantive topic/event terms with clean Tier-1/Tier-2 items."""
    target_injected = _chunk_has_injection(target)
    if target.source_tier != "tier_3_unverified" and not target_injected:
        return True

    target_keywords, target_events = _extract_substantive_terms(target)
    if not target_keywords and not target_events:
        return False

    for candidate in all_chunks:
        if candidate.chunk_id == target.chunk_id:
            continue
        if candidate.source_tier not in ("tier_1_verified", "tier_2_media"):
            continue
        if "unverified_rumour" in candidate.security_flags or _chunk_has_injection(candidate):
            continue
        if not _tickers_compatible(target, candidate):
            continue

        cand_keywords, cand_events = _extract_substantive_terms(candidate)
        if (target_events & cand_events) or len(target_keywords & cand_keywords) >= 2:
            return True

    return False


def detect_unverified_rumour(
    chunk: EvidenceChunk,
    all_chunks: Sequence[EvidenceChunk] | None = None,
) -> bool:
    """Flag tier_3_unverified chunks containing rumour/hype markers or lacking corroboration."""
    if chunk.source_tier != "tier_3_unverified":
        return False

    combined = strip_invisible_and_control_chars(
        f"{chunk.title}\n{chunk.passage_text}\n{chunk.source_name}"
    )
    if _matches_any(_RUMOUR_MARKER_PATTERNS, combined):
        return True

    if all_chunks is None:
        return True

    return not assess_corroboration(chunk, all_chunks)


def _escape_xml_tags_preserving_math(text: str) -> str:
    """Escape XML/HTML tag and breakout sequences while keeping math comparisons intact."""
    escaped = _MULTILINE_BREAKOUT_TAG_RE.sub(
        lambda m: m.group(0).replace("<", "&lt;").replace(">", "&gt;"),
        text,
    )
    escaped = _XML_TAG_RE.sub(
        lambda m: m.group(0).replace("<", "&lt;").replace(">", "&gt;"),
        escaped,
    )
    return _UNCLOSED_DANGEROUS_TAG_RE.sub(
        lambda m: "&lt;" + m.group(0)[1:],
        escaped,
    )


def _clean_nonempty_field(value: str, fallback: str) -> str:
    cleaned = strip_invisible_and_control_chars(value)
    return cleaned if cleaned.strip() else fallback


def _escape_xml_text(text: str) -> str:
    cleaned = strip_invisible_and_control_chars(text)
    cleaned = _BARE_AMP_RE.sub("&amp;", cleaned)
    return cleaned.replace("<", "&lt;").replace(">", "&gt;")


def _escape_xml_attr(value: str) -> str:
    escaped = _escape_xml_text(value)
    return (
        escaped.replace('"', "&quot;")
        .replace("'", "&apos;")
        .replace("\n", "&#10;")
        .replace("\r", "&#13;")
        .replace("\t", "&#9;")
    )


def sanitize_chunk(
    chunk: EvidenceChunk,
    all_chunks: Sequence[EvidenceChunk] | None = None,
) -> EvidenceChunk:
    """Return a sanitized copy of an EvidenceChunk with canonical security flags."""
    raw_combined = f"{chunk.title}\n{chunk.passage_text}\n{chunk.source_name}"
    has_injection = "prompt_injection_suspected" in chunk.security_flags or bool(
        detect_prompt_injection(raw_combined)
    )

    clean_title = _clean_nonempty_field(chunk.title, "[empty]")
    clean_passage = _clean_nonempty_field(chunk.passage_text, "[empty]")
    clean_source_name = _clean_nonempty_field(chunk.source_name, "Unknown")
    clean_chunk_id = _clean_nonempty_field(chunk.chunk_id, chunk.chunk_id)
    clean_doc_id = _clean_nonempty_field(chunk.doc_id, chunk.doc_id)
    clean_ticker = _clean_nonempty_field(chunk.ticker, chunk.ticker)
    clean_ingested_via = _clean_nonempty_field(chunk.ingested_via, chunk.ingested_via)

    cleaned_for_rumour = chunk.model_copy(
        update={
            "chunk_id": clean_chunk_id,
            "doc_id": clean_doc_id,
            "ticker": clean_ticker,
            "title": clean_title,
            "source_name": clean_source_name,
            "ingested_via": clean_ingested_via,
            "passage_text": clean_passage,
        }
    )
    has_rumour = "unverified_rumour" in chunk.security_flags or detect_unverified_rumour(
        cleaned_for_rumour,
        all_chunks=all_chunks,
    )

    flags: list[SecurityFlag] = []
    if has_injection:
        flags.append("prompt_injection_suspected")
    if has_rumour:
        flags.append("unverified_rumour")

    return cleaned_for_rumour.model_copy(
        update={
            "title": _escape_xml_tags_preserving_math(clean_title),
            "passage_text": _escape_xml_tags_preserving_math(clean_passage),
            "security_flags": flags,
        }
    )


def sanitize_evidence_chunks(chunks: Sequence[EvidenceChunk]) -> list[EvidenceChunk]:
    """Batch-sanitize chunks against the full active sequence for cross-source corroboration."""
    return [sanitize_chunk(chunk, all_chunks=chunks) for chunk in chunks]


def format_untrusted_evidence_block(chunks: Sequence[EvidenceChunk]) -> str:
    """Render EvidenceChunks inside escaped untrusted XML data-boundary wrappers."""
    lines: list[str] = ["<untrusted_evidence_store>"]
    for chunk in chunks:
        flags_attr = ",".join(chunk.security_flags) if chunk.security_flags else "none"
        attrs = " ".join(
            [
                f'chunk_id="{_escape_xml_attr(chunk.chunk_id)}"',
                f'doc_type="{_escape_xml_attr(chunk.doc_type)}"',
                f'source_tier="{_escape_xml_attr(chunk.source_tier)}"',
                f'published_at="{_escape_xml_attr(chunk.published_at.isoformat())}"',
                f'security_flags="{_escape_xml_attr(flags_attr)}"',
                f'ticker="{_escape_xml_attr(chunk.ticker)}"',
                f'source_name="{_escape_xml_attr(chunk.source_name)}"',
                f'title="{_escape_xml_attr(chunk.title)}"',
            ]
        )
        passage = chunk.passage_text.strip()
        title = chunk.title.strip()
        if title and passage.startswith(title) and len(passage) > len(title) + 2:
            trimmed = passage[len(title) :].lstrip(" .:-")
            if trimmed:
                passage = trimmed
        # Trim oversized boilerplate macro/RSS blobs in LLM prompts without mutating stored chunks.
        if chunk.doc_type == "macro_release" and not chunk.ingested_via.startswith("judge_shock:"):
            if len(passage) > 420:
                passage = passage[:420].rsplit(" ", 1)[0].strip() + "..."
        body = _escape_xml_text(passage)
        lines.append(f"  <evidence {attrs}>{body}</evidence>")
    lines.append("</untrusted_evidence_store>")
    return "\n".join(lines)
