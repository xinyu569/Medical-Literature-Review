from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class GroundingStatus(str, Enum):
    EXACT = "exact"
    FUZZY = "fuzzy"
    HALLUCINATED = "hallucinated"
    NOT_APPLICABLE = "not_applicable"

    @property
    def label(self) -> str:
        return _STATUS_LABELS[self]


_STATUS_LABELS: dict["GroundingStatus", str] = {
    GroundingStatus.EXACT: "exact match",
    GroundingStatus.FUZZY: "partial match",
    GroundingStatus.HALLUCINATED: "not found",
    GroundingStatus.NOT_APPLICABLE: "no quote",
}


@dataclass(frozen=True)
class GroundingResult:
    status: GroundingStatus
    score: float
    matched_span: str | None = None
    note: str | None = None


FUZZY_THRESHOLD = 0.85
MIN_QUOTE_TOKENS = 3


def ground_quote(quote: str | None, source: str | None) -> GroundingResult:
    if not quote or not quote.strip():
        return GroundingResult(
            status=GroundingStatus.NOT_APPLICABLE,
            score=0.0,
            note="No quote produced by extractor.",
        )
    if not source or not source.strip():
        return GroundingResult(
            status=GroundingStatus.NOT_APPLICABLE,
            score=0.0,
            note="No source text available to verify against.",
        )

    quote_norm = _normalize(quote)
    source_norm = _normalize(source)

    if not quote_norm:
        return GroundingResult(
            status=GroundingStatus.NOT_APPLICABLE,
            score=0.0,
            note="Quote normalizes to empty string.",
        )

    if quote_norm in source_norm:
        return GroundingResult(
            status=GroundingStatus.EXACT,
            score=1.0,
            matched_span=quote,
        )

    score, span = _fuzzy_score(quote_norm, source_norm, source)
    if score >= FUZZY_THRESHOLD:
        return GroundingResult(
            status=GroundingStatus.FUZZY,
            score=score,
            matched_span=span,
        )
    return GroundingResult(
        status=GroundingStatus.HALLUCINATED,
        score=score,
        matched_span=span,
        note=(
            "Quote could not be located in the source abstract; "
            "the extractor may have fabricated or paraphrased it."
        ),
    )


def _normalize(text: str) -> str:
    lowered = text.lower()
    cleaned_chars = [ch if ch.isalnum() or ch.isspace() else " " for ch in lowered]
    return " ".join("".join(cleaned_chars).split())


def _fuzzy_score(quote_norm: str, source_norm: str, source_original: str) -> tuple[float, str | None]:
    quote_tokens = quote_norm.split()
    source_tokens = source_norm.split()
    if len(quote_tokens) < MIN_QUOTE_TOKENS or not source_tokens:
        return 0.0, None

    quote_set = set(quote_tokens)
    window = min(len(quote_tokens) + 2, len(source_tokens))
    last_start = max(1, len(source_tokens) - window + 1)
    best_score = 0.0
    best_window_index = 0
    for start in range(0, last_start):
        window_set = set(source_tokens[start : start + window])
        overlap = len(quote_set & window_set)
        score = overlap / len(quote_set)
        if score > best_score:
            best_score = score
            best_window_index = start

    if best_score == 0.0:
        return 0.0, None

    matched_span = _approximate_span(source_original, source_norm, best_window_index, window)
    return best_score, matched_span


def _approximate_span(
    source_original: str,
    source_norm: str,
    token_start: int,
    token_count: int,
) -> str | None:
    norm_tokens = source_norm.split()
    if not norm_tokens:
        return None
    end_index = min(token_start + token_count, len(norm_tokens))
    target = " ".join(norm_tokens[token_start:end_index])
    if not target:
        return None
    needle_first = norm_tokens[token_start]
    cursor = 0
    skipped = 0
    while skipped < token_start:
        position = _find_token(source_original.lower(), norm_tokens[skipped], cursor)
        if position == -1:
            return target
        cursor = position + len(norm_tokens[skipped])
        skipped += 1
    start_pos = _find_token(source_original.lower(), needle_first, cursor)
    if start_pos == -1:
        return target
    last_token = norm_tokens[end_index - 1]
    end_pos = _find_token(source_original.lower(), last_token, start_pos)
    if end_pos == -1:
        return target
    return source_original[start_pos : end_pos + len(last_token)].strip()


def _find_token(haystack: str, needle: str, start: int) -> int:
    if not needle:
        return -1
    return haystack.find(needle, start)
