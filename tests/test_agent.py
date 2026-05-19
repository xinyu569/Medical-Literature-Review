from __future__ import annotations

from med_review_agent.agent import (
    Action,
    ActionType,
    AgentState,
    FailureMode,
    LLMDecider,
    _parse_action,
    build_observation,
    build_report_from_state,
    diagnose_failure_mode,
    execute_action,
    get_candidate_actions,
    initialize_state,
    run_agent,
)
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
        self.calls: list[tuple[str, int]] = []

    def search_articles(self, query: str, max_results: int) -> list[Article]:
        self.calls.append((query, max_results))
        return list(self.articles_by_query.get(query, []))

    def search_articles_with_fallback(
        self,
        query: str,
        max_results: int,
        min_results: int,
    ) -> tuple[list[Article], list[SearchAttempt]]:
        articles = self.search_articles(query, max_results)
        attempt = SearchAttempt(
            source="PubMed",
            query=query,
            result_count=len(articles),
            used=True,
            note="initial query",
        )
        return articles, [attempt]


class FakeS2:
    def __init__(
        self,
        search_results: dict[str, list[SemanticScholarPaper]] | None = None,
        by_pmid: dict[str, SemanticScholarPaper] | None = None,
    ) -> None:
        self.search_results = search_results or {}
        self.by_pmid = by_pmid or {}
        self.search_calls: list[tuple[str, int]] = []
        self.pmid_calls: list[str] = []

    def search(self, query: str, limit: int) -> list[SemanticScholarPaper]:
        self.search_calls.append((query, limit))
        return list(self.search_results.get(query, []))

    def find_by_pmid(self, pmid: str) -> SemanticScholarPaper | None:
        self.pmid_calls.append(pmid)
        return self.by_pmid.get(pmid)


class FakeExtractor:
    name = "fake"

    def __init__(self, by_pmid: dict[str, Extraction] | None = None) -> None:
        self.by_pmid = by_pmid or {}
        self.calls: list[str] = []

    def extract(self, article: Article) -> Extraction:
        self.calls.append(article.pmid)
        return self.by_pmid.get(article.pmid) or Extraction(
            direction=ConclusionDirection.UNCLEAR,
            reason="no fixture",
            extractor=self.name,
        )


class ScriptedDecider:
    def __init__(self, actions: list[Action]) -> None:
        self.actions = list(actions)
        self.observations: list[str] = []

    def decide(self, observation: str, history: list[Action], iterations_left: int) -> Action:
        self.observations.append(observation)
        if not self.actions:
            return Action(type=ActionType.STOP, args={}, reason="script exhausted")
        return self.actions.pop(0)


def _article(pmid: str, abstract: str = "Exercise improved pain.") -> Article:
    return Article(pmid=pmid, title=f"Title {pmid}", abstract=abstract)


def _extraction(direction: ConclusionDirection, status: GroundingStatus | None = None) -> Extraction:
    grounding = None
    if status is not None:
        grounding = GroundingResult(status=status, score=1.0 if status == GroundingStatus.EXACT else 0.5)
    return Extraction(
        direction=direction,
        reason="fake",
        extractor="fake",
        confidence=0.8,
        supporting_quote="Exercise improved pain.",
        grounding=grounding,
    )


def _confident_extraction(direction: ConclusionDirection) -> Extraction:
    return Extraction(
        direction=direction,
        reason="confident",
        extractor="fake",
        confidence=0.9,
        supporting_quote="Increased risk observed.",
        grounding=GroundingResult(status=GroundingStatus.EXACT, score=1.0),
    )


def test_loop_terminates_on_stop() -> None:
    pubmed = FakePubMed({"q": [_article("P1")]})
    extractor = FakeExtractor({"P1": _extraction(ConclusionDirection.SUPPORTIVE, GroundingStatus.EXACT)})
    decider = ScriptedDecider([Action(type=ActionType.STOP, args={}, reason="enough evidence")])

    state = run_agent(
        query="q",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=None,
        max_iterations=3,
        verify_cross_source=False,
    )

    assert state.iteration == 1
    assert state.history[-1].type == ActionType.STOP


