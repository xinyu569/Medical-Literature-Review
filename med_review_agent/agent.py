from __future__ import annotations

import argparse
import json
import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Protocol

from .controversy import DirectionExtractor, build_controversy_summary
from .cross_source import verify_with_semantic_scholar
from .evidence import assess_articles
from .fusion import deduplicate_articles
from .grounding import GroundingStatus
from .llm_extractor import (
    DEEPSEEK_BASE_URL,
    DEFAULT_MODEL,
    DeepSeekAuthError,
    DeepSeekClient,
    DeepSeekTransientError,
    LLMChatClient,
    LLMDirectionExtractor,
)
from .models import (
    Article,
    CitationCheck,
    ConclusionDirection,
    EvidenceAssessment,
    Extraction,
    SearchAttempt,
)
from .pubmed import PubMedClient, PubMedTransientError
from .report import build_review_report, render_markdown
from .semantic_scholar import (
    SemanticScholarClient,
    SemanticScholarPaper,
    SemanticScholarRateLimitError,
    SemanticScholarTransientError,
)
from .verification import check_citations


DEFAULT_MAX_ITERATIONS = 4


class ActionType(str, Enum):
    REWRITE_QUERY = "rewrite_query"
    SEARCH_S2 = "search_s2"
    FETCH_FULL_ABSTRACT = "fetch_full_abstract"
    CONTRARIAN_SEARCH = "contrarian_search"
    STOP = "stop"


class FailureMode(str, Enum):
    SPARSE_RETRIEVAL = "sparse_retrieval"
    ABSTRACT_MISSING = "abstract_missing"
    CONTRARY_UNDERREPRESENTED = "contrary_underrepresented"
    IMPLICIT_CONTROVERSY = "implicit_controversy"
    SUFFICIENT = "sufficient"


@dataclass(frozen=True)
class Action:
    type: ActionType
    args: dict
    reason: str

    def key(self) -> tuple:
        return (self.type, tuple(sorted(self.args.items())))


@dataclass(frozen=True)
class AgentDiagnostic:
    failure_mode: FailureMode
    unresolved: tuple[FailureMode, ...]
    candidate_actions: tuple[ActionType, ...]
    reason: str

    def allows(self, action_type: ActionType) -> bool:
        return action_type in self.candidate_actions

    @property
    def blocking(self) -> FailureMode:
        return self.failure_mode


@dataclass
class AgentState:
    query: str
    iteration: int = 0
    articles: list[Article] = field(default_factory=list)
    extractions: dict[str, Extraction] = field(default_factory=dict)
    citation_checks: list[CitationCheck] = field(default_factory=list)
    evidence_assessments: list[EvidenceAssessment] = field(default_factory=list)
    search_attempts: list[SearchAttempt] = field(default_factory=list)
    history: list[Action] = field(default_factory=list)
    action_outcomes: list[str] = field(default_factory=list)
    action_utilities: list["ActionUtility"] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ActionUtility:
    summary: str
    added_articles: int = 0
    added_hcg: int = 0
    added_contrary: int = 0
    added_unclear: int = 0
    abstract_filled: int = 0

    def compact(self) -> str:
        return (
            f"{self.summary}; "
            f"delta_articles={self.added_articles:+d}, "
            f"delta_HCG={self.added_hcg:+d}, "
            f"delta_contrary={self.added_contrary:+d}, "
            f"delta_unclear={self.added_unclear:+d}, "
            f"filled_abstracts={self.abstract_filled}"
        )


class AgentDecider(Protocol):
    def decide(self, observation: str, history: list[Action], iterations_left: int) -> Action:
        pass


