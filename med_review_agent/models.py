from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .grounding import GroundingResult


class EvidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class CrossSourceStatus(str, Enum):
    VERIFIED = "verified"
    LIKELY_VERIFIED = "likely_verified"
    UNVERIFIED = "unverified"
    NOT_CHECKED = "not_checked"


class ConclusionDirection(str, Enum):
    SUPPORTIVE = "supportive"
    CONTRARY = "contrary"
    UNCLEAR = "unclear"


@dataclass(frozen=True)
class SearchAttempt:
    source: str
    query: str
    result_count: int
    used: bool
    note: str | None = None


@dataclass(frozen=True)
class Article:
    pmid: str
    title: str
    journal: str | None = None
    year: str | None = None
    doi: str | None = None
    abstract: str | None = None
    publication_types: tuple[str, ...] = field(default_factory=tuple)
    source: str = "PubMed"
    source_url: str | None = None

    @property
    def pubmed_url(self) -> str:
        return f"https://pubmed.ncbi.nlm.nih.gov/{self.pmid}/"

    @property
    def reference_url(self) -> str:
        return self.source_url or self.pubmed_url


@dataclass(frozen=True)
class CitationCheck:
    pmid: str
    verified: bool
    missing_fields: tuple[str, ...]
    source: str = "PubMed"
    reference_url: str | None = None
    doi_url: str | None = None
    cross_source_status: CrossSourceStatus = CrossSourceStatus.NOT_CHECKED
    cross_source: str | None = None
    cross_source_url: str | None = None
    cross_source_reason: str | None = None

    @property
    def verification_level(self) -> str:
        if self.cross_source_status != CrossSourceStatus.NOT_CHECKED:
            return self.cross_source_status.value
        if not self.verified:
            return "incomplete_metadata"
        if self.doi_url:
            return "pmid_and_doi_resolved"
        return "pmid_resolved"


@dataclass(frozen=True)
class EvidenceAssessment:
    pmid: str
    level: EvidenceLevel
    study_type: str
    reason: str


@dataclass(frozen=True)
class PICO:
    population: str | None = None
    intervention: str | None = None
    comparator: str | None = None
    outcome: str | None = None


@dataclass(frozen=True)
class Extraction:
    direction: ConclusionDirection
    reason: str
    extractor: str
    confidence: float | None = None
    supporting_quote: str | None = None
    effect_summary: str | None = None
    pico: PICO | None = None
    grounding: GroundingResult | None = None


@dataclass(frozen=True)
class ControversyItem:
    pmid: str
    title: str
    source: str
    direction: ConclusionDirection
    evidence_level: EvidenceLevel
    reason: str
    extraction: Extraction | None = None


@dataclass(frozen=True)
class ControversySummary:
    supportive: tuple[ControversyItem, ...]
    contrary: tuple[ControversyItem, ...]
    unclear: tuple[ControversyItem, ...]
    source_counts: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class ReviewReport:
    query: str
    articles: tuple[Article, ...]
    citation_checks: tuple[CitationCheck, ...]
    evidence_assessments: tuple[EvidenceAssessment, ...]
    search_attempts: tuple[SearchAttempt, ...] = field(default_factory=tuple)
    controversy_summary: ControversySummary | None = None
