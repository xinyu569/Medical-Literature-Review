from __future__ import annotations

from collections import Counter
from typing import Protocol

from .models import (
    Article,
    ConclusionDirection,
    ControversyItem,
    ControversySummary,
    EvidenceAssessment,
    EvidenceLevel,
    Extraction,
)


DirectionExtraction = Extraction


class DirectionExtractor(Protocol):
    name: str

    def extract(self, article: Article) -> Extraction:
        pass


SUPPORTIVE_TERMS = (
    "effective",
    "efficacy",
    "improved",
    "improves",
    "improvement",
    "benefit",
    "beneficial",
    "reduced",
    "reduces",
    "reduction",
    "lower",
    "decreased",
    "associated with improved",
)

CONTRARY_TERMS = (
    "no significant",
    "not significant",
    "did not improve",
    "does not improve",
    "no improvement",
    "no effect",
    "ineffective",
    "failed to",
    "not associated",
    "increased risk",
)


class RuleBasedDirectionExtractor:
    name = "rule_based"

    def extract(self, article: Article) -> Extraction:
        text = f"{article.title} {article.abstract or ''}".lower()
        contrary_hits = [term for term in CONTRARY_TERMS if term in text]
        supportive_hits = [term for term in SUPPORTIVE_TERMS if term in text]

        if contrary_hits:
            return Extraction(
                direction=ConclusionDirection.CONTRARY,
                reason=f"Matched contrary phrase: {contrary_hits[0]}",
                extractor=self.name,
            )
        if supportive_hits:
            return Extraction(
                direction=ConclusionDirection.SUPPORTIVE,
                reason=f"Matched supportive phrase: {supportive_hits[0]}",
                extractor=self.name,
            )
        return Extraction(
            direction=ConclusionDirection.UNCLEAR,
            reason="No lightweight conclusion-direction phrase matched.",
            extractor=self.name,
        )


def build_controversy_summary(
    articles: list[Article],
    evidence_assessments: list[EvidenceAssessment],
    extractor: DirectionExtractor | None = None,
) -> ControversySummary:
    extractor = extractor or RuleBasedDirectionExtractor()
    evidence_by_pmid = {item.pmid: item for item in evidence_assessments}
    items = [
        _build_item(article, evidence_by_pmid.get(article.pmid), extractor)
        for article in articles
    ]
    source_counts = dict(Counter(article.source for article in articles))
    return ControversySummary(
        supportive=tuple(item for item in items if item.direction == ConclusionDirection.SUPPORTIVE),
        contrary=tuple(item for item in items if item.direction == ConclusionDirection.CONTRARY),
        unclear=tuple(item for item in items if item.direction == ConclusionDirection.UNCLEAR),
        source_counts=source_counts,
    )


def classify_direction(article: Article) -> tuple[ConclusionDirection, str]:
    extraction = RuleBasedDirectionExtractor().extract(article)
    return extraction.direction, extraction.reason


def _build_item(
    article: Article,
    evidence: EvidenceAssessment | None,
    extractor: DirectionExtractor,
) -> ControversyItem:
    extraction = extractor.extract(article)
    return ControversyItem(
        pmid=article.pmid,
        title=article.title,
        source=article.source,
        direction=extraction.direction,
        evidence_level=evidence.level if evidence else EvidenceLevel.UNKNOWN,
        reason=f"{extraction.reason} (extractor: {extraction.extractor})",
        extraction=extraction,
    )
