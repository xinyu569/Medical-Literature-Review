from pathlib import Path

from med_review_agent.gold_eval import (
    GoldTask,
    evaluate_task,
    parse_articles_from_report,
    render_gold_eval_markdown,
)
from med_review_agent.grounding import GroundingStatus
from med_review_agent.llm_extractor import LLMDirectionExtractor
from med_review_agent.models import Article


def test_evaluate_task_computes_direction_accuracy() -> None:
    task = GoldTask(
        task_id="example",
        query="example query",
        expected_controversy=True,
        supportive_pmids={"1"},
        contrary_pmids={"2"},
        unclear_pmids=set(),
    )
    articles = [
        Article(pmid="1", title="Intervention improves pain", abstract="It improved pain."),
        Article(pmid="2", title="Intervention safety trial", abstract="It did not improve pain."),
    ]

    result = evaluate_task(task, articles)

    assert result.predicted_controversy is True
    assert result.true_positive is True
    assert result.direction_accuracy == 1.0


def test_render_gold_eval_markdown_includes_summary() -> None:
    task = GoldTask(
        task_id="example",
        query="example query",
        expected_controversy=False,
        supportive_pmids=set(),
        contrary_pmids=set(),
        unclear_pmids=set(),
        notes="negative control",
    )
    result = evaluate_task(
        task,
        [Article(pmid="1", title="Intervention improves pain", abstract="It improved pain.")],
    )

    markdown = render_gold_eval_markdown([result])

    assert "# Gold Controversy Evaluation" in markdown
    assert "Controversy precision" in markdown
    assert "negative control" in markdown


class CannedChatClient:
    def __init__(self, payloads_by_pmid: dict) -> None:
        self.payloads_by_pmid = payloads_by_pmid

    def chat_json(self, messages: list[dict], cache_key: str) -> object:
        pmid = cache_key.split("-")[0]
        return self.payloads_by_pmid.get(pmid)


def test_gold_eval_collects_grounding_counts_from_llm_extractor() -> None:
    task = GoldTask(
        task_id="grounding_demo",
        query="exercise",
        expected_controversy=True,
        supportive_pmids={"G1"},
        contrary_pmids={"G2"},
        unclear_pmids=set(),
    )
    articles = [
        Article(pmid="G1", title="Exercise improves knee pain", abstract="Exercise reduced pain by 25 percent."),
        Article(pmid="G2", title="Exercise trial null result", abstract="The trial found no significant difference in pain."),
    ]
    canned = CannedChatClient(
        {
            "G1": {
                "direction": "supportive",
                "confidence": 0.9,
                "supporting_quote": "Exercise reduced pain by 25 percent.",
                "pico": {"intervention": "Exercise"},
                "reason": "Clear improvement.",
            },
            "G2": {
                "direction": "contrary",
                "confidence": 0.85,
                "supporting_quote": "Sustained five-year mortality reduction observed.",
                "pico": {"intervention": "Exercise"},
                "reason": "Long-term benefit reported.",
            },
        }
    )
    extractor = LLMDirectionExtractor(client=canned)

    result = evaluate_task(task=task, articles=articles, extractor=extractor)

    assert result.grounding_counts[GroundingStatus.EXACT] == 1
    assert result.grounding_counts[GroundingStatus.HALLUCINATED] == 1


def test_render_gold_eval_markdown_surfaces_grounding_section() -> None:
    task = GoldTask(
        task_id="grounding_demo",
        query="exercise",
        expected_controversy=True,
        supportive_pmids={"G1"},
        contrary_pmids={"G2"},
        unclear_pmids=set(),
    )
    articles = [
        Article(pmid="G1", title="Exercise improves knee pain", abstract="Exercise reduced pain by 25 percent."),
        Article(pmid="G2", title="Exercise trial null result", abstract="The trial found no significant difference in pain."),
    ]
    canned = CannedChatClient(
        {
            "G1": {
                "direction": "supportive",
                "confidence": 0.9,
                "supporting_quote": "Exercise reduced pain by 25 percent.",
                "reason": "Clear improvement.",
            },
            "G2": {
                "direction": "contrary",
                "confidence": 0.85,
                "supporting_quote": "Five year mortality reduction observed.",
                "reason": "Different study.",
            },
        }
    )
    extractor = LLMDirectionExtractor(client=canned)
    result = evaluate_task(task=task, articles=articles, extractor=extractor)

    markdown = render_gold_eval_markdown([result])

    assert "## Quote Grounding" in markdown
    assert "Hallucinated quote rate: 50%" in markdown
    assert "Exact quote rate: 50%" in markdown
    assert "Grounded quote rate (exact + fuzzy): 50%" in markdown
    assert "Grounding (exact/fuzzy/hall/none)" in markdown


def test_parse_articles_from_report_extracts_pmids(tmp_path: Path) -> None:
    report = tmp_path / "report.md"
    report.write_text(
        """# Report

### 1. Example Title

- Reference ID: [12345](https://pubmed.ncbi.nlm.nih.gov/12345/)

**Abstract excerpt**

The intervention improved outcomes.
""",
        encoding="utf-8",
    )

    articles = parse_articles_from_report(report)

    assert len(articles) == 1
    assert articles[0].pmid == "12345"
    assert articles[0].title == "1. Example Title"

