from __future__ import annotations

from collections import Counter
from datetime import datetime

from .grounding import GroundingResult, GroundingStatus
from .models import (
    Article,
    CitationCheck,
    ConclusionDirection,
    ControversyItem,
    ControversySummary,
    EvidenceAssessment,
    EvidenceLevel,
    ReviewReport,
)
from .models import SearchAttempt


def build_review_report(
    query: str,
    articles: list[Article],
    citation_checks: list[CitationCheck],
    evidence_assessments: list[EvidenceAssessment],
    search_attempts: list[SearchAttempt] | None = None,
    controversy_summary: ControversySummary | None = None,
) -> ReviewReport:
    return ReviewReport(
        query=query,
        articles=tuple(articles),
        citation_checks=tuple(citation_checks),
        evidence_assessments=tuple(evidence_assessments),
        search_attempts=tuple(search_attempts or []),
        controversy_summary=controversy_summary,
    )


def render_markdown(report: ReviewReport) -> str:
    citation_by_pmid = {item.pmid: item for item in report.citation_checks}
    evidence_by_pmid = {item.pmid: item for item in report.evidence_assessments}
    evidence_counts = Counter(item.level for item in report.evidence_assessments)
    verified_count = sum(1 for item in report.citation_checks if item.verified)

    lines = [
        "# Medical Literature Review",
        "",
        f"**Query:** {report.query}",
        f"**Generated At:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**Articles Retrieved:** {len(report.articles)}",
        "",
        "> This report is for literature review support only and does not provide diagnosis or treatment advice.",
        "",
        "## Summary",
        "",
        _render_summary(report.articles, evidence_counts, verified_count),
        "",
        "## Evidence Snapshot",
        "",
        f"- High evidence: {evidence_counts[EvidenceLevel.HIGH]}",
        f"- Medium evidence: {evidence_counts[EvidenceLevel.MEDIUM]}",
        f"- Low evidence: {evidence_counts[EvidenceLevel.LOW]}",
        f"- Unknown evidence: {evidence_counts[EvidenceLevel.UNKNOWN]}",
        f"- Citations with required metadata: {verified_count}/{len(report.citation_checks)}",
        "",
        "## Search Trace",
        "",
        *_render_search_trace(report.search_attempts),
        "",
        "## Controversy Snapshot",
        "",
        *_render_controversy(report.controversy_summary),
        "",
        "## Retrieved Literature",
        "",
    ]

    for index, article in enumerate(report.articles, start=1):
        citation = citation_by_pmid.get(article.pmid)
        evidence = evidence_by_pmid.get(article.pmid)
        lines.extend(_render_article(index, article, citation, evidence))

    return "\n".join(lines).rstrip() + "\n"


def _render_summary(
    articles: tuple[Article, ...],
    evidence_counts: Counter[EvidenceLevel],
    verified_count: int,
) -> str:
    if not articles:
        return "No PubMed articles were retrieved for this query."

    strongest = "unknown"
    for level in (EvidenceLevel.HIGH, EvidenceLevel.MEDIUM, EvidenceLevel.LOW):
        if evidence_counts[level]:
            strongest = level.value
            break

    return (
        f"The search retrieved {len(articles)} PubMed articles. "
        f"{verified_count} articles include the required citation metadata "
        f"(PMID, title, journal, and year). The strongest detected evidence level "
        f"in this initial rule-based assessment is **{strongest}**."
    )