SYSTEM_PROMPT = (
    "You are a medical literature search agent. You run a multi-turn loop to assemble "
    "verified, grounded evidence for a clinical question. On each turn you observe the "
    "current state and choose ONE action.\n\n"
    "Available actions:\n"
    "- rewrite_query(new_query): re-run PubMed with a different query. Use when retrieved "
    "count is too low or the original query missed an angle.\n"
    "- search_s2(query): pull additional papers from Semantic Scholar. Use when you need "
    "more sources or breadth from a different index.\n"
    "- fetch_full_abstract(pmid): fetch a missing abstract from Semantic Scholar for a paper "
    "where PubMed returned no abstract. Use when an article was demoted to UNCLEAR purely "
    "because of a missing abstract.\n"
    "- contrarian_search(contrarian_query): search for opposing evidence by constructing a "
    "query that EXPLICITLY asks for the contrary side. Use when supportive count is much "
    "greater than contrary count (>= 3:1). Construct contrarian_query by adding terms like "
    "'no effect', 'increased risk', 'adverse events', 'not significant', 'no benefit', or "
    "by naming a known adverse outcome (e.g., 'omega 3 atrial fibrillation increased risk'). "
    "Hits PubMed and Semantic Scholar.\n"
    "- stop(): terminate. Use when the evidence is sufficient and further actions would not "
    "change the conclusion.\n\n"
    "Decision policy:\n"
    "1. Do NOT repeat an action with identical arguments -- it is a no-op and wastes a turn.\n"
    "2. Read the 'outcome' for each prior action. If a search returned 0 unique articles or "
    "S2 is rate-limited, switch to a different action.\n"
    "3. If Retrieved >= 5 and there are >= 5 exact/fuzzy grounded quotes, do NOT rewrite merely "
    "to get more volume. Prefer stop unless there is a specific missing-abstract or contrary-evidence gap.\n"
    "4. Use rewrite_query primarily when Retrieved < 5 or the query wording is visibly too broad/narrow. "
    "Use search_s2 for source breadth, especially sparse retrieval where PubMed coverage is weak.\n"
    "5. Use fetch_full_abstract only for a concrete PMID listed as missing an abstract.\n"
    "6. Do NOT use contrarian_search when high-confidence grounded directional articles < 5. "
    "First improve core evidence quality with rewrite_query or search_s2.\n"
    "7. Use contrarian_search only when supportive is at least 3x contrary, HCG >= 5, "
    "and no recent contrarian_search has low utility. If the previous contrarian_search "
    "added 0 contrary or mostly added unclear, stop or choose another action.\n"
    "8. If contrary is 0 but the query is not explicitly benefit/safety/risk framed, prefer "
    "search_s2 for breadth before contrarian_search.\n"
    "9. If the latest action added high-confidence grounded articles but did not change controversy balance, prefer stop.\n"
    "10. The observation includes diagnostic blocking, unresolved failure modes, and allowed_actions. "
    "You MUST choose one of the allowed_actions only. If no allowed action seems useful, choose stop.\n"
    "11. Output a single JSON object: "
    '{"action": "<name>", "args": {...}, "reason": "<one sentence>"}. Nothing else.'
)


USER_TEMPLATE = """Clinical question / search query:
{query}

Iteration {iteration} of {max_iterations} (you have {iterations_left} turn(s) left).

{observation}

Recent action history:
{history_text}

Choose the next action."""


class LLMDecider:
    def __init__(self, client: LLMChatClient) -> None:
        self.client = client

    def decide(self, observation: str, history: list[Action], iterations_left: int) -> Action:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": observation},
        ]
        cache_key = f"decide-{iterations_left}-{abs(hash(observation)) & 0xFFFFFFFF:08x}"
        try:
            payload = self.client.chat_json(messages, cache_key=cache_key)
        except DeepSeekTransientError as exc:
            return Action(
                type=ActionType.STOP,
                args={},
                reason=f"Decider call failed ({exc}); stopping for safety.",
            )

        return _parse_action(payload)


def _parse_action(payload: object) -> Action:
    if not isinstance(payload, dict):
        return Action(type=ActionType.STOP, args={}, reason="Decider returned non-JSON; stopping.")
    raw_name = str(payload.get("action", "")).strip().lower()
    args = payload.get("args") or {}
    if not isinstance(args, dict):
        args = {}
    reason = str(payload.get("reason", "")).strip() or "no reason provided"
    try:
        action_type = ActionType(raw_name)
    except ValueError:
        return Action(
            type=ActionType.STOP,
            args={},
            reason=f"Decider returned unknown action '{raw_name}'; stopping. ({reason})",
        )
    return Action(type=action_type, args=dict(args), reason=reason)