def test_loop_terminates_on_duplicate_action() -> None:
    pubmed = FakePubMed({"q": [_article("P1")], "q2": [_article("P2")]})
    extractor = FakeExtractor()
    duplicate = Action(type=ActionType.REWRITE_QUERY, args={"new_query": "q2"}, reason="try again")
    decider = ScriptedDecider([duplicate, duplicate])

    state = run_agent(
        query="q",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=None,
        max_iterations=3,
        verify_cross_source=False,
    )

    assert state.iteration == 1
    assert any("Duplicate" in note for note in state.notes)


def test_loop_respects_max_iterations() -> None:
    pubmed = FakePubMed({"q": [_article("P1")], "q2": [_article("P2")], "q3": [_article("P3")]})
    extractor = FakeExtractor()
    decider = ScriptedDecider(
        [
            Action(type=ActionType.REWRITE_QUERY, args={"new_query": "q2"}, reason="r1"),
            Action(type=ActionType.REWRITE_QUERY, args={"new_query": "q3"}, reason="r2"),
            Action(type=ActionType.REWRITE_QUERY, args={"new_query": "q4"}, reason="r3"),
        ]
    )

    state = run_agent(
        query="q",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=None,
        max_iterations=2,
        verify_cross_source=False,
    )

    assert state.iteration == 2


def test_fetch_full_abstract_fills_missing_abstract_and_reruns_extraction() -> None:
    article = _article("P1", abstract="")
    pubmed = FakePubMed({"q": [article]})
    s2 = FakeS2(
        by_pmid={
            "P1": SemanticScholarPaper(
                title="Title P1",
                year=2024,
                doi=None,
                url=None,
                paper_id="s2p1",
                abstract="Full abstract from S2.",
            )
        }
    )
    extractor = FakeExtractor(
        {"P1": _extraction(ConclusionDirection.SUPPORTIVE, GroundingStatus.EXACT)}
    )
    decider = ScriptedDecider(
        [
            Action(type=ActionType.FETCH_FULL_ABSTRACT, args={"pmid": "P1"}, reason="abstract missing"),
            Action(type=ActionType.STOP, args={}, reason="done"),
        ]
    )

    state = run_agent(
        query="q",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=s2,
        max_iterations=3,
        verify_cross_source=False,
    )

    assert s2.pmid_calls == ["P1"]
    assert state.articles[0].abstract == "Full abstract from S2."
    fetch_attempts = [a for a in state.search_attempts if a.source == "Agent: fetch_full_abstract"]
    assert len(fetch_attempts) == 1
    assert fetch_attempts[0].used is True


def test_search_s2_action_adds_new_articles() -> None:
    pubmed = FakePubMed({"q": [_article("P1")]})
    s2 = FakeS2(
        search_results={
            "supplement evidence": [
                SemanticScholarPaper(
                    title="New paper",
                    year=2024,
                    doi="10/x",
                    url="https://example",
                    paper_id="newp",
                    abstract="Different evidence here.",
                )
            ]
        }
    )
    extractor = FakeExtractor()
    decider = ScriptedDecider(
        [
            Action(
                type=ActionType.SEARCH_S2,
                args={"query": "supplement evidence"},
                reason="want broader sources",
            ),
            Action(type=ActionType.STOP, args={}, reason="done"),
        ]
    )

    state = run_agent(
        query="q",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=s2,
        max_iterations=3,
        verify_cross_source=False,
    )

    assert len(state.articles) == 2
    assert any(a.source == "Semantic Scholar" for a in state.articles)


def test_rewrite_query_action_adds_new_articles() -> None:
    pubmed = FakePubMed(
        {
            "q": [_article("P1")],
            "broader q": [_article("P1"), _article("P2")],
        }
    )
    extractor = FakeExtractor()
    decider = ScriptedDecider(
        [
            Action(
                type=ActionType.REWRITE_QUERY,
                args={"new_query": "broader q"},
                reason="too few results",
            ),
            Action(type=ActionType.STOP, args={}, reason="done"),
        ]
    )

    state = run_agent(
        query="q",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=None,
        max_iterations=3,
        verify_cross_source=False,
    )

    assert {a.pmid for a in state.articles} == {"P1", "P2"}


