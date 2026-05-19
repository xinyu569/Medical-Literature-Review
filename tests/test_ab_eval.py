from __future__ import annotations

from med_review_agent.ab_eval import (
    ABResult,
    ABTask,
    ModeMetrics,
    ModeRuntime,
    TrackingLLMClient,
    render_ab_markdown,
    run_agent_mode,
    run_baseline_mode,
)
from med_review_agent.agent import Action, ActionType
from med_review_agent.grounding import GroundingResult, GroundingStatus
from med_review_agent.models import (
    Article,
    ConclusionDirection,
    Extraction,
    SearchAttempt,
)
from med_review_agent.semantic_scholar import SemanticScholarPaper


class FakePubMed:
    def __init__(self, articles_by_query: dict[str, list[Article]]) -> None:
        self.articles_by_query = articles_by_query

    def search_articles(self, query: str, max_results: int) -> list[Article]:
        return list(self.articles_by_query.get(query, []))

    def search_articles_with_fallback(
        self, query: str, max_results: int, min_results: int
    ) -> tuple[list[Article], list[SearchAttempt]]:
        articles = self.search_articles(query, max_results)
        return articles, [
            SearchAttempt(
                source="PubMed", query=query, result_count=len(articles), used=True, note="initial"
            )
        ]


class FakeS2:
    def __init__(self, by_pmid: dict[str, SemanticScholarPaper]) -> None:
        self.by_pmid = by_pmid

    def search(self, query: str, limit: int):
        return []

    def find_by_pmid(self, pmid: str):
        return self.by_pmid.get(pmid)


class FakeExtractor:
    name = "fake"

    def __init__(self, by_pmid: dict[str, Extraction] | None = None, default_unclear: bool = True) -> None:
        self.by_pmid = by_pmid or {}
        self.default_unclear = default_unclear

    def extract(self, article: Article) -> Extraction:
        if article.pmid in self.by_pmid:
            return self.by_pmid[article.pmid]
        if not (article.abstract or "").strip():
            return Extraction(
                direction=ConclusionDirection.UNCLEAR,
                reason="No abstract",
                extractor=self.name,
                confidence=0.0,
            )
        return Extraction(
            direction=ConclusionDirection.SUPPORTIVE,
            reason="fake supportive",
            extractor=self.name,
            confidence=0.8,
            supporting_quote=article.abstract,
            grounding=GroundingResult(status=GroundingStatus.EXACT, score=1.0),
        )


class ScriptedDecider:
    def __init__(self, actions: list[Action]) -> None:
        self.actions = list(actions)

    def decide(self, observation: str, history, iterations_left: int) -> Action:
        if not self.actions:
            return Action(type=ActionType.STOP, args={}, reason="script exhausted")
        return self.actions.pop(0)


def _article(pmid: str, abstract: str = "Some abstract text.") -> Article:
    return Article(pmid=pmid, title=f"Title {pmid}", abstract=abstract)


def test_baseline_mode_does_not_invoke_agent_loop() -> None:
    pubmed = FakePubMed({"q": [_article("P1"), _article("P2", abstract="")]})
    extractor = FakeExtractor()

    metrics = run_baseline_mode(
        query="q",
        pubmed=pubmed,
        extractor=extractor,
        max_results=10,
        min_results=2,
    )

    assert metrics.mode == "baseline"
    assert metrics.article_count == 2
    assert metrics.iterations == 0
    assert metrics.actions == ()
    assert metrics.abstract_missing_count == 1
    assert metrics.unclear_count == 1


