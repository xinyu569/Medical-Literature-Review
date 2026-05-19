from __future__ import annotations

from .models import Article, EvidenceAssessment, EvidenceLevel


HIGH_EVIDENCE_TERMS = {
    "randomized controlled trial",
    "controlled clinical trial",
    "systematic review",
    "meta-analysis",
}

MEDIUM_EVIDENCE_TERMS = {
    "clinical trial",
    "comparative study",
    "cohort studies",
    "observational study",
}

LOW_EVIDENCE_TERMS = {
    "case reports",
    "case report",
    "case-control studies",
    "letter",
    "editorial",
}


def assess_evidence(article: Article) -> EvidenceAssessment:
    publication_types = {item.strip().lower() for item in article.publication_types}

    high_match = publication_types & HIGH_EVIDENCE_TERMS
    if high_match:
        study_type = sorted(high_match)[0]
        return EvidenceAssessment(
            pmid=article.pmid,
            level=EvidenceLevel.HIGH,
            study_type=study_type,
            reason="PubMed publication type indicates high-level clinical evidence.",
        )

    medium_match = publication_types & MEDIUM_EVIDENCE_TERMS
    if medium_match:
        study_type = sorted(medium_match)[0]
        return EvidenceAssessment(
            pmid=article.pmid,
            level=EvidenceLevel.MEDIUM,
            study_type=study_type,
            reason="PubMed publication type indicates moderate clinical evidence.",
        )

    low_match = publication_types & LOW_EVIDENCE_TERMS
    if low_match:
        study_type = sorted(low_match)[0]
        return EvidenceAssessment(
            pmid=article.pmid,
            level=EvidenceLevel.LOW,
            study_type=study_type,
            reason="PubMed publication type indicates low-level or non-primary evidence.",
        )

    return EvidenceAssessment(
        pmid=article.pmid,
        level=EvidenceLevel.UNKNOWN,
        study_type=", ".join(article.publication_types) or "unknown",
        reason="No supported evidence-level mapping was found in PubMed publication types.",
    )


def assess_articles(articles: list[Article]) -> list[EvidenceAssessment]:
    return [assess_evidence(article) for article in articles]