def _render_article(
    index: int,
    article: Article,
    citation: CitationCheck | None,
    evidence: EvidenceAssessment | None,
) -> list[str]:
    verified = "unknown"
    missing = ""
    if citation:
        verified = "yes" if citation.verified else "no"
        if citation.missing_fields:
            missing = f" Missing: {', '.join(citation.missing_fields)}."

    evidence_label = evidence.level.value if evidence else "unknown"
    study_type = evidence.study_type if evidence else "unknown"

    lines = [
        f"### {index}. {article.title}",
        "",
        f"- Source: {article.source}",
        f"- Reference ID: [{article.pmid}]({article.reference_url})",
        f"- Journal: {article.journal or 'unknown'}",
        f"- Year: {article.year or 'unknown'}",
        f"- DOI: {article.doi or 'not found'}",
        f"- Citation metadata verified: {verified}.{missing}",
        f"- Verification level: {citation.verification_level if citation else 'unknown'}",
        f"- Cross-source status: {citation.cross_source_status.value if citation else 'unknown'}",
        f"- Evidence level: {evidence_label}",
        f"- Study type: {study_type}",
    ]

    if citation and citation.doi_url:
        lines.append(f"- DOI URL: {citation.doi_url}")
    if citation and citation.cross_source_url:
        lines.append(f"- Cross-source URL: {citation.cross_source_url}")
    if citation and citation.cross_source_reason:
        lines.append(f"- Cross-source note: {citation.cross_source_reason}")

    if article.publication_types:
        lines.append(f"- PubMed publication types: {', '.join(article.publication_types)}")

    if article.abstract:
        lines.extend(["", "**Abstract excerpt**", "", _truncate(article.abstract, 900)])

    lines.append("")
    return lines


def _truncate(text: str, limit: int) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 3].rstrip() + "..."


def _render_search_trace(search_attempts: tuple[SearchAttempt, ...]) -> list[str]:
    if not search_attempts:
        return ["- No search trace recorded."]

    lines = []
    for attempt in search_attempts:
        used = "used" if attempt.used else "not used"
        note = f", {attempt.note}" if attempt.note else ""
        lines.append(
            f"- {attempt.source}: `{attempt.query}` -> {attempt.result_count} results ({used}{note})"
        )
    return lines


def _render_controversy(summary: ControversySummary | None) -> list[str]:
    if summary is None:
        return ["- No controversy analysis recorded."]

    lines = [
        f"- Supportive evidence: {len(summary.supportive)}",
        f"- Contrary evidence: {len(summary.contrary)}",
        f"- Unclear evidence: {len(summary.unclear)}",
        f"- Source mix: {_render_source_mix(summary.source_counts)}",
        "",
        "### Supportive",
        "",
        *_render_controversy_items(summary.supportive),
        "",
        "### Contrary",
        "",
        *_render_controversy_items(summary.contrary),
        "",
        "### Unclear",
        "",
        *_render_controversy_items(summary.unclear),
    ]
    return lines


def _render_controversy_items(items: tuple[ControversyItem, ...]) -> list[str]:
    if not items:
        return ["- None detected."]
    lines: list[str] = []
    for item in items[:5]:
        header = (
            f"- [{item.evidence_level.value}] {item.title} "
            f"({item.source}; {item.pmid}) - {item.reason}"
        )
        lines.append(header)
        extraction = item.extraction
        if extraction is None:
            continue
        if extraction.confidence is not None:
            lines.append(f"    - Confidence: {extraction.confidence:.2f}")
        if extraction.effect_summary:
            lines.append(f"    - Effect: {extraction.effect_summary}")
        if extraction.supporting_quote:
            quote_label = _grounding_label(extraction.grounding)
            lines.append(f"    - Quote{quote_label}: \"{extraction.supporting_quote}\"")
        pico = extraction.pico
        if pico is not None:
            parts = []
            if pico.population:
                parts.append(f"P: {pico.population}")
            if pico.intervention:
                parts.append(f"I: {pico.intervention}")
            if pico.comparator:
                parts.append(f"C: {pico.comparator}")
            if pico.outcome:
                parts.append(f"O: {pico.outcome}")
            if parts:
                lines.append(f"    - PICO: {'; '.join(parts)}")
    return lines


def _render_source_mix(source_counts: dict[str, int]) -> str:
    if not source_counts:
        return "none"
    return ", ".join(f"{source}: {count}" for source, count in sorted(source_counts.items()))


def _grounding_label(grounding: GroundingResult | None) -> str:
    if grounding is None or grounding.status == GroundingStatus.NOT_APPLICABLE:
        return ""
    if grounding.status == GroundingStatus.EXACT:
        return " (verified: exact match)"
    if grounding.status == GroundingStatus.FUZZY:
        return f" (verified: fuzzy match, score {grounding.score:.2f})"
    if grounding.status == GroundingStatus.HALLUCINATED:
        return f" (**UNGROUNDED** — score {grounding.score:.2f}, possible hallucination)"
    return ""
