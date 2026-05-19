from __future__ import annotations

import argparse
import json
import os
import time
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from .agent import (
    Action,
    ActionType,
    AgentState,
    DEFAULT_MAX_ITERATIONS,
    LLMDecider,
    initialize_state,
    run_agent,
)
from .controversy import DirectionExtractor
from .grounding import GroundingStatus
from .llm_extractor import (
    DEEPSEEK_BASE_URL,
    DEFAULT_MODEL,
    PROVIDER_PRESETS,
    DeepSeekAuthError,
    DeepSeekClient,
    LLMDirectionExtractor,
    build_openai_compatible_client,
)
from .models import ConclusionDirection, Extraction
from .pubmed import PubMedClient
from .semantic_scholar import SemanticScholarClient


@dataclass(frozen=True)
class LLMCallStats:
    calls: int = 0
    latency_seconds: float = 0.0


@dataclass(frozen=True)
class ModeRuntime:
    wall_seconds: float = 0.0
    extractor_calls: int = 0
    extractor_latency_seconds: float = 0.0
    decider_calls: int = 0
    decider_latency_seconds: float = 0.0
    estimated_cost_rmb: float = 0.0

    @property
    def total_llm_calls(self) -> int:
        return self.extractor_calls + self.decider_calls

    @property
    def total_llm_latency_seconds(self) -> float:
        return self.extractor_latency_seconds + self.decider_latency_seconds


class TrackingLLMClient:
    def __init__(self, inner, label: str) -> None:
        self.inner = inner
        self.label = label
        self.calls = 0
        self.latency_seconds = 0.0

    def chat_json(self, messages: list[dict], cache_key: str) -> dict | None:
        start = time.perf_counter()
        try:
            return self.inner.chat_json(messages, cache_key=cache_key)
        finally:
            self.calls += 1
            self.latency_seconds += time.perf_counter() - start

    def snapshot(self) -> LLMCallStats:
        return LLMCallStats(calls=self.calls, latency_seconds=self.latency_seconds)


@dataclass(frozen=True)
class ModeMetrics:
    mode: str
    article_count: int
    supportive_count: int
    contrary_count: int
    unclear_count: int
    abstract_missing_count: int
    grounding_counts: Counter
    controversy_detected: bool
    high_confidence_grounded_count: int
    verified_or_likely_count: int
    iterations: int
    actions: tuple[Action, ...]
    stop_reason: str
    runtime: ModeRuntime = field(default_factory=ModeRuntime)

    @property
    def unclear_rate(self) -> float:
        if self.article_count == 0:
            return 0.0
        return self.unclear_count / self.article_count

    @property
    def hallucinated_rate(self) -> float:
        total = sum(self.grounding_counts.values())
        if total == 0:
            return 0.0
        return self.grounding_counts[GroundingStatus.HALLUCINATED] / total

    @property
    def grounded_rate(self) -> float:
        total = sum(self.grounding_counts.values())
        if total == 0:
            return 0.0
        grounded = (
            self.grounding_counts[GroundingStatus.EXACT]
            + self.grounding_counts[GroundingStatus.FUZZY]
        )
        return grounded / total


@dataclass(frozen=True)
class ABTask:
    task_id: str
    query: str
    expected_controversy: bool | None = None
    failure_mode: str | None = None
    expected_agent_action: str | None = None
    notes: str | None = None