def build_observation(
    state: AgentState,
    max_iterations: int,
    diagnostic: AgentDiagnostic | None = None,
) -> str:
    retrieved = len(state.articles)
    abstract_missing = [a.pmid for a in state.articles if not (a.abstract or "").strip()]
    grounding_counts = _count_grounding(state)
    direction_counts = _count_directions(state)
    citation_counts = _count_citation_status(state.citation_checks)
    hcg_count = _quality_snapshot(state)["hcg"]

    lines = [
        f"Retrieved: {retrieved} articles",
        f"Articles missing abstract: {len(abstract_missing)}"
        + (f" (PMIDs: {', '.join(abstract_missing[:5])})" if abstract_missing else ""),
        "",
        "Controversy split:",
        f"- Supportive: {direction_counts['supportive']}",
        f"- Contrary: {direction_counts['contrary']}",
        f"- Unclear: {direction_counts['unclear']}",
        "",
        "Quote grounding (LLM extractions):",
        f"- Exact: {grounding_counts[GroundingStatus.EXACT]}",
        f"- Fuzzy: {grounding_counts[GroundingStatus.FUZZY]}",
        f"- Hallucinated: {grounding_counts[GroundingStatus.HALLUCINATED]}",
        f"- No quote: {grounding_counts[GroundingStatus.NOT_APPLICABLE]}",
        f"- High-confidence grounded directional articles (HCG): {hcg_count}",
        "",
        "Citation verification:",
        f"- Verified: {citation_counts['verified']}",
        f"- Likely verified: {citation_counts['likely_verified']}",
        f"- Unverified: {citation_counts['unverified']}",
        f"- Not checked: {citation_counts['not_checked']}",
    ]
    if diagnostic is not None:
        lines.extend(
            [
                "",
                "Two-stage decider diagnostic:",
                f"- Blocking: {diagnostic.blocking.value}",
                "- Unresolved: "
                + (
                    ", ".join(mode.value for mode in diagnostic.unresolved)
                    if diagnostic.unresolved
                    else "(none)"
                ),
                "- Allowed actions: "
                + ", ".join(action.value for action in diagnostic.candidate_actions),
                f"- Diagnostic reason: {diagnostic.reason}",
            ]
        )
    if state.action_utilities:
        lines.extend(
            [
                "",
                "Recent action utility:",
                *_render_recent_utilities(state.action_utilities),
            ]
        )
    observation = "\n".join(lines)

    history_text = _render_history(state.history, state.action_outcomes) or "(no prior actions)"
    iterations_left = max_iterations - state.iteration
    return USER_TEMPLATE.format(
        query=state.query,
        iteration=state.iteration + 1,
        max_iterations=max_iterations,
        iterations_left=iterations_left,
        observation=observation,
        history_text=history_text,
    )


def _render_history(history: list[Action], outcomes: list[str] | None = None) -> str:
    if not history:
        return ""
    outcomes = outcomes or []
    lines = []
    for idx, action in enumerate(history[-5:], start=max(1, len(history) - 4)):
        args_str = ", ".join(f"{k}={v}" for k, v in action.args.items()) or "(no args)"
        outcome = outcomes[idx - 1] if 0 <= idx - 1 < len(outcomes) else ""
        outcome_str = f" -> outcome: {outcome}" if outcome else ""
        lines.append(f"{idx}. {action.type.value}({args_str}) - {action.reason}{outcome_str}")
    return "\n".join(lines)


def diagnose_failure_mode(state: AgentState) -> AgentDiagnostic:
    snapshot = _quality_snapshot(state)
    direction_counts = _count_directions(state)
    retrieved = snapshot["articles"]
    hcg = snapshot["hcg"]
    missing = snapshot["missing"]
    supportive = direction_counts["supportive"]
    contrary = direction_counts["contrary"]
    unclear = direction_counts["unclear"]
    query = state.query.lower()
    recent_low_utility_contrarian = _recent_low_utility_contrarian(state)
    unresolved = _diagnose_unresolved_modes(
        query=query,
        retrieved=retrieved,
        hcg=hcg,
        missing=missing,
        supportive=supportive,
        contrary=contrary,
        unclear=unclear,
        recent_low_utility_contrarian=recent_low_utility_contrarian,
    )

    if missing > 0 and (unclear > 0 or hcg < 5):
        blocking = FailureMode.ABSTRACT_MISSING
        return AgentDiagnostic(
            failure_mode=blocking,
            unresolved=_without_blocking(unresolved, blocking),
            candidate_actions=get_candidate_actions(blocking, unresolved),
            reason=(
                f"{missing} article(s) lack abstracts and {unclear} extraction(s) are unclear; "
                "try filling concrete missing abstracts before broadening retrieval."
            ),
        )

    if retrieved < 5 or hcg < 5:
        blocking = FailureMode.SPARSE_RETRIEVAL
        return AgentDiagnostic(
            failure_mode=blocking,
            unresolved=_without_blocking(unresolved, blocking),
            candidate_actions=get_candidate_actions(blocking, unresolved),
            reason=(
                f"Only {retrieved} article(s) and {hcg} high-confidence grounded directional "
                "article(s); improve core evidence coverage before searching for opposition."
            ),
        )

    if (
        supportive >= max(3, 3 * max(contrary, 1))
        and contrary < 2
        and hcg >= 5
        and _query_is_benefit_or_risk_framed(query)
        and not recent_low_utility_contrarian
    ):
        blocking = FailureMode.CONTRARY_UNDERREPRESENTED
        return AgentDiagnostic(
            failure_mode=blocking,
            unresolved=_without_blocking(unresolved, blocking),
            candidate_actions=get_candidate_actions(blocking, unresolved),
            reason=(
                f"Supportive evidence ({supportive}) greatly exceeds contrary evidence ({contrary}) "
                "in a benefit/risk-framed query; actively check for missing opposing evidence."
            ),
        )

    if _query_is_controversy_prone(query) and hcg >= 5:
        blocking = FailureMode.IMPLICIT_CONTROVERSY
        return AgentDiagnostic(
            failure_mode=blocking,
            unresolved=_without_blocking(unresolved, blocking),
            candidate_actions=get_candidate_actions(blocking, unresolved),
            reason=(
                "The query is in a controversy-prone screening, mortality, cardiovascular, "
                "hormone, or guideline-style area; prefer source breadth before targeted opposition."
            ),
        )

    blocking = FailureMode.SUFFICIENT
    return AgentDiagnostic(
        failure_mode=blocking,
        unresolved=_without_blocking(unresolved, blocking),
        candidate_actions=get_candidate_actions(blocking, unresolved),
        reason=(
            f"Retrieved {retrieved} article(s) with {hcg} high-confidence grounded directional "
            "article(s); no specific missing-abstract or contrary-evidence gap is diagnosed."
        ),
    )


