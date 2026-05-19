from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .controversy import DirectionExtractor, RuleBasedDirectionExtractor, build_controversy_summary
from .cross_source import verify_with_semantic_scholar
from .evidence import assess_articles
from .grounding import GroundingStatus
from .llm_extractor import DEFAULT_MODEL as DEFAULT_LLM_MODEL, build_extractor
from .models import (
    CitationCheck,
    ControversySummary,
    CrossSourceStatus,
    EvidenceAssessment,
    EvidenceLevel,
    SearchAttempt,
)
from .pubmed import PubMedClient
from .semantic_scholar import SemanticScholarClient
from .verification import check_citations


@dataclass(frozen=True)
class BenchmarkTask:
    task_id: str
    query: str
    topic: str
    min_results: int = 3
    expected_controversy: bool | None = None
    notes: str | None = None


@dataclass(frozen=True)
class BenchmarkMetrics:
    retrieved_count: int
    citation_metadata_rate: float
    doi_rate: float
    high_or_medium_evidence_count: int
    fallback_attempts: int
    fallback_used: bool
    coverage_passed: bool
    cross_source_verified_rate: float = 0.0
    cross_source_likely_rate: float = 0.0
    cross_source_unverified_rate: float = 0.0
    cross_source_not_checked_rate: float = 0.0
    supportive_count: int = 0
    contrary_count: int = 0
    unclear_count: int = 0
    unclear_rate: float = 0.0
    controversy_detected: bool = False
    source_mix: dict[str, int] | None = None
    extractor_name: str = "rule_based"
    grounded_quote_total: int = 0
    exact_quote_rate: float = 0.0
    fuzzy_quote_rate: float = 0.0
    hallucinated_quote_rate: float = 0.0


@dataclass(frozen=True)
class BenchmarkResult:
    task: BenchmarkTask
    baseline: BenchmarkMetrics
    improved: BenchmarkMetrics

    @property
    def retrieved_delta(self) -> int:
        return self.improved.retrieved_count - self.baseline.retrieved_count


def main() -> None:
    parser = argparse.ArgumentParser(description="Run benchmark tasks for the literature review agent.")
    parser.add_argument(
        "--tasks",
        type=Path,
        default=Path("benchmarks/tasks.json"),
        help="Path to benchmark task JSON.",
    )
    parser.add_argument("--output", type=Path, default=Path("outputs/benchmark_report.md"))
    parser.add_argument("--max-results", type=int, default=5)
    parser.add_argument("--limit", type=int, default=None, help="Only run the first N tasks.")
    parser.add_argument("--email", default=None, help="Optional email passed to NCBI E-utilities.")
    parser.add_argument("--s2-api-key", default=None, help="Optional Semantic Scholar API key.")
    parser.add_argument(
        "--skip-cross-source-check",
        action="store_true",
        help="Skip Semantic Scholar DOI/title/year cross-source verification.",
    )
    parser.add_argument(
        "--direction-extractor",
        choices=("rule", "llm"),
        default="rule",
        help="Conclusion-direction extractor used when computing controversy metrics.",
    )
    parser.add_argument(
        "--deepseek-api-key",
        default=None,
        help="DeepSeek API key (falls back to DEEPSEEK_API_KEY env var) for --direction-extractor llm.",
    )
    parser.add_argument(
        "--llm-model",
        default=DEFAULT_LLM_MODEL,
        help="Model name for the LLM extractor.",
    )
    args = parser.parse_args()

    tasks = load_tasks(args.tasks)
    if args.limit is not None:
        tasks = tasks[: args.limit]

    client = PubMedClient(email=args.email)
    s2_client = None if args.skip_cross_source_check else SemanticScholarClient(api_key=args.s2_api_key)
    extractor = build_extractor(
        name=args.direction_extractor,
        deepseek_api_key=args.deepseek_api_key,
        llm_model=args.llm_model,
    )
    results = run_benchmark(
        client=client,
        tasks=tasks,
        max_results=args.max_results,
        semantic_scholar_client=s2_client,
        extractor=extractor,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_benchmark_markdown(results), encoding="utf-8")
    print(f"Generated benchmark report: {args.output}")
    print(f"Tasks evaluated: {len(results)}")