@dataclass(frozen=True)
class ABResult:
    task: ABTask
    baseline: ModeMetrics
    agent: ModeMetrics

    @property
    def unclear_delta(self) -> int:
        return self.agent.unclear_count - self.baseline.unclear_count

    @property
    def article_delta(self) -> int:
        return self.agent.article_count - self.baseline.article_count

    @property
    def abstract_missing_delta(self) -> int:
        return self.agent.abstract_missing_count - self.baseline.abstract_missing_count

    @property
    def contrary_delta(self) -> int:
        return self.agent.contrary_count - self.baseline.contrary_count

    @property
    def high_confidence_grounded_delta(self) -> int:
        return self.agent.high_confidence_grounded_count - self.baseline.high_confidence_grounded_count

    @property
    def added_article_usefulness_rate(self) -> float | None:
        added = self.article_delta
        if added <= 0:
            return None
        useful_delta = self.high_confidence_grounded_delta
        return max(0.0, useful_delta / added)

    @property
    def agent_action_efficiency(self) -> float | None:
        if self.agent.iterations == 0:
            return None
        return self.high_confidence_grounded_delta / self.agent.iterations

    @property
    def expected_action_taken(self) -> bool | None:
        if not self.task.expected_agent_action:
            return None
        return any(
            action.type.value == self.task.expected_agent_action for action in self.agent.actions
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="A/B comparison: Layer 1+2 baseline vs Layer 3 agent loop, on the same queries.",
    )
    parser.add_argument(
        "--gold",
        type=Path,
        default=Path("benchmarks/gold_controversy.json"),
        help="Source of queries (uses 'query' and 'expected_controversy' fields).",
    )
    parser.add_argument("--output", type=Path, default=Path("outputs/agent_vs_baseline.md"))
    parser.add_argument("--max-iterations", type=int, default=DEFAULT_MAX_ITERATIONS)
    parser.add_argument("--max-results", type=int, default=10)
    parser.add_argument("--min-results", type=int, default=3)
    parser.add_argument("--limit", type=int, default=None, help="Only run the first N tasks.")
    parser.add_argument("--email", default=None)
    parser.add_argument("--s2-api-key", default=None)
    parser.add_argument("--deepseek-api-key", default=None, help="(legacy) DeepSeek API key; also picked up from DEEPSEEK_API_KEY env.")
    parser.add_argument("--api-key", default=None, help="Generic API key for the selected provider.")
    parser.add_argument(
        "--provider",
        default="deepseek",
        choices=sorted(PROVIDER_PRESETS),
        help="LLM provider preset (selects base_url, default model, env var, cache dir).",
    )
    parser.add_argument("--base-url", default=None, help="Override the provider preset base_url.")
    parser.add_argument("--llm-model", default=None, help="Model ID. Defaults to the provider preset's default model.")
    parser.add_argument(
        "--llm-cost-per-call-rmb",
        type=float,
        default=0.003,
        help="Approximate per-call cost used for call-level budget estimates.",
    )
    args = parser.parse_args()

    preset = PROVIDER_PRESETS[args.provider]
    resolved_model = args.llm_model or preset["default_model"]
    api_key = (
        args.api_key
        or args.deepseek_api_key
        or os.environ.get(preset["env_var"])
        or os.environ.get("DEEPSEEK_API_KEY")
    )
    if not api_key:
        raise DeepSeekAuthError(
            f"API key not provided. Pass --api-key or export {preset['env_var']}."
        )

    tasks = load_ab_tasks(args.gold)
    if args.limit is not None:
        tasks = tasks[: args.limit]

    extractor_inner = build_openai_compatible_client(
        provider=args.provider,
        api_key=api_key,
        model=resolved_model,
        base_url=args.base_url,
    )
    extractor_client = TrackingLLMClient(extractor_inner, label="extractor")
    extractor = LLMDirectionExtractor(
        client=extractor_client, model_label=resolved_model.replace("/", "_")
    )
    decider_inner = build_openai_compatible_client(
        provider=args.provider,
        api_key=api_key,
        model=resolved_model,
        base_url=args.base_url,
        cache_dir=Path(f".cache/{args.provider}_decider"),
    )
    decider_client = TrackingLLMClient(decider_inner, label="decider")
    decider = LLMDecider(client=decider_client)
    pubmed = PubMedClient(email=args.email)
    s2 = SemanticScholarClient(api_key=args.s2_api_key)

    results = run_ab(
        tasks=tasks,
        pubmed=pubmed,
        s2=s2,
        extractor=extractor,
        decider=decider,
        max_iterations=args.max_iterations,
        max_results=args.max_results,
        min_results=args.min_results,
        extractor_tracker=extractor_client,
        decider_tracker=decider_client,
        llm_cost_per_call_rmb=args.llm_cost_per_call_rmb,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_ab_markdown(results), encoding="utf-8")
    print(f"Generated A/B comparison: {args.output}")
    print(f"Tasks evaluated: {len(results)}")


def load_ab_tasks(path: Path) -> list[ABTask]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [
        ABTask(
            task_id=item["id"],
            query=item["query"],
            expected_controversy=item.get("expected_controversy"),
            failure_mode=item.get("failure_mode"),
            expected_agent_action=item.get("expected_agent_action"),
            notes=item.get("notes"),
        )
        for item in payload["tasks"]
    ]