def _diagnose_unresolved_modes(
    query: str,
    retrieved: int,
    hcg: int,
    missing: int,
    supportive: int,
    contrary: int,
    unclear: int,
    recent_low_utility_contrarian: bool,
) -> tuple[FailureMode, ...]:
    modes: list[FailureMode] = []
    if missing > 0 and (unclear > 0 or hcg < 5):
        modes.append(FailureMode.ABSTRACT_MISSING)
    if retrieved < 5 or hcg < 5:
        modes.append(FailureMode.SPARSE_RETRIEVAL)
    if (
        supportive >= max(3, 3 * max(contrary, 1))
        and contrary < 2
        and hcg >= 5
        and _query_is_benefit_or_risk_framed(query)
        and not recent_low_utility_contrarian
    ):
        modes.append(FailureMode.CONTRARY_UNDERREPRESENTED)
    if _query_is_controversy_prone(query) and hcg >= 5:
        modes.append(FailureMode.IMPLICIT_CONTROVERSY)
    if not modes:
        modes.append(FailureMode.SUFFICIENT)
    return tuple(modes)


def _without_blocking(
    modes: tuple[FailureMode, ...],
    blocking: FailureMode,
) -> tuple[FailureMode, ...]:
    return tuple(mode for mode in modes if mode != blocking)


def get_candidate_actions(
    blocking: FailureMode,
    unresolved: tuple[FailureMode, ...] = (),
) -> tuple[ActionType, ...]:
    actions: list[ActionType] = []
    for mode in (blocking, *unresolved):
        for action in _candidate_actions_for_mode(mode):
            if action == ActionType.STOP or action in actions:
                continue
            actions.append(action)
    actions.append(ActionType.STOP)
    return tuple(actions)


def _candidate_actions_for_mode(mode: FailureMode) -> tuple[ActionType, ...]:
    if mode == FailureMode.ABSTRACT_MISSING:
        return (
            ActionType.FETCH_FULL_ABSTRACT,
            ActionType.REWRITE_QUERY,
            ActionType.STOP,
        )
    if mode == FailureMode.SPARSE_RETRIEVAL:
        return (
            ActionType.REWRITE_QUERY,
            ActionType.SEARCH_S2,
            ActionType.STOP,
        )
    if mode == FailureMode.CONTRARY_UNDERREPRESENTED:
        return (
            ActionType.CONTRARIAN_SEARCH,
            ActionType.SEARCH_S2,
            ActionType.STOP,
        )
    if mode == FailureMode.IMPLICIT_CONTROVERSY:
        return (
            ActionType.SEARCH_S2,
            ActionType.CONTRARIAN_SEARCH,
            ActionType.STOP,
        )
    return (ActionType.STOP, ActionType.SEARCH_S2)


def _query_is_benefit_or_risk_framed(query: str) -> bool:
    terms = (
        "benefit",
        "risk",
        "safety",
        "adverse",
        "mortality",
        "prevention",
        "effectiveness",
        "effective",
        "supplementation",
        "primary prevention",
    )
    return any(term in query for term in terms)