def test_observation_includes_key_signals() -> None:
    state = AgentState(
        query="my question",
        iteration=0,
        articles=[_article("P1"), _article("P2", abstract="")],
        extractions={
            "P1": _extraction(ConclusionDirection.SUPPORTIVE, GroundingStatus.EXACT),
            "P2": _extraction(ConclusionDirection.UNCLEAR, GroundingStatus.NOT_APPLICABLE),
        },
    )

    observation = build_observation(state, max_iterations=4)

    assert "my question" in observation
    assert "Retrieved: 2 articles" in observation
    assert "Articles missing abstract: 1" in observation
    assert "P2" in observation
    assert "Supportive: 1" in observation
    assert "Unclear: 1" in observation
    assert "Exact: 1" in observation
    assert "High-confidence grounded directional articles (HCG): 1" in observation
    assert "Iteration 1 of 4" in observation


def test_observation_includes_two_stage_diagnostic() -> None:
    state = AgentState(
        query="my question",
        iteration=0,
        articles=[_article("P1")],
        extractions={"P1": _extraction(ConclusionDirection.SUPPORTIVE, GroundingStatus.EXACT)},
    )
    diagnostic = diagnose_failure_mode(state)

    observation = build_observation(state, max_iterations=4, diagnostic=diagnostic)

    assert "Two-stage decider diagnostic:" in observation
    assert "Blocking: sparse_retrieval" in observation
    assert "Unresolved: (none)" in observation
    assert "Allowed actions: rewrite_query, search_s2, stop" in observation


def test_diagnose_failure_mode_prioritizes_missing_abstract() -> None:
    state = AgentState(
        query="old trial",
        articles=[_article("P1", abstract="")],
        extractions={"P1": _extraction(ConclusionDirection.UNCLEAR, GroundingStatus.NOT_APPLICABLE)},
    )

    diagnostic = diagnose_failure_mode(state)

    assert diagnostic.failure_mode == FailureMode.ABSTRACT_MISSING
    assert diagnostic.candidate_actions[0] == ActionType.FETCH_FULL_ABSTRACT


def test_diagnose_failure_mode_detects_contrary_underrepresented() -> None:
    articles = [_article(f"P{i}") for i in range(6)]
    state = AgentState(
        query="omega 3 cardiovascular benefit",
        articles=articles,
        extractions={
            article.pmid: _confident_extraction(ConclusionDirection.SUPPORTIVE)
            for article in articles
        },
    )

    diagnostic = diagnose_failure_mode(state)

    assert diagnostic.failure_mode == FailureMode.CONTRARY_UNDERREPRESENTED
    assert diagnostic.candidate_actions[0] == ActionType.CONTRARIAN_SEARCH
    assert ActionType.SEARCH_S2 in diagnostic.candidate_actions


def test_diagnose_failure_mode_detects_implicit_controversy() -> None:
    articles = [_article(f"P{i}") for i in range(6)]
    state = AgentState(
        query="mammography screening women age 40",
        articles=articles,
        extractions={
            article.pmid: _confident_extraction(ConclusionDirection.SUPPORTIVE)
            for article in articles
        },
    )

    diagnostic = diagnose_failure_mode(state)

    assert diagnostic.failure_mode == FailureMode.IMPLICIT_CONTROVERSY
    assert ActionType.SEARCH_S2 in diagnostic.candidate_actions
    assert ActionType.CONTRARIAN_SEARCH in diagnostic.candidate_actions


def test_priority_diagnostic_keeps_unresolved_implicit_controversy() -> None:
    articles = [_article(f"P{i}") for i in range(6)]
    articles[0] = _article("P0", abstract="")
    state = AgentState(
        query="mammography screening women age 40",
        articles=articles,
        extractions={
            article.pmid: _confident_extraction(ConclusionDirection.SUPPORTIVE)
            for article in articles
        },
    )
    state.extractions["P0"] = _extraction(
        ConclusionDirection.UNCLEAR,
        GroundingStatus.NOT_APPLICABLE,
    )

    diagnostic = diagnose_failure_mode(state)

    assert diagnostic.blocking == FailureMode.ABSTRACT_MISSING
    assert FailureMode.IMPLICIT_CONTROVERSY in diagnostic.unresolved
    assert ActionType.FETCH_FULL_ABSTRACT in diagnostic.candidate_actions
    assert ActionType.REWRITE_QUERY in diagnostic.candidate_actions
    assert ActionType.SEARCH_S2 in diagnostic.candidate_actions
    assert ActionType.CONTRARIAN_SEARCH in diagnostic.candidate_actions
    assert ActionType.STOP in diagnostic.candidate_actions


