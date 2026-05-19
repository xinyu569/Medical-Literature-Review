from __future__ import annotations

import re
from dataclasses import replace
from difflib import SequenceMatcher

from .models import Article, CitationCheck, CrossSourceStatus
from .semantic_scholar import (
    SemanticScholarClient,
    SemanticScholarPaper,
    SemanticScholarRateLimitError,
    SemanticScholarTransientError,
)


TITLE_SIMILARITY_THRESHOLD = 0.85


def verify_with_semantic_scholar(
    articles: list[Article],
    citation_checks: list[CitationCheck],
    client: SemanticScholarClient | None = None,
) -> list[CitationCheck]:
    client = client or SemanticScholarClient()
    checks_by_pmid = {check.pmid: check for check in citation_checks}
    verified_checks: list[CitationCheck] = []

    for article in articles:
        check = checks_by_pmid[article.pmid]
        try:
            paper = client.find_by_doi(article.doi) if article.doi else client.find_by_title(article.title)
        except SemanticScholarRateLimitError:
            verified_checks.append(
                replace(
                    check,
                    cross_source_status=CrossSourceStatus.NOT_CHECKED,
                    cross_source="Semantic Scholar",
                    cross_source_reason="Semantic Scholar rate limit prevented cross-source verification.",
                )
            )
            continue
        except SemanticScholarTransientError:
            verified_checks.append(
                replace(
                    check,
                    cross_source_status=CrossSourceStatus.NOT_CHECKED,
                    cross_source="Semantic Scholar",
                    cross_source_reason="Semantic Scholar transient network error prevented cross-source verification.",
                )
            )
            continue
        verified_checks.append(apply_cross_source_check(article, check, paper))

    return verified_checks


def apply_cross_source_check(
    article: Article,
    citation_check: CitationCheck,
    paper: SemanticScholarPaper | None,
) -> CitationCheck:
    if paper is None:
        return replace(
            citation_check,
            cross_source_status=CrossSourceStatus.UNVERIFIED,
            cross_source="Semantic Scholar",
            cross_source_reason="Semantic Scholar did not return a matching paper.",
        )

    pubmed_doi = _normalize_doi(article.doi)
    s2_doi = _normalize_doi(paper.doi)
    pubmed_year = _normalize_year(article.year)
    title_similarity = _title_similarity(article.title, paper.title or "")
    title_matches = title_similarity >= TITLE_SIMILARITY_THRESHOLD
    year_matches = pubmed_year is not None and paper.year == pubmed_year

    if pubmed_doi and s2_doi and pubmed_doi != s2_doi:
        return replace(
            citation_check,
            cross_source_status=CrossSourceStatus.UNVERIFIED,
            cross_source="Semantic Scholar",
            cross_source_url=paper.url,
            cross_source_reason="DOI exists in both sources but does not match.",
        )

    if pubmed_doi and s2_doi and title_matches and year_matches:
        return replace(
            citation_check,
            cross_source_status=CrossSourceStatus.VERIFIED,
            cross_source="Semantic Scholar",
            cross_source_url=paper.url,
            cross_source_reason=(
                "DOI, publication year, and lightweight title similarity "
                f"({title_similarity:.2f}) match Semantic Scholar."
            ),
        )

    if pubmed_doi and s2_doi and title_matches:
        return replace(
            citation_check,
            cross_source_status=CrossSourceStatus.LIKELY_VERIFIED,
            cross_source="Semantic Scholar",
            cross_source_url=paper.url,
            cross_source_reason=(
                "DOI matches Semantic Scholar and title similarity "
                f"({title_similarity:.2f}) is above threshold, but year is not an exact match."
            ),
        )

    if not pubmed_doi and title_matches and year_matches:
        return replace(
            citation_check,
            cross_source_status=CrossSourceStatus.LIKELY_VERIFIED,
            cross_source="Semantic Scholar",
            cross_source_url=paper.url,
            cross_source_reason=(
                "Title similarity "
                f"({title_similarity:.2f}) and year match Semantic Scholar, but PubMed DOI is missing."
            ),
        )

    return replace(
        citation_check,
        cross_source_status=CrossSourceStatus.UNVERIFIED,
        cross_source="Semantic Scholar",
        cross_source_url=paper.url,
        cross_source_reason="Semantic Scholar metadata did not meet DOI/title/year consistency rules.",
    )


def _normalize_doi(doi: str | None) -> str | None:
    if not doi:
        return None
    value = doi.strip().lower()
    value = value.removeprefix("https://doi.org/")
    value = value.removeprefix("http://doi.org/")
    value = value.removeprefix("doi:")
    return value.strip() or None


def _normalize_year(year: str | None) -> int | None:
    if not year:
        return None
    match = re.search(r"\d{4}", year)
    return int(match.group(0)) if match else None


def _normalize_title(title: str) -> str:
    normalized = title.lower()
    replacements = {
        "α": " alpha ",
        "β": " beta ",
        "γ": " gamma ",
        "δ": " delta ",
        "–": "-",
        "—": "-",
    }
    for source, target in replacements.items():
        normalized = normalized.replace(source, target)
    normalized = normalized.replace("non-", "non ")
    normalized = normalized.replace("-", " ")
    return re.sub(r"[^a-z0-9]+", " ", normalized).strip()


def _title_similarity(left: str, right: str) -> float:
    left_normalized = _normalize_title(left)
    right_normalized = _normalize_title(right)
    edit_similarity = SequenceMatcher(None, left_normalized, right_normalized).ratio()
    return max(edit_similarity, _token_overlap(left_normalized, right_normalized))


def _token_overlap(left: str, right: str) -> float:
    left_tokens = set(left.split())
    right_tokens = set(right.split())
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)