def test_agent_mode_can_reduce_unclear_via_fetch_full_abstract() -> None:
    pubmed = FakePubMed({"q": [_article("P1", abstract=""), _article("P2", abstract="Has abstract.")]})
    s2 = FakeS2(
        by_pmid={
            "P1": SemanticScholarPaper(
                title="Title P1",
                year=2024,
                doi=None,
                url=None,
                paper_id="s2p1",
                abstract="Now this article has an abstract from S2.",
            )
        }
    )
    extractor = FakeExtractor()
    decider = ScriptedDecider(
        [
            Action(
                type=ActionType.FETCH_FULL_ABSTRACT,
                args={"pmid": "P1"},
                reason="missing abstract",
            ),
            Action(type=ActionType.STOP, args={}, reason="done"),
        ]
    )

    baseline = run_baseline_mode(
        query="q",
        pubmed=pubmed,
        extractor=extractor,
        max_results=10,
        min_results=2,
    )
    agent = run_agent_mode(
        query="q",
        pubmed=pubmed,
        s2=s2,
        extractor=extractor,
        decider=decider,
        max_iterations=3,
        max_results=10,
        min_results=2,
    )

    assert baseline.unclear_count == 1
    assert agent.unclear_count == 0
    assert agent.abstract_missing_count == 0
    assert agent.iterations == 2
    assert len(agent.actions) == 2


def test_render_includes_summary_and_per_task_sections() -> None:
    task = ABTask(task_id="t1", query="q", expected_controversy=False, notes="negative control")
    baseline = ModeMetrics(
        mode="baseline",
        article_count=10,
        supportive_count=4,
        contrary_count=0,
        unclear_count=6,
        abstract_missing_count=3,
        grounding_counts={},
        controversy_detected=False,
        high_confidence_grounded_count=3,
        verified_or_likely_count=2,
        iterations=0,
        actions=(),
        stop_reason="single-shot",
        runtime=ModeRuntime(
            wall_seconds=1.0,
            extractor_calls=10,
            estimated_cost_rmb=0.03,
        ),
    )
    agent = ModeMetrics(
        mode="agent",
        article_count=10,
        supportive_count=6,
        contrary_count=0,
        unclear_count=4,
        abstract_missing_count=1,
        grounding_counts={},
        controversy_detected=False,
        high_confidence_grounded_count=5,
        verified_or_likely_count=4,
        iterations=3,
        actions=(
            Action(type=ActionType.FETCH_FULL_ABSTRACT, args={"pmid": "X"}, reason="fill missing"),
            Action(type=ActionType.STOP, args={}, reason="enough evidence"),
        ),
        stop_reason="enough evidence",
        runtime=ModeRuntime(
            wall_seconds=2.5,
            extractor_calls=12,
            decider_calls=3,
            estimated_cost_rmb=0.045,
        ),
    )
    result = ABResult(task=task, baseline=baseline, agent=agent)

    markdown = render_ab_markdown([result])

    assert "# Agent vs Baseline Comparison" in markdown
    assert "Tasks where agent reduced unclear: 1/1" in markdown
    assert "## Cost and latency summary" in markdown
    assert "| Agent - baseline | +1.5s | +2 | +3 | +0.015 RMB |" in markdown
    assert "Incremental estimated cost per added HCG article: +0.007 RMB" in markdown
    assert "t1" in markdown
    assert "fill missing" in markdown


def test_unclear_delta_is_negative_when_agent_helps() -> None:
    task = ABTask(task_id="t1", query="q", expected_controversy=False)
    baseline = ModeMetrics(
        mode="baseline", article_count=10, supportive_count=4, contrary_count=0,
        unclear_count=6, abstract_missing_count=3, grounding_counts={},
        controversy_detected=False, high_confidence_grounded_count=3,
        verified_or_likely_count=2, iterations=0, actions=(), stop_reason="single-shot",
    )
    agent = ModeMetrics(
        mode="agent", article_count=10, supportive_count=6, contrary_count=0,
        unclear_count=4, abstract_missing_count=1, grounding_counts={},
        controversy_detected=False, high_confidence_grounded_count=5,
        verified_or_likely_count=4, iterations=3, actions=(), stop_reason="done",
    )
    result = ABResult(task=task, baseline=baseline, agent=agent)

    assert result.unclear_delta == -2
    assert result.abstract_missing_delta == -2


def test_tracking_llm_client_counts_calls_and_latency() -> None:
    class InnerClient:
        def chat_json(self, messages, cache_key):
            return {"ok": True}

    tracker = TrackingLLMClient(InnerClient(), label="test")

    assert tracker.chat_json([], cache_key="a") == {"ok": True}
    assert tracker.chat_json([], cache_key="b") == {"ok": True}

    snapshot = tracker.snapshot()
    assert snapshot.calls == 2
    assert snapshot.latency_seconds >= 0.0