def _query_is_controversy_prone(query: str) -> bool:
    terms = (
        "screening",
        "mammography",
        "psa",
        "mortality",
        "hormone replacement",
        "menopause",
        "cardiovascular",
        "guideline",
        "ulcerative colitis",
        "fecal microbiota",
    )
    return any(term in query for term in terms)


def _recent_low_utility_contrarian(state: AgentState) -> bool:
    for action, utility in zip(reversed(state.history), reversed(state.action_utilities)):
        if action.type != ActionType.CONTRARIAN_SEARCH:
            continue
        return utility.added_contrary <= 0 or utility.added_unclear > utility.added_hcg
    return False


def _render_recent_utilities(utilities: list[ActionUtility]) -> list[str]:
    recent = utilities[-3:]
    start = max(1, len(utilities) - len(recent) + 1)
    return [f"{idx}. {utility.compact()}" for idx, utility in enumerate(recent, start=start)]


def _count_grounding(state: AgentState) -> dict:
    counts = {status: 0 for status in GroundingStatus}
    for extraction in state.extractions.values():
        if extraction.grounding is None:
            counts[GroundingStatus.NOT_APPLICABLE] += 1
        else:
            counts[extraction.grounding.status] += 1
    return counts


def _count_directions(state: AgentState) -> dict:
    counts = {"supportive": 0, "contrary": 0, "unclear": 0}
    for extraction in state.extractions.values():
        counts[extraction.direction.value] += 1
    return counts


def _count_citation_status(checks: list[CitationCheck]) -> dict:
    counts = {"verified": 0, "likely_verified": 0, "unverified": 0, "not_checked": 0}
    for check in checks:
        counts[check.cross_source_status.value] += 1
    return counts


def initialize_state(
    query: str,
    pubmed: PubMedClient,
    extractor: DirectionExtractor,
    max_results: int,
    min_results: int,
) -> AgentState:
    articles, attempts = pubmed.search_articles_with_fallback(
        query=query,
        max_results=max_results,
        min_results=min_results,
    )
    extractions = {a.pmid: extractor.extract(a) for a in articles}
    return AgentState(
        query=query,
        iteration=0,
        articles=list(articles),
        extractions=extractions,
        citation_checks=check_citations(articles),
        evidence_assessments=assess_articles(articles),
        search_attempts=list(attempts),
    )