def run_ab(
    tasks: list[ABTask],
    pubmed: PubMedClient,
    s2: SemanticScholarClient,
    extractor: DirectionExtractor,
    decider: LLMDecider,
    max_iterations: int,
    max_results: int,
    min_results: int,
    extractor_tracker: TrackingLLMClient | None = None,
    decider_tracker: TrackingLLMClient | None = None,
    llm_cost_per_call_rmb: float = 0.003,
) -> list[ABResult]:
    results: list[ABResult] = []
    for task in tasks:
        baseline_start = _runtime_snapshot(extractor_tracker, decider_tracker)
        baseline_wall_start = time.perf_counter()
        baseline = run_baseline_mode(
            query=task.query,
            pubmed=pubmed,
            extractor=extractor,
            max_results=max_results,
            min_results=min_results,
        )
        baseline = replace(
            baseline,
            runtime=_runtime_delta(
                before=baseline_start,
                after=_runtime_snapshot(extractor_tracker, decider_tracker),
                wall_seconds=time.perf_counter() - baseline_wall_start,
                llm_cost_per_call_rmb=llm_cost_per_call_rmb,
            ),
        )
        agent_start = _runtime_snapshot(extractor_tracker, decider_tracker)
        agent_wall_start = time.perf_counter()
        agent = run_agent_mode(
            query=task.query,
            pubmed=pubmed,
            s2=s2,
            extractor=extractor,
            decider=decider,
            max_iterations=max_iterations,
            max_results=max_results,
            min_results=min_results,
        )
        agent = replace(
            agent,
            runtime=_runtime_delta(
                before=agent_start,
                after=_runtime_snapshot(extractor_tracker, decider_tracker),
                wall_seconds=time.perf_counter() - agent_wall_start,
                llm_cost_per_call_rmb=llm_cost_per_call_rmb,
            ),
        )
        results.append(ABResult(task=task, baseline=baseline, agent=agent))
    return results


def run_baseline_mode(
    query: str,
    pubmed: PubMedClient,
    extractor: DirectionExtractor,
    max_results: int,
    min_results: int,
) -> ModeMetrics:
    state = initialize_state(
        query=query,
        pubmed=pubmed,
        extractor=extractor,
        max_results=max_results,
        min_results=min_results,
    )
    return _state_to_metrics(
        state=state,
        mode="baseline",
        iterations=0,
        actions=(),
        stop_reason="single-shot Layer 1+2 pipeline (no agent decisions)",
    )


def run_agent_mode(
    query: str,
    pubmed: PubMedClient,
    s2: SemanticScholarClient,
    extractor: DirectionExtractor,
    decider: LLMDecider,
    max_iterations: int,
    max_results: int,
    min_results: int,
) -> ModeMetrics:
    state = run_agent(
        query=query,
        decider=decider,
        extractor=extractor,
        pubmed=pubmed,
        s2=s2,
        max_iterations=max_iterations,
        max_results=max_results,
        min_results=min_results,
        verify_cross_source=False,
    )
    stop_action = next((a for a in reversed(state.history) if a.type == ActionType.STOP), None)
    stop_reason = stop_action.reason if stop_action else "loop ended without explicit stop"
    return _state_to_metrics(
        state=state,
        mode="agent",
        iterations=state.iteration,
        actions=tuple(state.history),
        stop_reason=stop_reason,
    )


def _state_to_metrics(
    state: AgentState,
    mode: str,
    iterations: int,
    actions: tuple[Action, ...],
    stop_reason: str,
) -> ModeMetrics:
    direction_counts = Counter(
        extraction.direction for extraction in state.extractions.values()
    )
    grounding_counts: Counter = Counter()
    high_confidence_grounded = 0
    for extraction in state.extractions.values():
        if extraction.grounding is None:
            grounding_counts[GroundingStatus.NOT_APPLICABLE] += 1
        else:
            grounding_counts[extraction.grounding.status] += 1
            is_grounded = extraction.grounding.status in {
                GroundingStatus.EXACT,
                GroundingStatus.FUZZY,
            }
            is_directional = extraction.direction != ConclusionDirection.UNCLEAR
            is_confident = (extraction.confidence or 0.0) >= 0.7
            if is_grounded and is_directional and is_confident:
                high_confidence_grounded += 1
    for status in GroundingStatus:
        grounding_counts.setdefault(status, 0)
    abstract_missing = sum(
        1 for article in state.articles if not (article.abstract or "").strip()
    )
    verified_or_likely = sum(
        1
        for check in state.citation_checks
        if check.cross_source_status.value in {"verified", "likely_verified"}
    )
    supportive = direction_counts[ConclusionDirection.SUPPORTIVE]
    contrary = direction_counts[ConclusionDirection.CONTRARY]
    unclear = direction_counts[ConclusionDirection.UNCLEAR]
    return ModeMetrics(
        mode=mode,
        article_count=len(state.articles),
        supportive_count=supportive,
        contrary_count=contrary,
        unclear_count=unclear,
        abstract_missing_count=abstract_missing,
        grounding_counts=grounding_counts,
        controversy_detected=supportive > 0 and contrary > 0,
        high_confidence_grounded_count=high_confidence_grounded,
        verified_or_likely_count=verified_or_likely,
        iterations=iterations,
        actions=actions,
        stop_reason=stop_reason,
    )