def test_get_candidate_actions_unions_blocking_and_unresolved_modes() -> None:
    actions = get_candidate_actions(
        FailureMode.ABSTRACT_MISSING,
        unresolved=(FailureMode.IMPLICIT_CONTROVERSY,),
    )

    assert actions == (
        ActionType.FETCH_FULL_ABSTRACT,
        ActionType.REWRITE_QUERY,
        ActionType.SEARCH_S2,
        ActionType.CONTRARIAN_SEARCH,
        ActionType.STOP,
    )


def test_observation_includes_recent_action_utility() -> None:
    state = AgentState(
        query="my question",
        iteration=1,
        articles=[_article("P1")],
        extractions={"P1": _extraction(ConclusionDirection.SUPPORTIVE, GroundingStatus.EXACT)},
        action_utilities=[],
    )
    from med_review_agent.agent import ActionUtility

    state.action_utilities.append(
        ActionUtility(
            summary="S2 returned 3 papers, 1 unique added",
            added_articles=1,
            added_hcg=1,
            added_contrary=0,
            added_unclear=0,
        )
    )

    observation = build_observation(state, max_iterations=4)

    assert "Recent action utility:" in observation
    assert "delta_articles=+1" in observation
    assert "delta_HCG=+1" in observation


def test_parse_action_handles_malformed_payload() -> None:
    assert _parse_action(None).type == ActionType.STOP
    assert _parse_action({"action": "invalid"}).type == ActionType.STOP
    assert _parse_action({"action": "stop"}).type == ActionType.STOP

    valid = _parse_action({"action": "rewrite_query", "args": {"new_query": "x"}, "reason": "r"})
    assert valid.type == ActionType.REWRITE_QUERY
    assert valid.args == {"new_query": "x"}


def test_llm_decider_returns_stop_on_transient_error() -> None:
    from med_review_agent.llm_extractor import DeepSeekTransientError

    class BoomClient:
        def chat_json(self, messages, cache_key):
            raise DeepSeekTransientError("boom")

    decider = LLMDecider(client=BoomClient())
    action = decider.decide("obs", history=[], iterations_left=2)

    assert action.type == ActionType.STOP
    assert "Decider call failed" in action.reason


def test_build_report_from_state_renders_with_search_trace() -> None:
    pubmed = FakePubMed({"q": [_article("P1")]})
    extractor = FakeExtractor(
        {"P1": _extraction(ConclusionDirection.SUPPORTIVE, GroundingStatus.EXACT)}
    )
    decider = ScriptedDecider([Action(type=ActionType.STOP, args={}, reason="done")])

    state = run_agent(
        query="q",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=None,
        max_iterations=2,
        verify_cross_source=False,
    )

    report = build_report_from_state(state)
    assert report.query == "q"
    assert len(report.articles) == 1
    assert any(a.source.startswith("Agent: stop") for a in report.search_attempts)


class RateLimitedS2:
    def search(self, query: str, limit: int):
        from med_review_agent.semantic_scholar import SemanticScholarRateLimitError
        raise SemanticScholarRateLimitError("limited")

    def find_by_pmid(self, pmid: str):
        from med_review_agent.semantic_scholar import SemanticScholarRateLimitError
        raise SemanticScholarRateLimitError("limited")


def test_search_s2_rate_limit_is_recorded_not_raised() -> None:
    pubmed = FakePubMed({"q": [_article("P1")]})
    extractor = FakeExtractor()
    decider = ScriptedDecider(
        [
            Action(type=ActionType.SEARCH_S2, args={"query": "more"}, reason="want more"),
            Action(type=ActionType.STOP, args={}, reason="done"),
        ]
    )

    state = run_agent(
        query="q",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=RateLimitedS2(),
        max_iterations=3,
        verify_cross_source=False,
    )

    assert state.iteration == 2
    assert any("S2 unavailable" in outcome for outcome in state.action_outcomes)