def load_tasks(path: Path) -> list[BenchmarkTask]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [
        BenchmarkTask(
            task_id=item["id"],
            query=item["query"],
            topic=item["topic"],
            min_results=item.get("min_results", 3),
            expected_controversy=item.get("expected_controversy"),
            notes=item.get("notes"),
        )
        for item in payload["tasks"]
    ]


def run_benchmark(
    client: PubMedClient,
    tasks: list[BenchmarkTask],
    max_results: int = 5,
    semantic_scholar_client: SemanticScholarClient | None = None,
    extractor: DirectionExtractor | None = None,
) -> list[BenchmarkResult]:
    extractor = extractor or RuleBasedDirectionExtractor()
    results = []
    for task in tasks:
        baseline_articles = client.search_articles(query=task.query, max_results=max_results)
        baseline_checks = check_citations(baseline_articles)
        if semantic_scholar_client is not None:
            baseline_checks = verify_with_semantic_scholar(
                baseline_articles,
                baseline_checks,
                client=semantic_scholar_client,
            )
        baseline_evidence = assess_articles(baseline_articles)

        improved_articles, attempts = client.search_articles_with_fallback(
            query=task.query,
            max_results=max_results,
            min_results=task.min_results,
        )
        improved_checks = check_citations(improved_articles)
        if semantic_scholar_client is not None:
            improved_checks = verify_with_semantic_scholar(
                improved_articles,
                improved_checks,
                client=semantic_scholar_client,
            )
        improved_evidence = assess_articles(improved_articles)

        results.append(
            BenchmarkResult(
                task=task,
                baseline=calculate_metrics(
                    citation_checks=baseline_checks,
                    evidence_assessments=baseline_evidence,
                    articles=baseline_articles,
                    search_attempts=[],
                    min_results=task.min_results,
                    extractor=extractor,
                ),
                improved=calculate_metrics(
                    citation_checks=improved_checks,
                    evidence_assessments=improved_evidence,
                    articles=improved_articles,
                    search_attempts=attempts,
                    min_results=task.min_results,
                    extractor=extractor,
                ),
            )
        )
    return results