def _runtime_snapshot(
    extractor_tracker: TrackingLLMClient | None,
    decider_tracker: TrackingLLMClient | None,
) -> tuple[LLMCallStats, LLMCallStats]:
    extractor = extractor_tracker.snapshot() if extractor_tracker else LLMCallStats()
    decider = decider_tracker.snapshot() if decider_tracker else LLMCallStats()
    return extractor, decider


def _runtime_delta(
    before: tuple[LLMCallStats, LLMCallStats],
    after: tuple[LLMCallStats, LLMCallStats],
    wall_seconds: float,
    llm_cost_per_call_rmb: float,
) -> ModeRuntime:
    before_extractor, before_decider = before
    after_extractor, after_decider = after
    extractor_calls = after_extractor.calls - before_extractor.calls
    decider_calls = after_decider.calls - before_decider.calls
    total_calls = extractor_calls + decider_calls
    return ModeRuntime(
        wall_seconds=wall_seconds,
        extractor_calls=extractor_calls,
        extractor_latency_seconds=after_extractor.latency_seconds
        - before_extractor.latency_seconds,
        decider_calls=decider_calls,
        decider_latency_seconds=after_decider.latency_seconds - before_decider.latency_seconds,
        estimated_cost_rmb=total_calls * llm_cost_per_call_rmb,
    )


