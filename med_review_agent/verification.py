from __future__ import annotations

from .models import Article, CitationCheck


REQUIRED_FIELDS = ("pmid", "title", "journal", "year")


def check_citation(article: Article) -> CitationCheck:
    missing_fields = tuple(
        field_name
        for field_name in REQUIRED_FIELDS
        if not getattr(article, field_name)
    )
    return CitationCheck(
        pmid=article.pmid,
        verified=not missing_fields,
        missing_fields=missing_fields,
        reference_url=article.reference_url,
        doi_url=f"https://doi.org/{article.doi}" if article.doi else None,
    )


def check_citations(articles: list[Article]) -> list[CitationCheck]:
    return [check_citation(article) for article in articles]
