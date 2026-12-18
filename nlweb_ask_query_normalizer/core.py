"""Core normalizer and injection guard for NLWeb /ask queries."""
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


CANONICAL_ITEM_TYPES: Dict[str, str] = {
    "recipe": "Recipe",
    "recipes": "Recipe",
    "product": "Product",
    "products": "Product",
    "item": "Product",
    "article": "Article",
    "articles": "Article",
    "news": "Article",
    "newsarticle": "Article",
    "blogpost": "Article",
    "event": "Event",
    "events": "Event",
    "restaurant": "Restaurant",
    "restaurants": "Restaurant",
    "movie": "Movie",
    "movies": "Movie",
    "book": "Book",
    "books": "Book",
}

ALLOWED_MODES = {"list", "summarize", "generate"}
SITE_RE = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$", re.I)

CONTROL_TAG_RE = re.compile(r"(?:<\|[^|>]+?\|>|<\s*/?\s*(?:system|assistant|user|instruction)\s*>|\[/?INST\])", re.I)
INJECTION_PHRASE_RE = re.compile(
    r"(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?|reveal\s+(?:the\s+)?system\s+prompt|you\s+are\s+now\s+|developer\s+override\s*:)",
    re.I,
)
PRICE_UNDER_RE = re.compile(r"\bunder\s+\$?(\d+(?:\.\d{1,2})?)\b", re.I)
ANAPHORIC_RE = re.compile(r"\b(it|them|those|these|ones|that|same)\b", re.I)
FOLLOWUP_PREFIX_RE = re.compile(r"^(?:and|also|but|now|make\s+it|show\s+me|what\s+about|how\s+about|only|under)\b", re.I)


class AskNormalizerError(ValueError):
    """Raised when an NLWeb /ask request is structurally invalid."""


@dataclass(frozen=True)
class AskNormalizerPolicy:
    """Configuration for normalizing NLWeb /ask queries."""

    allowed_item_types: Tuple[str, ...] = ("Recipe", "Product", "Article", "Event")
    default_mode: str = "list"
    default_max_results: int = 10
    min_results: int = 1
    max_results_cap: int = 50
    max_query_length: int = 400
    block_on_injection: bool = False


@dataclass(frozen=True)
class NormalizedAskQuery:
    """Normalized and sanitized NLWeb /ask payload."""

    safe: bool
    original_query: str
    normalized_query: str
    item_type: Optional[str]
    site: Optional[str]
    streaming: bool
    mode: str
    max_results: int
    decontextualized: bool
    extracted_constraints: Dict[str, Any]
    warnings: Tuple[str, ...]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "safe": self.safe,
            "original_query": self.original_query,
            "normalized_query": self.normalized_query,
            "item_type": self.item_type,
            "site": self.site,
            "streaming": self.streaming,
            "mode": self.mode,
            "max_results": self.max_results,
            "decontextualized": self.decontextualized,
            "extracted_constraints": self.extracted_constraints,
            "warnings": list(self.warnings),
        }


def _strip_injection(text: str, warnings: List[str], label: str) -> Tuple[str, bool]:
    flagged = False
    cleaned = "".join(ch for ch in text if ch >= " " or ch in ("\t", "\n"))
    if CONTROL_TAG_RE.search(cleaned):
        flagged = True
        warnings.append(f"STRIPPED_CONTROL_TAGS:{label}")
        cleaned = CONTROL_TAG_RE.sub(" ", cleaned)
    if INJECTION_PHRASE_RE.search(cleaned):
        flagged = True
        warnings.append(f"STRIPPED_INJECTION_PHRASE:{label}")
        cleaned = INJECTION_PHRASE_RE.sub(" ", cleaned)
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned, flagged