def render_ab_markdown(results: list[ABResult]) -> str:
    total_tasks = len(results)
    avg_baseline_unclear = _avg(r.baseline.unclear_rate for r in results)
    avg_agent_unclear = _avg(r.agent.unclear_rate for r in results)
    total_unclear_delta = sum(r.unclear_delta for r in results)
    total_article_delta = sum(r.article_delta for r in results)
    total_abstract_missing_delta = sum(r.abstract_missing_delta for r in results)
    total_contrary_delta = sum(r.contrary_delta for r in results)
    total_hcg_delta = sum(r.high_confidence_grounded_delta for r in results)
    agent_iterations = sum(r.agent.iterations for r in results)
    agent_actions = sum(len(r.agent.actions) for r in results)
    agent_helped = sum(1 for r in results if r.unclear_delta < 0)
    agent_neutral = sum(1 for r in results if r.unclear_delta == 0)
    agent_hurt = sum(1 for r in results if r.unclear_delta > 0)
    contrary_evidence_added = sum(1 for r in results if r.contrary_delta > 0)
    hcg_added_tasks = sum(1 for r in results if r.high_confidence_grounded_delta > 0)
    baseline_controversy_match = sum(
        1
        for r in results
        if r.task.expected_controversy is not None
        and r.baseline.controversy_detected == r.task.expected_controversy
    )
    agent_controversy_match = sum(
        1
        for r in results
        if r.task.expected_controversy is not None
        and r.agent.controversy_detected == r.task.expected_controversy
    )
    labeled_tasks = sum(1 for r in results if r.task.expected_controversy is not None)
    expected_action_results = [
        r for r in results if r.expected_action_taken is not None
    ]
    expected_action_taken_count = sum(
        1 for r in expected_action_results if r.expected_action_taken
    )
    baseline_runtime = _sum_runtime(r.baseline.runtime for r in results)
    agent_runtime = _sum_runtime(r.agent.runtime for r in results)
    runtime_delta = ModeRuntime(
        wall_seconds=agent_runtime.wall_seconds - baseline_runtime.wall_seconds,
        extractor_calls=agent_runtime.extractor_calls - baseline_runtime.extractor_calls,
        extractor_latency_seconds=agent_runtime.extractor_latency_seconds
        - baseline_runtime.extractor_latency_seconds,
        decider_calls=agent_runtime.decider_calls - baseline_runtime.decider_calls,
        decider_latency_seconds=agent_runtime.decider_latency_seconds
        - baseline_runtime.decider_latency_seconds,
        estimated_cost_rmb=agent_runtime.estimated_cost_rmb
        - baseline_runtime.estimated_cost_rmb,
    )
    cost_per_hcg = (
        runtime_delta.estimated_cost_rmb / total_hcg_delta
        if total_hcg_delta > 0
        else None
    )

    lines = [
        "# Agent vs Baseline Comparison",
        "",
        f"**Generated At:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**Tasks:** {total_tasks}",
        "",
        "## What this measures",
        "",
        "For each query the system runs in two modes:",
        "",
        "- **Baseline (Layer 1+2):** single-shot PubMed search -> LLM extraction -> quote grounding. No agent loop.",
        "- **Agent (Layer 3):** the same pipeline wrapped in a ReAct loop with 5 actions (rewrite_query, search_s2, fetch_full_abstract, contrarian_search, stop). The LLM decides per turn whether to gather more evidence or terminate.",
        "",
        "The point of the comparison: does the agent loop actually change outcomes, or is it cargo-cult complexity?",
        "",
        "## Quality-weighted summary (the headline)",
        "",
        f"- Tasks where agent added contrary evidence (contrary count up): **{contrary_evidence_added}/{total_tasks}**",
        f"- Tasks where agent added high-confidence grounded articles: **{hcg_added_tasks}/{total_tasks}**",
        f"- Total contrary delta (agent - baseline): {total_contrary_delta:+d}",
        f"- Total high-confidence grounded delta: {total_hcg_delta:+d}",
        f"- Baseline matched expected_controversy: {baseline_controversy_match}/{labeled_tasks}",
        f"- Agent matched expected_controversy: {agent_controversy_match}/{labeled_tasks}",
        "",
        "## Operational summary",
        "",
        f"- Average baseline unclear rate: {_percent(avg_baseline_unclear)}",
        f"- Average agent unclear rate: {_percent(avg_agent_unclear)}",
        f"- Total unclear delta (agent - baseline): {total_unclear_delta:+d} articles",
        f"- Total article delta (agent - baseline): {total_article_delta:+d} articles",
        f"- Total abstract-missing delta (agent - baseline): {total_abstract_missing_delta:+d} articles",
        f"- Tasks where agent reduced unclear: {agent_helped}/{total_tasks}",
        f"- Tasks where agent made no difference: {agent_neutral}/{total_tasks}",
        f"- Tasks where agent increased unclear: {agent_hurt}/{total_tasks}",
        f"- Total agent iterations: {agent_iterations}",
        f"- Total agent actions executed: {agent_actions}",
        "",
        "## Cost and latency summary",
        "",
        "| Mode | Wall time | Extractor calls | Decider calls | Est. LLM cost |",
        "| --- | ---: | ---: | ---: | ---: |",
        _render_runtime_row("Baseline", baseline_runtime),
        _render_runtime_row("Agent", agent_runtime),
        _render_runtime_row("Agent - baseline", runtime_delta),
        "",
        f"- Incremental estimated cost per added HCG article: {_render_cost(cost_per_hcg)}",
        "- Cost is call-level and approximate; cached calls are still counted as LLM invocations for comparability.",
        "",
    ]
    if expected_action_results:
        lines.extend(
            [
                "## Did the agent pick the expected action?",
                "",
                f"- Tasks with an expected_agent_action label: {len(expected_action_results)}",
                f"- Tasks where the agent took that action at least once: {expected_action_taken_count}/{len(expected_action_results)}",
                "",
            ]
        )

    failure_mode_results: dict[str, list[ABResult]] = {}
    for r in results:
        if r.task.failure_mode:
            failure_mode_results.setdefault(r.task.failure_mode, []).append(r)
    if failure_mode_results:
        lines.extend(
            [
                "## Breakdown by failure mode",
                "",
                "| Failure mode | Tasks | Avg unclear delta | Total contrary delta | Total HCG delta | Expected action taken |",
                "| --- | ---: | ---: | ---: | ---: | --- |",
            ]
        )
        for mode_name in sorted(failure_mode_results):
            bucket = failure_mode_results[mode_name]
            avg_unclear = _avg(r.unclear_delta for r in bucket)
            total_contrary = sum(r.contrary_delta for r in bucket)
            total_hcg = sum(r.high_confidence_grounded_delta for r in bucket)
            expected_action_in_bucket = [
                r for r in bucket if r.expected_action_taken is not None
            ]
            expected_taken_in_bucket = sum(
                1 for r in expected_action_in_bucket if r.expected_action_taken
            )
            expected_str = (
                f"{expected_taken_in_bucket}/{len(expected_action_in_bucket)}"
                if expected_action_in_bucket
                else "n/a"
            )
            lines.append(
                "| "
                f"{mode_name} | "
                f"{len(bucket)} | "
                f"{avg_unclear:+.1f} | "
                f"{total_contrary:+d} | "
                f"{total_hcg:+d} | "
                f"{expected_str} |"
            )
        lines.append("")

    lines.extend(
        [
            "## Per-task comparison",
            "",
            "| Task | Failure mode | Articles | Contrary | HCG | Unclear | Controversy (exp/base/agent) | Iters | LLM calls | Expected action taken |",
            "| --- | --- | --- | --- | --- | --- | --- | ---: | ---: | --- |",
        ]
    )
    for r in results:
        expected_action_str = (
            "n/a"
            if r.expected_action_taken is None
            else ("yes" if r.expected_action_taken else "no")
        )
        lines.append(
            "| "
            f"{r.task.task_id} | "
            f"{r.task.failure_mode or '-'} | "
            f"{r.baseline.article_count}->{r.agent.article_count} | "
            f"{r.baseline.contrary_count}->{r.agent.contrary_count} | "
            f"{r.baseline.high_confidence_grounded_count}->{r.agent.high_confidence_grounded_count} | "
            f"{r.baseline.unclear_count}->{r.agent.unclear_count} | "
            f"{_render_expected(r.task.expected_controversy)} / "
            f"{'yes' if r.baseline.controversy_detected else 'no'} / "
            f"{'yes' if r.agent.controversy_detected else 'no'} | "
            f"{r.agent.iterations} | "
            f"{r.agent.runtime.total_llm_calls} | "
            f"{expected_action_str} |"
        )

    lines.extend(["", "## Per-task agent traces", ""])
    for r in results:
        lines.append(f"### {r.task.task_id}")
        lines.append("")
        lines.append(f"**Query:** `{r.task.query}`")
        if r.task.notes:
            lines.append(f"**Notes:** {r.task.notes}")
        lines.append("")
        if not r.agent.actions:
            lines.append("- Agent took no actions (loop terminated immediately).")
        else:
            for idx, action in enumerate(r.agent.actions, start=1):
                args_str = ", ".join(f"{k}={v}" for k, v in action.args.items()) or "-"
                lines.append(
                    f"{idx}. `{action.type.value}({args_str})` - {_truncate(action.reason, 200)}"
                )
        lines.append("")

    lines.extend(
        [
            "## Limitations",
            "",
            f"- {total_tasks}-task hand-labeled benchmark is too small for statistical claims.",
            "- Baseline and agent share the same extractor + grounding cache, so extraction quality is identical for shared articles.",
            "- Agent value is measured with proxy metrics (controversy match, high-confidence grounded evidence, contrary evidence, and unclear rate), not direct clinical correctness.",
            "- The agent loop adds LLM decider cost per query (~3-5 extra calls). The trade-off is information completeness vs token spend.",
        ]
    )
    return "\n".join(lines) + "\n"


