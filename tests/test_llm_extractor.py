from __future__ import annotations

import json
from pathlib import Path

import pytest

from med_review_agent.controversy import build_controversy_summary
from med_review_agent.evidence import assess_articles
from med_review_agent.llm_extractor import (
    DeepSeekAuthError,
    DeepSeekClient,
    DeepSeekTransientError,
    LLMDirectionExtractor,
    build_extractor,
)
from med_review_agent.models import Article, ConclusionDirection
from med_review_agent.report import render_markdown, build_review_report
from med_review_agent.verification import check_citations


class FakeChatClient:
    def __init__(self, payload: object) -> None:
        self.payload = payload
        self.calls: list[tuple[list[dict], str]] = []

    def chat_json(self, messages: list[dict], cache_key: str) -> object:
        self.calls.append((messages, cache_key))
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


class CountingChatClient(FakeChatClient):
    def chat_json(self, messages: list[dict], cache_key: str) -> object:
        result = super().chat_json(messages, cache_key)
        return result


def _article(abstract: str = "Exercise improved pain in older adults.") -> Article:
    return Article(
        pmid="P1",
        title="Exercise therapy for knee osteoarthritis",
        abstract=abstract,
    )


def test_extracts_direction_pico_and_quote() -> None:
    client = FakeChatClient(
        {
            "direction": "supportive",
            "confidence": 0.86,
            "supporting_quote": "Exercise improved pain in older adults.",
            "effect_summary": "Pain reduced by 25% over 12 weeks.",
            "pico": {
                "population": "Adults with knee OA",
                "intervention": "Supervised exercise",
                "comparator": "Usual care",
                "outcome": "WOMAC pain",
            },
            "reason": "Abstract reports clear pain reduction with intervention.",
        }
    )
    extractor = LLMDirectionExtractor(client=client)

    extraction = extractor.extract(_article())

    assert extraction.direction == ConclusionDirection.SUPPORTIVE
    assert extraction.confidence == pytest.approx(0.86)
    assert extraction.supporting_quote == "Exercise improved pain in older adults."
    assert extraction.effect_summary == "Pain reduced by 25% over 12 weeks."
    assert extraction.pico is not None
    assert extraction.pico.intervention == "Supervised exercise"
    assert extraction.pico.outcome == "WOMAC pain"
    assert extraction.extractor.startswith("llm")


def test_low_confidence_is_demoted_to_unclear() -> None:
    client = FakeChatClient(
        {
            "direction": "supportive",
            "confidence": 0.2,
            "supporting_quote": "",
            "effect_summary": "",
            "pico": {},
            "reason": "Weak signal in abstract.",
        }
    )
    extractor = LLMDirectionExtractor(client=client)

    extraction = extractor.extract(_article())

    assert extraction.direction == ConclusionDirection.UNCLEAR
    assert extraction.confidence == pytest.approx(0.2)
    assert "Low LLM confidence" in extraction.reason
    assert "supportive" in extraction.reason


def test_missing_abstract_skips_llm_call() -> None:
    client = FakeChatClient({"direction": "supportive", "confidence": 0.9})
    extractor = LLMDirectionExtractor(client=client)

    extraction = extractor.extract(Article(pmid="P1", title="title only"))

    assert extraction.direction == ConclusionDirection.UNCLEAR
    assert client.calls == []


def test_malformed_payload_falls_back_to_unclear() -> None:
    client = FakeChatClient(None)
    extractor = LLMDirectionExtractor(client=client)

    extraction = extractor.extract(_article())

    assert extraction.direction == ConclusionDirection.UNCLEAR
    assert "non-JSON" in extraction.reason or "empty" in extraction.reason


def test_transient_error_is_swallowed_into_unclear() -> None:
    client = FakeChatClient(DeepSeekTransientError("network down"))
    extractor = LLMDirectionExtractor(client=client)

    extraction = extractor.extract(_article())

    assert extraction.direction == ConclusionDirection.UNCLEAR
    assert "LLM call failed" in extraction.reason


def test_auth_error_propagates() -> None:
    client = FakeChatClient(DeepSeekAuthError("bad key"))
    extractor = LLMDirectionExtractor(client=client)

    with pytest.raises(DeepSeekAuthError):
        extractor.extract(_article())


def test_unknown_direction_label_becomes_unclear() -> None:
    client = FakeChatClient(
        {"direction": "maybe", "confidence": 0.9, "pico": {}, "reason": "ambiguous"}
    )
    extractor = LLMDirectionExtractor(client=client)

    extraction = extractor.extract(_article())

    assert extraction.direction == ConclusionDirection.UNCLEAR


def test_build_controversy_summary_surfaces_extraction_on_item() -> None:
    client = FakeChatClient(
        {
            "direction": "contrary",
            "confidence": 0.8,
            "supporting_quote": "The trial found no significant difference.",
            "effect_summary": "No effect on primary outcome.",
            "pico": {"intervention": "Exercise", "outcome": "Pain"},
            "reason": "Primary endpoint not met.",
        }
    )
    extractor = LLMDirectionExtractor(client=client)
    articles = [_article("The trial found no significant difference in pain.")]

    summary = build_controversy_summary(
        articles=articles,
        evidence_assessments=assess_articles(articles),
        extractor=extractor,
    )

    assert len(summary.contrary) == 1
    item = summary.contrary[0]
    assert item.extraction is not None
    assert item.extraction.supporting_quote == "The trial found no significant difference."
    assert item.extraction.pico is not None
    assert item.extraction.pico.intervention == "Exercise"


def test_report_renders_pico_and_quote_when_present() -> None:
    client = FakeChatClient(
        {
            "direction": "supportive",
            "confidence": 0.9,
            "supporting_quote": "Exercise improved pain.",
            "effect_summary": "Clear pain reduction.",
            "pico": {"intervention": "Exercise", "outcome": "Pain"},
            "reason": "Improvement reported.",
        }
    )
    extractor = LLMDirectionExtractor(client=client)
    articles = [_article()]
    evidence = assess_articles(articles)
    summary = build_controversy_summary(articles, evidence, extractor=extractor)
    report = build_review_report(
        query="exercise pain",
        articles=articles,
        citation_checks=check_citations(articles),
        evidence_assessments=evidence,
        controversy_summary=summary,
    )

    markdown = render_markdown(report)

    assert "Quote (verified: exact match): \"Exercise improved pain.\"" in markdown
    assert "Effect: Clear pain reduction." in markdown
    assert "PICO: I: Exercise; O: Pain" in markdown
    assert "Confidence: 0.90" in markdown


def test_build_extractor_rule_works_without_key() -> None:
    extractor = build_extractor("rule")
    assert extractor.name == "rule_based"


def test_build_extractor_llm_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(DeepSeekAuthError):
        build_extractor("llm")


def test_build_extractor_llm_uses_env_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEEPSEEK_API_KEY", "dummy-key")
    extractor = build_extractor("llm")
    assert extractor.name.startswith("llm_")


def test_deepseek_client_uses_cache_dir(tmp_path: Path) -> None:
    client = DeepSeekClient(api_key="x", cache_dir=tmp_path)
    cached_payload = {"direction": "supportive", "confidence": 0.7}
    cache_file = tmp_path / "hit.json"
    cache_file.write_text(json.dumps({"data": cached_payload}), encoding="utf-8")

    result = client.chat_json([{"role": "user", "content": "ignored"}], cache_key="hit")

    assert result == cached_payload