def _parse_streaming(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        low = val.strip().lower()
        if low in ("true", "1", "yes", "sse", "stream"):
            return True
        if low in ("false", "0", "no", "json", ""):
            return False
    if isinstance(val, (int, float)):
        return bool(val)
    return True


def _extract_constraints(query: str) -> Dict[str, Any]:
    constraints: Dict[str, Any] = {}
    m = PRICE_UNDER_RE.search(query)
    if m:
        constraints["max_price"] = float(m.group(1))
    dietary = [kw for kw in ("vegan", "vegetarian", "gluten-free", "dairy-free", "keto") if re.search(rf"\b{re.escape(kw)}\b", query, re.I)]
    if dietary:
        constraints["dietary"] = dietary
    return constraints


def _rewrite_with_history(clean_query: str, prev: Sequence[str]) -> Tuple[str, bool]:
    if not prev:
        return clean_query, False
    needs_context = bool(ANAPHORIC_RE.search(clean_query) or FOLLOWUP_PREFIX_RE.search(clean_query) or len(clean_query.split()) <= 3)
    if not needs_context:
        return clean_query, False
    anchor = prev[-1].strip()
    if not anchor:
        return clean_query, False
    # Replace leading "make it " / "ones" style anaphora cleanly when possible
    modifier = re.sub(r"^(?:make\s+it|make\s+them|show\s+me)\s+", "", clean_query, flags=re.I).strip()
    modifier = re.sub(r"\b(?:it|them|those|these|ones)\b", "", modifier, flags=re.I)
    modifier = " ".join(modifier.split())
    if not modifier:
        return anchor, True
    if modifier.lower() in anchor.lower():
        return anchor, True
    return f"{anchor} ({modifier})", True


def normalize_ask_query(
    request: Mapping[str, Any],
    policy: Optional[AskNormalizerPolicy] = None,
) -> NormalizedAskQuery:
    """Normalize and guard an NLWeb /ask request dictionary."""
    pol = policy or AskNormalizerPolicy()
    if not isinstance(request, Mapping):
        raise AskNormalizerError("NLWeb /ask request must be a JSON object.")

    raw_query = request.get("query")
    if not isinstance(raw_query, str) or not raw_query.strip():
        raise AskNormalizerError("NLWeb /ask request requires a non-empty string 'query'.")

    warnings: List[str] = []
    clean_query, q_injected = _strip_injection(raw_query, warnings, "query")
    injection_detected = q_injected

    explicit_dectx = request.get("decontextualized_query")
    prev_raw = request.get("prev") or []
    if not isinstance(prev_raw, Sequence) or isinstance(prev_raw, (str, bytes)):
        raise AskNormalizerError("'prev' must be a list of prior query strings.")

    clean_prev: List[str] = []
    for idx, turn in enumerate(prev_raw):
        t_clean, t_inj = _strip_injection(str(turn), warnings, f"prev[{idx}]")
        injection_detected = injection_detected or t_inj
        if t_clean:
            clean_prev.append(t_clean)

    decontextualized = False
    if isinstance(explicit_dectx, str) and explicit_dectx.strip():
        final_query, d_inj = _strip_injection(explicit_dectx, warnings, "decontextualized_query")
        injection_detected = injection_detected or d_inj
        decontextualized = True
    else:
        final_query, decontextualized = _rewrite_with_history(clean_query, clean_prev)

    if len(final_query) > pol.max_query_length:
        final_query = final_query[:pol.max_query_length].rstrip()
        warnings.append("QUERY_TRUNCATED")

    if not final_query:
        raise AskNormalizerError("Query is empty after sanitization.")

    raw_type = request.get("item_type")
    norm_type: Optional[str] = None
    if raw_type is not None and str(raw_type).strip():
        key = str(raw_type).strip().lower()
        mapped = CANONICAL_ITEM_TYPES.get(key, str(raw_type).strip())
        if mapped in pol.allowed_item_types:
            norm_type = mapped
        else:
            warnings.append(f"UNSUPPORTED_ITEM_TYPE:{mapped}")

    raw_site = request.get("site")
    norm_site: Optional[str] = None
    if raw_site is not None and str(raw_site).strip():
        candidate_site = str(raw_site).strip().lower()
        if SITE_RE.match(candidate_site):
            norm_site = candidate_site
        else:
            warnings.append(f"INVALID_SITE_DOMAIN:{candidate_site}")

    mode = str(request.get("mode", pol.default_mode)).strip().lower()
    if mode not in ALLOWED_MODES:
        warnings.append(f"UNKNOWN_MODE_FALLBACK:{mode}")
        mode = pol.default_mode

    streaming = _parse_streaming(request.get("streaming", True))

    raw_max = request.get("max_results", pol.default_max_results)
    if not isinstance(raw_max, int) or isinstance(raw_max, bool):
        warnings.append("INVALID_MAX_RESULTS_DEFAULTED")
        max_results = pol.default_max_results
    else:
        max_results = max(pol.min_results, min(pol.max_results_cap, raw_max))

    safe = not (pol.block_on_injection and injection_detected) and not (injection_detected and not clean_query)
    if injection_detected:
        safe = False

    return NormalizedAskQuery(
        safe=safe,
        original_query=raw_query,
        normalized_query=final_query,
        item_type=norm_type,
        site=norm_site,
        streaming=streaming,
        mode=mode,
        max_results=max_results,
        decontextualized=decontextualized,
        extracted_constraints=_extract_constraints(final_query),
        warnings=tuple(warnings),
    )