def execute_action(
    action: Action,
    state: AgentState,
    pubmed: PubMedClient,
    extractor: DirectionExtractor,
    s2: SemanticScholarClient | None,
    max_results: int,
) -> AgentState:
    before = _quality_snapshot(state)
    state.history.append(action)
    state.iteration += 1
    outcome = "no-op"
    abstract_filled = 0

    if action.type == ActionType.STOP:
        outcome = "loop terminated by decider"
        state.search_attempts.append(
            SearchAttempt(
                source="Agent: stop",
                query="-",
                result_count=0,
                used=True,
                note=action.reason,
            )
        )

    elif action.type == ActionType.REWRITE_QUERY:
        new_query = str(action.args.get("new_query", "")).strip()
        if not new_query:
            outcome = "skipped: missing new_query"
            state.notes.append("rewrite_query missing new_query; skipped.")
        else:
            try:
                new_articles = pubmed.search_articles(query=new_query, max_results=max_results)
            except PubMedTransientError as exc:
                new_articles = []
                added = 0
                outcome = f"PubMed unavailable ({exc}) -- do not retry rewrite_query this run"
            else:
                added = _merge_new_articles(state, new_articles, extractor)
                outcome = f"PubMed returned {len(new_articles)} results, {added} unique added"
            state.search_attempts.append(
                SearchAttempt(
                    source="Agent: rewrite_query",
                    query=new_query,
                    result_count=len(new_articles),
                    used=True,
                    note=f"{action.reason} (added {added} unique)",
                )
            )

    elif action.type == ActionType.SEARCH_S2:
        if s2 is None:
            outcome = "skipped: no S2 client"
            state.notes.append("search_s2 requested but no S2 client configured.")
        else:
            query = str(action.args.get("query", state.query)).strip() or state.query
            try:
                s2_papers = s2.search(query=query, limit=max_results)
            except (SemanticScholarRateLimitError, SemanticScholarTransientError) as exc:
                outcome = f"S2 unavailable ({exc}) -- do not retry search_s2 this run"
                state.search_attempts.append(
                    SearchAttempt(
                        source="Agent: search_s2",
                        query=query,
                        result_count=0,
                        used=False,
                        note=f"{action.reason} ({outcome})",
                    )
                )
            else:
                new_articles = [_paper_to_article(p) for p in s2_papers if p.title]
                added = _merge_new_articles(state, new_articles, extractor)
                outcome = f"S2 returned {len(s2_papers)} papers, {added} unique added"
                state.search_attempts.append(
                    SearchAttempt(
                        source="Agent: search_s2",
                        query=query,
                        result_count=len(s2_papers),
                        used=True,
                        note=f"{action.reason} (added {added} unique)",
                    )
            )

    elif action.type == ActionType.CONTRARIAN_SEARCH:
        contrarian_query = str(action.args.get("contrarian_query", "")).strip()
        if not contrarian_query:
            outcome = "skipped: missing contrarian_query"
            state.notes.append("contrarian_search missing contrarian_query; skipped.")
        else:
            try:
                pubmed_articles = pubmed.search_articles(query=contrarian_query, max_results=max_results)
            except PubMedTransientError as exc:
                pubmed_articles = []
                pubmed_added = 0
                pubmed_outcome = f"PubMed unavailable ({exc})"
            else:
                pubmed_added = _merge_new_articles(state, pubmed_articles, extractor)
                pubmed_outcome = ""
            s2_added = 0
            s2_total = 0
            s2_outcome = ""
            if s2 is not None:
                try:
                    s2_papers = s2.search(query=contrarian_query, limit=max_results)
                    s2_articles = [_paper_to_article(p) for p in s2_papers if p.title]
                    s2_total = len(s2_papers)
                    s2_added = _merge_new_articles(state, s2_articles, extractor)
                except (SemanticScholarRateLimitError, SemanticScholarTransientError) as exc:
                    s2_outcome = f"; S2 unavailable ({exc})"
            new_contrary = sum(
                1
                for article in state.articles
                if article.pmid in state.extractions
                and state.extractions[article.pmid].direction == ConclusionDirection.CONTRARY
            )
            outcome = (
                f"PubMed contrarian returned {len(pubmed_articles)} ({pubmed_added} unique), "
                f"S2 contrarian returned {s2_total} ({s2_added} unique){s2_outcome}; "
                f"total contrary now {new_contrary}"
                + (f"; {pubmed_outcome}" if pubmed_outcome else "")
            )
            state.search_attempts.append(
                SearchAttempt(
                    source="Agent: contrarian_search",
                    query=contrarian_query,
                    result_count=len(pubmed_articles) + s2_total,
                    used=(pubmed_added + s2_added) > 0,
                    note=f"{action.reason} (added {pubmed_added + s2_added} unique)",
                )
            )

    elif action.type == ActionType.FETCH_FULL_ABSTRACT:
        if s2 is None:
            outcome = "skipped: no S2 client"
            state.notes.append("fetch_full_abstract requested but no S2 client configured.")
        else:
            pmid = str(action.args.get("pmid", "")).strip()
            if not pmid:
                outcome = "skipped: missing pmid"
                state.notes.append("fetch_full_abstract missing pmid; skipped.")
            else:
                try:
                    paper = s2.find_by_pmid(pmid)
                except (SemanticScholarRateLimitError, SemanticScholarTransientError) as exc:
                    paper = None
                    outcome = f"S2 unavailable ({exc}) -- try a different action; S2 may be rate-limited"
                else:
                    if paper and paper.abstract:
                        filled = _refill_abstract(state, pmid, paper.abstract, extractor)
                        abstract_filled = 1 if filled else 0
                        outcome = (
                            "abstract filled from S2"
                            if filled
                            else "S2 returned abstract but article not in state"
                        )
                    elif paper:
                        outcome = "S2 found paper but no abstract available"
                    else:
                        outcome = "S2 has no record for this PMID -- try a different PMID or another action"
                state.search_attempts.append(
                    SearchAttempt(
                        source="Agent: fetch_full_abstract",
                        query=pmid,
                        result_count=1 if outcome.startswith("abstract filled") else 0,
                        used=outcome.startswith("abstract filled"),
                        note=f"{action.reason} ({outcome})",
                    )
                )

    else:
        outcome = f"unhandled action type {action.type}"
        state.notes.append(outcome)

    state.action_outcomes.append(outcome)
    state.action_utilities.append(
        _make_utility(
            before=before,
            after=_quality_snapshot(state),
            summary=outcome,
            abstract_filled=abstract_filled,
        )
    )
    return state


def _merge_new_articles(
    state: AgentState,
    new_articles: list[Article],
    extractor: DirectionExtractor,
) -> int:
    merged = deduplicate_articles(state.articles + list(new_articles))
    existing_pmids = {a.pmid for a in state.articles}
    state.articles = merged
    added = 0
    for article in state.articles:
        if article.pmid in existing_pmids:
            continue
        state.extractions[article.pmid] = extractor.extract(article)
        added += 1
    state.citation_checks = check_citations(state.articles)
    state.evidence_assessments = assess_articles(state.articles)
    return added