def _avg(values) -> float:
    values = list(values)
    if not values:
        return 0.0
    return sum(values) / len(values)


def _percent(value: float) -> str:
    return f"{value * 100:.0f}%"


def _sum_runtime(values) -> ModeRuntime:
    values = list(values)
    return ModeRuntime(
        wall_seconds=sum(value.wall_seconds for value in values),
        extractor_calls=sum(value.extractor_calls for value in values),
        extractor_latency_seconds=sum(value.extractor_latency_seconds for value in values),
        decider_calls=sum(value.decider_calls for value in values),
        decider_latency_seconds=sum(value.decider_latency_seconds for value in values),
        estimated_cost_rmb=sum(value.estimated_cost_rmb for value in values),
    )


def _render_runtime_row(label: str, runtime: ModeRuntime) -> str:
    return (
        "| "
        f"{label} | "
        f"{_render_seconds(runtime.wall_seconds)} | "
        f"{runtime.extractor_calls:+d} | "
        f"{runtime.decider_calls:+d} | "
        f"{_render_cost(runtime.estimated_cost_rmb)} |"
    )


def _render_seconds(value: float) -> str:
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.1f}s"


def _render_cost(value: float | None) -> str:
    if value is None:
        return "n/a"
    sign = "+" if value > 0 else ""
    return f"{sign}{value:.3f} RMB"


def _render_expected(value: bool | None) -> str:
    if value is True:
        return "yes"
    if value is False:
        return "no"
    return "unknown"


def _truncate(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


if __name__ == "__main__":
    main()
