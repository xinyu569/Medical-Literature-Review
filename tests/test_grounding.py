from __future__ import annotations

import pytest

from med_review_agent.controversy import build_controversy_summary
from med_review_agent.evidence import assess_articles
from med_review_agent.grounding import GroundingStatus, ground_quote
from med_review_agent.llm_extractor import LLMDirectionExtractor
from med_review_agent.models import Article, ConclusionDirection
from med_review_agent.report import build_review_report, render_markdown
from med_review_agent.verification import check_citations


class FakeChatClient:
    def __init__(self, payload: object) -> None:
        self.payload = payload

    def chat_json(self, messages: list[dict], cache_key: str) -> object:
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


ABSTRACT = (
    "Background: We evaluated supervised exercise for knee osteoarthritis. "
    "Methods: 200 adults randomized. "
    "Results: Exercise significantly improved WOMAC pain scores by 25% over 12 weeks. "
    "Conclusions: Supervised exercise is effective for knee OA."
)


def test_exact_quote_matches() -> None:
    result = ground_quote(
        "Exercise significantly improved WOMAC pain scores by 25% over 12 weeks.",
        ABSTRACT,
    )
    assert result.status == GroundingStatus.EXACT
    assert result.score == 1.0


def test_quote_with_punctuation_and_case_differences_still_exact() -> None:
    result = ground_quote(
        "EXERCISE -- significantly improved WOMAC pain scores by 25%, over 12 weeks",
        ABSTRACT,
    )
    assert result.status == GroundingStatus.EXACT


def test_paraphrased_quote_is_fuzzy_when_overlap_high() -> None:
    result = ground_quote(
        "Exercise improved WOMAC pain by 25 percent over 12 weeks",
        ABSTRACT,
    )
    assert result.status in {GroundingStatus.EXACT, GroundingStatus.FUZZY}
    if result.status == GroundingStatus.FUZZY:
        assert result.score >= 0.85


def test_fabricated_quote_is_hallucinated() -> None:
    result = ground_quote(
        "The study found no benefit from the intervention at five-year follow-up.",
        ABSTRACT,
    )
    assert result.status == GroundingStatus.HALLUCINATED
    assert result.score < 0.85
    assert result.note is not None


def test_empty_quote_is_not_applicable() -> None:
    result = ground_quote("", ABSTRACT)
    assert result.status == GroundingStatus.NOT_APPLICABLE


def test_missing_source_is_not_applicable() -> None:
    result = ground_quote("some quote", None)
    assert result.status == GroundingStatus.NOT_APPLICABLE


def test_llm_extractor_attaches_exact_grounding() -> None:
    client = FakeChatClient(
        {
            "direction": "supportive",
            "confidence": 0.9,
            "supporting_quote": "Exercise significantly improved WOMAC pain scores by 25% over 12 weeks.",
            "effect_summary": "Pain reduction.",
            "pico": {"intervention": "Exercise"},
            "reason": "Clear improvement.",
        }
    )
    extractor = LLMDirectionExtractor(client=client)

    extraction = extractor.extract(
        Article(pmid="P1", title="Exercise for knee OA", abstract=ABSTRACT)
    )

    assert extraction.grounding is not None
    assert extraction.grounding.status == GroundingStatus.EXACT
    assert extraction.direction == ConclusionDirection.SUPPORTIVE
    assert extraction.confidence == pytest.approx(0.9)


def test_llm_extractor_flags_hallucinated_quote_and_halves_confidence() -> None:
    client = FakeChatClient(
        {
            "direction": "supportive",
            "confidence": 0.9,
            "supporting_quote": "Five year follow-up showed sustained cardiovascular benefit.",
            "effect_summary": "",
            "pico": {},
            "reason": "Long-term benefit reported.",
        }
    )
    extractor = LLMDirectionExtractor(client=client)

    extraction = extractor.extract(
        Article(pmid="P1", title="Exercise for knee OA", abstract=ABSTRACT)
    )

    assert extraction.grounding is not None
    assert extraction.grounding.status == GroundingStatus.HALLUCINATED
    assert extraction.confidence == pytest.approx(0.45)
    assert "UNGROUNDED QUOTE" in extraction.reason


def test_hallucinated_quote_combined_with_modest_confidence_demotes_direction() -> None:
    client = FakeChatClient(
        {
            "direction": "supportive",
            "confidence": 0.5,
            "supporting_quote": "Completely unrelated text not in the abstract at all.",
            "pico": {},
            "reason": "Reported effect.",
        }
    )
    extractor = LLMDirectionExtractor(client=client)

    extraction = extractor.extract(
        Article(pmid="P1", title="Exercise for knee OA", abstract=ABSTRACT)
    )

    assert extraction.grounding is not None
    assert extraction.grounding.status == GroundingStatus.HALLUCINATED
    assert extraction.direction == ConclusionDirection.UNCLEAR
    assert "Low LLM confidence" in extraction.reason


def test_report_marks_ungrounded_quote() -> None:
    client = FakeChatClient(
        {
            "direction": "supportive",
            "confidence": 0.9,
            "supporting_quote": "Five year follow-up showed sustained cardiovascular benefit.",
            "pico": {},
            "reason": "Long-term benefit reported.",
        }
    )
    extractor = LLMDirectionExtractor(client=client)
    article = Article(pmid="P1", title="Exercise for knee OA", abstract=ABSTRACT)
    articles = [article]
    evidence = assess_articles(articles)
    summary = build_controversy_summary(articles, evidence, extractor=extractor)
    report = build_review_report(
        query="exercise knee OA",
        articles=articles,
        citation_checks=check_citations(articles),
        evidence_assessments=evidence,
        controversy_summary=summary,
    )

    markdown = render_markdown(report)

    assert "**UNGROUNDED**" in markdown
    assert "possible hallucination" in markdown


def test_report_marks_exact_grounded_quote() -> None:
    client = FakeChatClient(
        {
            "direction": "supportive",
            "confidence": 0.9,
            "supporting_quote": "Exercise significantly improved WOMAC pain scores by 25% over 12 weeks.",
            "pico": {},
            "reason": "Clear improvement.",
        }
    )
    extractor = LLMDirectionExtractor(client=client)
    article = Article(pmid="P1", title="Exercise for knee OA", abstract=ABSTRACT)
    articles = [article]
    evidence = assess_articles(articles)
    summary = build_controversy_summary(articles, evidence, extractor=extractor)
    report = build_review_report(
        query="exercise knee OA",
        articles=articles,
        citation_checks=check_citations(articles),
        evidence_assessments=evidence,
        controversy_summary=summary,
    )

    markdown = render_markdown(report)

    assert "verified: exact match" in markdown