def _refill_abstract(
    state: AgentState,
    pmid: str,
    abstract: str,
    extractor: DirectionExtractor,
) -> bool:
    for idx, article in enumerate(state.articles):
        if article.pmid == pmid:
            updated = Article(
                pmid=article.pmid,
                title=article.title,
                journal=article.journal,
                year=article.year,
                doi=article.doi,
                abstract=abstract,
                publication_types=article.publication_types,
                source=article.source,
                source_url=article.source_url,
            )
            state.articles[idx] = updated
            state.extractions[pmid] = extractor.extract(updated)
            return True
    return False


def _quality_snapshot(state: AgentState) -> dict[str, int]:
    contrary = 0
    unclear = 0
    hcg = 0
    for extraction in state.extractions.values():
        if extraction.direction == ConclusionDirection.CONTRARY:
            contrary += 1
        if extraction.direction == ConclusionDirection.UNCLEAR:
            unclear += 1
        is_grounded = (
            extraction.grounding is not None
            and extraction.grounding.status in {GroundingStatus.EXACT, GroundingStatus.FUZZY}
        )
        is_directional = extraction.direction != ConclusionDirection.UNCLEAR
        is_confident = (extraction.confidence or 0.0) >= 0.7
        if is_grounded and is_directional and is_confident:
            hcg += 1
    missing = sum(1 for article in state.articles if not (article.abstract or "").strip())
    return {
        "articles": len(state.articles),
        "hcg": hcg,
        "contrary": contrary,
        "unclear": unclear,
        "missing": missing,
    }


def _make_utility(
    before: dict[str, int],
    after: dict[str, int],
    summary: str,
    abstract_filled: int = 0,
) -> ActionUtility:
    return ActionUtility(
        summary=summary,
        added_articles=after["articles"] - before["articles"],
        added_hcg=after["hcg"] - before["hcg"],
        added_contrary=after["contrary"] - before["contrary"],
        added_unclear=after["unclear"] - before["unclear"],
        abstract_filled=abstract_filled,
    )


def _paper_to_article(paper: SemanticScholarPaper) -> Article:
    pmid = paper.paper_id or paper.doi or paper.title or "unknown"
    return Article(
        pmid=f"S2:{pmid}"[:60],
        title=paper.title or "",
        journal=paper.venue,
        year=str(paper.year) if paper.year else None,
        doi=paper.doi,
        abstract=paper.abstract,
        publication_types=paper.publication_types,
        source="Semantic Scholar",
        source_url=paper.url,
    )


def run_agent(
    query: str,
    decider: AgentDecider,
    extractor: DirectionExtractor,
    pubmed: PubMedClient,
    s2: SemanticScholarClient | None = None,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
    max_results: int = 10,
    min_results: int = 3,
    verify_cross_source: bool = True,
) -> AgentState:
    state = initialize_state(
        query=query,
        pubmed=pubmed,
        extractor=extractor,
        max_results=max_results,
        min_results=min_results,
    )

    for _ in range(max_iterations):
        diagnostic = diagnose_failure_mode(state)
        observation = build_observation(
            state,
            max_iterations=max_iterations,
            diagnostic=diagnostic,
        )
        iterations_left = max_iterations - state.iteration
        action = decider.decide(
            observation=observation,
            history=state.history,
            iterations_left=iterations_left,
        )
        if not diagnostic.allows(action.type):
            state.notes.append(
                "Decider chose disallowed action "
                f"{action.type.value} for diagnostic mode {diagnostic.failure_mode.value}; "
                "coerced to stop."
            )
            action = Action(
                type=ActionType.STOP,
                args={},
                reason=(
                    f"Action constrained by diagnostic mode {diagnostic.failure_mode.value}; "
                    f"allowed actions were {', '.join(a.value for a in diagnostic.candidate_actions)}."
                ),
            )

        if action.type == ActionType.STOP:
            before = _quality_snapshot(state)
            state.history.append(action)
            state.action_outcomes.append("loop terminated by decider")
            state.action_utilities.append(
                _make_utility(
                    before=before,
                    after=_quality_snapshot(state),
                    summary="loop terminated by decider",
                )
            )
            state.iteration += 1
            state.search_attempts.append(
                SearchAttempt(
                    source="Agent: stop",
                    query="-",
                    result_count=0,
                    used=True,
                    note=action.reason,
                )
            )
            break

        if any(prior.key() == action.key() for prior in state.history):
            state.notes.append(
                f"Duplicate action {action.type.value}({action.args}); stopping early."
            )
            state.search_attempts.append(
                SearchAttempt(
                    source="Agent: duplicate-guard",
                    query="-",
                    result_count=0,
                    used=False,
                    note=f"Decider repeated {action.type.value}; loop terminated.",
                )
            )
            break

        state = execute_action(
            action=action,
            state=state,
            pubmed=pubmed,
            extractor=extractor,
            s2=s2,
            max_results=max_results,
        )

    if s2 is not None and verify_cross_source:
        try:
            state.citation_checks = verify_with_semantic_scholar(
                articles=state.articles,
                citation_checks=state.citation_checks,
                client=s2,
            )
        except (SemanticScholarRateLimitError, SemanticScholarTransientError) as exc:
            state.notes.append(f"Final cross-source verify skipped: {exc}")

    return state