def calculate_metrics(
    citation_checks: list[CitationCheck],
    evidence_assessments: list[EvidenceAssessment],
    search_attempts: list[SearchAttempt],
    min_results: int,
    articles: object | None = None,
    extractor: DirectionExtractor | None = None,
) -> BenchmarkMetrics:
    articles = list(articles or [])
    retrieved_count = len(citation_checks)
    verified_count = sum(1 for item in citation_checks if item.verified)
    doi_count = sum(1 for item in citation_checks if item.doi_url)
    cross_source_counts = {
        status: sum(1 for item in citation_checks if item.cross_source_status == status)
        for status in CrossSourceStatus
    }
    high_or_medium = sum(
        1
        for item in evidence_assessments
        if item.level in {EvidenceLevel.HIGH, EvidenceLevel.MEDIUM}
    )
    fallback_attempts = max(len(search_attempts) - 1, 0)
    fallback_used = any(
        attempt.used and attempt.note == "fallback query rewrite"
        for attempt in search_attempts
    )
    extractor = extractor or RuleBasedDirectionExtractor()
    controversy_summary = build_controversy_summary(
        articles=articles,
        evidence_assessments=evidence_assessments,
        extractor=extractor,
    )
    supportive_count = len(controversy_summary.supportive)
    contrary_count = len(controversy_summary.contrary)
    unclear_count = len(controversy_summary.unclear)
    grounding_stats = _grounding_stats(controversy_summary)

    return BenchmarkMetrics(
        retrieved_count=retrieved_count,
        citation_metadata_rate=_safe_rate(verified_count, retrieved_count),
        doi_rate=_safe_rate(doi_count, retrieved_count),
        high_or_medium_evidence_count=high_or_medium,
        fallback_attempts=fallback_attempts,
        fallback_used=fallback_used,
        coverage_passed=retrieved_count >= min_results,
        cross_source_verified_rate=_safe_rate(
            cross_source_counts[CrossSourceStatus.VERIFIED],
            retrieved_count,
        ),
        cross_source_likely_rate=_safe_rate(
            cross_source_counts[CrossSourceStatus.LIKELY_VERIFIED],
            retrieved_count,
        ),
        cross_source_unverified_rate=_safe_rate(
            cross_source_counts[CrossSourceStatus.UNVERIFIED],
            retrieved_count,
        ),
        cross_source_not_checked_rate=_safe_rate(
            cross_source_counts[CrossSourceStatus.NOT_CHECKED],
            retrieved_count,
        ),
        supportive_count=supportive_count,
        contrary_count=contrary_count,
        unclear_count=unclear_count,
        unclear_rate=_safe_rate(unclear_count, retrieved_count),
        controversy_detected=supportive_count > 0 and contrary_count > 0,
        source_mix=controversy_summary.source_counts,
        extractor_name=extractor.name,
        grounded_quote_total=grounding_stats["total"],
        exact_quote_rate=grounding_stats["exact_rate"],
        fuzzy_quote_rate=grounding_stats["fuzzy_rate"],
        hallucinated_quote_rate=grounding_stats["hallucinated_rate"],
    )


def _grounding_stats(summary: ControversySummary) -> dict[str, float]:
    items = (*summary.supportive, *summary.contrary, *summary.unclear)
    grounded = [
        item.extraction.grounding
        for item in items
        if item.extraction is not None
        and item.extraction.grounding is not None
        and item.extraction.grounding.status != GroundingStatus.NOT_APPLICABLE
    ]
    total = len(grounded)
    if total == 0:
        return {"total": 0, "exact_rate": 0.0, "fuzzy_rate": 0.0, "hallucinated_rate": 0.0}
    exact = sum(1 for g in grounded if g.status == GroundingStatus.EXACT)
    fuzzy = sum(1 for g in grounded if g.status == GroundingStatus.FUZZY)
    hallucinated = sum(1 for g in grounded if g.status == GroundingStatus.HALLUCINATED)
    return {
        "total": total,
        "exact_rate": exact / total,
        "fuzzy_rate": fuzzy / total,
        "hallucinated_rate": hallucinated / total,
    }