def test_fetch_full_abstract_rate_limit_is_recorded_not_raised() -> None:
    pubmed = FakePubMed({"q": [_article("P1", abstract="")]})
    extractor = FakeExtractor()
    decider = ScriptedDecider(
        [
            Action(type=ActionType.FETCH_FULL_ABSTRACT, args={"pmid": "P1"}, reason="missing"),
            Action(type=ActionType.STOP, args={}, reason="done"),
        ]
    )

    state = run_agent(
        query="q",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=RateLimitedS2(),
        max_iterations=3,
        verify_cross_source=False,
    )

    assert state.iteration == 2
    assert any("S2 unavailable" in outcome for outcome in state.action_outcomes)


def test_contrarian_search_action_hits_pubmed_with_contrarian_query() -> None:
    initial_articles = [_article(f"P{i}") for i in range(5)]
    pubmed = FakePubMed(
        {
            "omega 3 cardiovascular benefit": initial_articles,
            "omega 3 atrial fibrillation increased risk": [_article("CON1", abstract="Increased risk observed.")],
        }
    )
    extractor = FakeExtractor(
        {
            **{
                article.pmid: _confident_extraction(ConclusionDirection.SUPPORTIVE)
                for article in initial_articles
            },
            "CON1": _confident_extraction(ConclusionDirection.CONTRARY),
        }
    )
    decider = ScriptedDecider(
        [
            Action(
                type=ActionType.CONTRARIAN_SEARCH,
                args={"contrarian_query": "omega 3 atrial fibrillation increased risk"},
                reason="supportive >> contrary; look for opposing evidence",
            ),
            Action(type=ActionType.STOP, args={}, reason="done"),
        ]
    )

    state = run_agent(
        query="omega 3 cardiovascular benefit",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=None,
        max_iterations=3,
        verify_cross_source=False,
    )

    assert {a.pmid for a in state.articles} == {"P0", "P1", "P2", "P3", "P4", "CON1"}
    contrarian_attempts = [
        a for a in state.search_attempts if a.source == "Agent: contrarian_search"
    ]
    assert len(contrarian_attempts) == 1
    assert contrarian_attempts[0].used is True
    assert state.action_utilities[0].added_articles == 1
    assert state.action_utilities[0].added_contrary == 1
    assert state.action_utilities[0].added_hcg == 1


def test_contrarian_search_missing_arg_is_no_op() -> None:
    state = AgentState(query="q", articles=[_article("P1")])
    pubmed = FakePubMed({})
    extractor = FakeExtractor()
    action = Action(type=ActionType.CONTRARIAN_SEARCH, args={}, reason="malformed")

    state = execute_action(
        action=action,
        state=state,
        pubmed=pubmed,
        extractor=extractor,
        s2=None,
        max_results=3,
    )

    assert state.iteration == 1
    assert any("missing contrarian_query" in note for note in state.notes)


def test_disallowed_action_is_coerced_to_stop() -> None:
    pubmed = FakePubMed({"q": [_article("P1")]})
    extractor = FakeExtractor({"P1": _extraction(ConclusionDirection.SUPPORTIVE, GroundingStatus.EXACT)})
    decider = ScriptedDecider(
        [
            Action(
                type=ActionType.CONTRARIAN_SEARCH,
                args={"contrarian_query": "q no benefit"},
                reason="try opposition too early",
            )
        ]
    )

    state = run_agent(
        query="q",
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=None,
        max_iterations=3,
        verify_cross_source=False,
    )

    assert state.history[-1].type == ActionType.STOP
    assert any("disallowed action" in note for note in state.notes)
    assert pubmed.calls == [("q", 10)]


def test_initialize_state_runs_extraction_for_each_article() -> None:
    pubmed = FakePubMed({"q": [_article("P1"), _article("P2")]})
    extractor = FakeExtractor()

    state = initialize_state(
        query="q",
        pubmed=pubmed,
        extractor=extractor,
        max_results=5,
        min_results=2,
    )

    assert sorted(extractor.calls) == ["P1", "P2"]
    assert set(state.extractions.keys()) == {"P1", "P2"}