def build_report_from_state(state: AgentState):
    summary = build_controversy_summary(
        articles=state.articles,
        evidence_assessments=state.evidence_assessments,
        extractor=_StaticExtractor(state.extractions),
    )
    return build_review_report(
        query=state.query,
        articles=state.articles,
        citation_checks=state.citation_checks,
        evidence_assessments=state.evidence_assessments,
        search_attempts=state.search_attempts,
        controversy_summary=summary,
    )


class _StaticExtractor:
    name = "agent_cached"

    def __init__(self, extractions: dict[str, Extraction]) -> None:
        self._extractions = extractions

    def extract(self, article: Article) -> Extraction:
        cached = self._extractions.get(article.pmid)
        if cached is not None:
            return cached
        return Extraction(
            direction=ConclusionDirection.UNCLEAR,
            reason="No cached extraction for this article.",
            extractor=self.name,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the literature review agent loop (LLM decider, max N iterations).",
    )
    parser.add_argument("query", help="Clinical search query.")
    parser.add_argument("--max-iterations", type=int, default=DEFAULT_MAX_ITERATIONS)
    parser.add_argument("--max-results", type=int, default=10)
    parser.add_argument("--min-results", type=int, default=3)
    parser.add_argument("--email", default=None, help="Email for NCBI E-utilities.")
    parser.add_argument("--s2-api-key", default=None, help="Optional Semantic Scholar API key.")
    parser.add_argument("--deepseek-api-key", default=None, help="DeepSeek API key (or DEEPSEEK_API_KEY env).")
    parser.add_argument("--llm-model", default=DEFAULT_MODEL)
    parser.add_argument(
        "--skip-cross-source-check",
        action="store_true",
        help="Skip final Semantic Scholar cross-source verification.",
    )
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    api_key = args.deepseek_api_key or os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise DeepSeekAuthError(
            "DEEPSEEK_API_KEY is not set. Pass --deepseek-api-key or export DEEPSEEK_API_KEY."
        )

    shared_client = DeepSeekClient(
        api_key=api_key,
        model=args.llm_model,
        base_url=DEEPSEEK_BASE_URL,
        cache_dir=Path(".cache/deepseek"),
    )
    extractor = LLMDirectionExtractor(client=shared_client, model_label=args.llm_model.replace("/", "_"))
    decider_client = DeepSeekClient(
        api_key=api_key,
        model=args.llm_model,
        base_url=DEEPSEEK_BASE_URL,
        cache_dir=Path(".cache/deepseek_decider"),
    )
    decider = LLMDecider(client=decider_client)
    pubmed = PubMedClient(email=args.email)
    s2 = SemanticScholarClient(api_key=args.s2_api_key)

    state = run_agent(
        query=args.query,
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=s2,
        max_iterations=args.max_iterations,
        max_results=args.max_results,
        min_results=args.min_results,
        verify_cross_source=not args.skip_cross_source_check,
    )

    report = build_report_from_state(state)
    output_path = args.output or Path("outputs") / f"agent_{_slugify(args.query)}.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_markdown(report), encoding="utf-8")

    print(f"Agent finished after {state.iteration} iteration(s).")
    print(f"Articles in final state: {len(state.articles)}")
    print(f"Report written to: {output_path}")
    if state.notes:
        print("Agent notes:")
        for note in state.notes:
            print(f"- {note}")


def _slugify(value: str) -> str:
    slug = "".join(char.lower() if char.isalnum() else "-" for char in value)
    slug = "-".join(part for part in slug.split("-") if part)
    return slug[:80] or "agent-run"


if __name__ == "__main__":
    main()
