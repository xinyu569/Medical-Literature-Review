from __future__ import annotations

from .cross_source import _normalize_doi, _title_similarity
from .models import Article, SearchAttempt
from .semantic_scholar import (
    SemanticScholarClient,
    SemanticScholarRateLimitError,
    SemanticScholarTransientError,
)


TITLE_DEDUP_THRESHOLD = 0.88


def enrich_with_semantic_scholar(
    query: str,
    articles: list[Article],
    client: SemanticScholarClient,
    max_results: int = 5,
    min_results: int = 5,
) -> tuple[list[Article], list[SearchAttempt]]:
    if len(articles) >= min_results:
        return articles, []

    try:
        papers = client.search(query=query, limit=max_results)
    except (SemanticScholarRateLimitError, SemanticScholarTransientError) as exc:
        return articles, [
            SearchAttempt(
                source="Semantic Scholar",
                query=query,
                result_count=0,
                used=False,
                note=f"{type(exc).__name__} prevented multi-source enrichment",
            )
        ]

    s2_articles = [_paper_to_article(paper) for paper in papers if paper.title]
    fused = deduplicate_articles([*articles, *s2_articles])
    added = max(len(fused) - len(articles), 0)
    return fused, [
        SearchAttempt(
            source="Semantic Scholar",
            query=query,
            result_count=len(papers),
            used=added > 0,
            note=f"multi-source enrichment added {added} unique articles",
        )
    ]


def deduplicate_articles(articles: list[Article]) -> list[Article]:
    deduped: list[Article] = []
    for article in articles:
        if not _has_duplicate(article, deduped):
            deduped.append(article)
    return deduped


def _paper_to_article(paper: object) -> Article:
    paper_id = getattr(paper, "paper_id", None) or _fallback_s2_id(getattr(paper, "title", "") or "")
    year = getattr(paper, "year", None)
    return Article(
        pmid=f"S2:{paper_id}",
        title=getattr(paper, "title", None) or "Untitled",
        journal=getattr(paper, "venue", None),
        year=str(year) if year else None,
        doi=getattr(paper, "doi", None),
        abstract=getattr(paper, "abstract", None),
        publication_types=tuple(getattr(paper, "publication_types", ()) or ()),
        source="Semantic Scholar",
        source_url=getattr(paper, "url", None),
    )


def _has_duplicate(article: Article, existing_articles: list[Article]) -> bool:
    article_doi = _normalize_doi(article.doi)
    for existing in existing_articles:
        existing_doi = _normalize_doi(existing.doi)
        if article_doi and existing_doi and article_doi == existing_doi:
            return True
        if article.pmid == existing.pmid:
            return True
        if _title_similarity(article.title, existing.title) >= TITLE_DEDUP_THRESHOLD:
            return True
    return False


def _fallback_s2_id(title: str) -> str:
    normalized = "".join(char.lower() if char.isalnum() else "-" for char in title)
    return "-".join(part for part in normalized.split("-") if part)[:80] or "unknown"