def render_benchmark_markdown(results: list[BenchmarkResult]) -> str:
    improved_wins = sum(1 for result in results if result.retrieved_delta > 0)
    baseline_coverage = sum(1 for result in results if result.baseline.coverage_passed)
    improved_coverage = sum(1 for result in results if result.improved.coverage_passed)
    improved_controversies = sum(1 for result in results if result.improved.controversy_detected)
    expected_controversy_results = [
        result for result in results if result.task.expected_controversy is True
    ]
    expected_noncontroversy_results = [
        result for result in results if result.task.expected_controversy is False
    ]
    expected_hits = [
        result for result in expected_controversy_results if result.improved.controversy_detected
    ]
    expected_misses = [
        result for result in expected_controversy_results if not result.improved.controversy_detected
    ]
    noncontroversy_false_positives = [
        result for result in expected_noncontroversy_results if result.improved.controversy_detected
    ]
    avg_baseline = _avg(result.baseline.retrieved_count for result in results)
    avg_improved = _avg(result.improved.retrieved_count for result in results)
    avg_delta = _avg(result.retrieved_delta for result in results)

    lines = [
        "# Benchmark Report",
        "",
        f"**Generated At:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**Tasks:** {len(results)}",
        "",
        "## Evaluation Questions",
        "",
        "This benchmark is designed to answer three concrete questions:",
        "",
        "1. Are retrieved citations verifiable across sources?",
        "2. Does query fallback improve retrieval coverage over a naive PubMed baseline?",
        "3. Where does lightweight controversy detection work, and where does it still fail?",
        "",
        "## Summary",
        "",
        f"- Average baseline retrieved articles: {avg_baseline:.2f}",
        f"- Average improved retrieved articles: {avg_improved:.2f}",
        f"- Tasks where fallback improved retrieval count: {improved_wins}/{len(results)}",
        f"- Baseline coverage passed: {baseline_coverage}/{len(results)}",
        f"- Improved coverage passed: {improved_coverage}/{len(results)}",
        f"- Improved cross-source verified rate: {_percent(_avg(result.improved.cross_source_verified_rate for result in results))}",
        f"- Improved cross-source likely verified rate: {_percent(_avg(result.improved.cross_source_likely_rate for result in results))}",
        f"- Improved cross-source unverified rate: {_percent(_avg(result.improved.cross_source_unverified_rate for result in results))}",
        f"- Improved cross-source not checked rate: {_percent(_avg(result.improved.cross_source_not_checked_rate for result in results))}",
        f"- Improved controversy detected: {improved_controversies}/{len(results)}",
        f"- Improved unclear direction rate: {_percent(_avg(result.improved.unclear_rate for result in results))}",
        f"- Improved quote-grounded (exact): {_percent(_avg(result.improved.exact_quote_rate for result in results))}",
        f"- Improved quote-grounded (fuzzy): {_percent(_avg(result.improved.fuzzy_quote_rate for result in results))}",
        f"- Improved quote hallucination rate: {_percent(_avg(result.improved.hallucinated_quote_rate for result in results))}",
        "",
        "## Q1: Citation Verifiability",
        "",
        f"- Verified: {_percent(_avg(result.improved.cross_source_verified_rate for result in results))}",
        f"- Likely verified: {_percent(_avg(result.improved.cross_source_likely_rate for result in results))}",
        f"- Unverified: {_percent(_avg(result.improved.cross_source_unverified_rate for result in results))}",
        f"- Not checked: {_percent(_avg(result.improved.cross_source_not_checked_rate for result in results))}",
        "",
        "Interpretation: `not_checked` usually means Semantic Scholar rate limits or missing cross-source data, not an automatic citation failure.",
        "",
        "## Q2: Retrieval Improvement Over Naive Baseline",
        "",
        f"- Average retrieval delta: {avg_delta:+.2f} articles per task",
        f"- Tasks improved by fallback: {improved_wins}/{len(results)}",
        f"- Coverage pass delta: {improved_coverage - baseline_coverage:+d} tasks",
        "",
        "Interpretation: baseline uses the original natural-language PubMed query; improved retrieval uses query fallback when needed.",
        "",
        "## Q3: Controversy Detection Behavior",
        "",
        f"- Expected controversial tasks detected: {len(expected_hits)}/{len(expected_controversy_results)}",
        f"- Expected controversial tasks missed: {len(expected_misses)}/{len(expected_controversy_results)}",
        f"- Expected non-controversial tasks flagged: {len(noncontroversy_false_positives)}/{len(expected_noncontroversy_results)}",
        "",
        "**Detected expected controversies:**",
        "",
        *_render_task_list(expected_hits, empty="None."),
        "",
        "**Missed expected controversies or weak cases:**",
        "",
        *_render_task_list(expected_misses, empty="None."),
        "",
        "**Potential false positives on expected non-controversial tasks:**",
        "",
        *_render_task_list(noncontroversy_false_positives, empty="None."),
        "",
        "Interpretation: this rule-based extractor is intentionally lightweight. Misses often indicate abstracts with nuanced wording, while false positives can occur when a well-supported intervention is compared against multiple intensities or endpoints.",
        "",
        "## Task Results",
        "",
        "| Task | Topic | Expected Controversy | Baseline Retrieved | Improved Retrieved | Delta | Fallback Used | Citation Metadata | DOI Rate | Cross-source Verified | Likely | Unverified | Not Checked | Supportive | Contrary | Unclear | Controversy | Source Mix | Extractor | High/Medium Evidence | Quote Exact | Quote Fuzzy | Quote Hallucinated |",
        "| --- | --- | --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | ---: | ---: | ---: | ---: |",
    ]

    for result in results:
        lines.append(
            "| "
            f"{result.task.task_id} | "
            f"{result.task.topic} | "
            f"{_render_expected(result.task.expected_controversy)} | "
            f"{result.baseline.retrieved_count} | "
            f"{result.improved.retrieved_count} | "
            f"{result.retrieved_delta:+d} | "
            f"{'yes' if result.improved.fallback_used else 'no'} | "
            f"{_percent(result.improved.citation_metadata_rate)} | "
            f"{_percent(result.improved.doi_rate)} | "
            f"{_percent(result.improved.cross_source_verified_rate)} | "
            f"{_percent(result.improved.cross_source_likely_rate)} | "
            f"{_percent(result.improved.cross_source_unverified_rate)} | "
            f"{_percent(result.improved.cross_source_not_checked_rate)} | "
            f"{result.improved.supportive_count} | "
            f"{result.improved.contrary_count} | "
            f"{result.improved.unclear_count} | "
            f"{'yes' if result.improved.controversy_detected else 'no'} | "
            f"{_render_source_mix(result.improved.source_mix)} | "
            f"{result.improved.extractor_name} | "
            f"{result.improved.high_or_medium_evidence_count} | "
            f"{_percent(result.improved.exact_quote_rate)} | "
            f"{_percent(result.improved.fuzzy_quote_rate)} | "
            f"{_percent(result.improved.hallucinated_quote_rate)} |"
        )

    lines.extend(
        [
            "",
            "## Metric Notes",
            "",
            "- Baseline uses the original PubMed query only.",
            "- Improved uses PubMed query fallback when the original query returns too few results.",
            "- Citation metadata rate checks whether PMID, title, journal, and year are present.",
            "- DOI rate checks whether a DOI was found and converted to a DOI resolver URL.",
            "- Cross-source rates compare PubMed metadata against Semantic Scholar when cross-source checks are enabled.",
            "- Controversy is flagged when both supportive and contrary evidence are detected by the configured extractor.",
            "- Quote exact/fuzzy/hallucinated rates measure whether an extractor's `supporting_quote` is grounded in the source abstract; rule-based extractors do not produce quotes, so these rates are 0% for them.",
            "- This benchmark evaluates retrieval reliability and metadata quality, not clinical correctness.",
        ]
    )

    return "\n".join(lines) + "\n"


def _safe_rate(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator


def _percent(value: float) -> str:
    return f"{value * 100:.0f}%"


def _avg(values: object) -> float:
    values = list(values)
    if not values:
        return 0.0
    return sum(values) / len(values)


def _render_source_mix(source_mix: dict[str, int] | None) -> str:
    if not source_mix:
        return "none"
    return ", ".join(f"{source}:{count}" for source, count in sorted(source_mix.items()))


def _render_expected(expected: bool | None) -> str:
    if expected is True:
        return "yes"
    if expected is False:
        return "no"
    return "unknown"


def _render_task_list(results: list[BenchmarkResult], empty: str) -> list[str]:
    if not results:
        return [f"- {empty}"]
    return [
        (
            f"- `{result.task.task_id}` ({result.task.topic}): "
            f"{result.improved.supportive_count} supportive, "
            f"{result.improved.contrary_count} contrary, "
            f"{result.improved.unclear_count} unclear. "
            f"{result.task.notes or 'No task note.'}"
        )
        for result in results
    ]


if __name__ == "__main__":
    main()
