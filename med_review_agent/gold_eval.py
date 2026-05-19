from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .controversy import DirectionExtractor, RuleBasedDirectionExtractor, build_controversy_summary
from .grounding import GroundingStatus
from .llm_extractor import DEFAULT_MODEL as DEFAULT_LLM_MODEL, build_extractor
from .models import Article, ConclusionDirection, ControversyItem, ControversySummary


@dataclass(frozen=True)
class GoldTask:
    task_id: str
    query: str
    expected_controversy: bool
    supportive_pmids: set[str]
    contrary_pmids: set[str]
    unclear_pmids: set[str]
    notes: str | None = None


@dataclass(frozen=True)
class GoldTaskResult:
    task: GoldTask
    predicted_controversy: bool
    direction_accuracy: float | None
    true_positive: bool
    false_positive: bool
    false_negative: bool
    predicted_supportive: set[str]
    predicted_contrary: set[str]
    predicted_unclear: set[str]
    article_count: int = 0
    grounding_counts: Counter = field(default_factory=Counter)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate controversy detection against a small gold benchmark.")
    parser.add_argument("--gold", type=Path, default=Path("benchmarks/gold_controversy.json"))
    parser.add_argument("--demo-report", type=Path, default=Path("outputs/demo_omega3_cardiovascular.md"))
    parser.add_argument("--output", type=Path, default=Path("outputs/gold_controversy_eval.md"))
    parser.add_argument(
        "--direction-extractor",
        choices=("rule", "llm"),
        default="rule",
        help="Conclusion-direction extractor under evaluation.",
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

    tasks = load_gold_tasks(args.gold)
    articles_by_task = build_gold_articles(tasks=tasks, demo_report=args.demo_report)
    extractor = build_extractor(
        name=args.direction_extractor,
        deepseek_api_key=args.deepseek_api_key,
        llm_model=args.llm_model,
    )
    results = [
        evaluate_task(
            task=task,
            articles=articles_by_task.get(task.task_id, []),
            extractor=extractor,
        )
        for task in tasks
    ]

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_gold_eval_markdown(results), encoding="utf-8")
    print(f"Generated gold controversy evaluation: {args.output}")
    print(f"Tasks evaluated: {len(results)}")


def load_gold_tasks(path: Path) -> list[GoldTask]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [
        GoldTask(
            task_id=item["id"],
            query=item["query"],
            expected_controversy=item["expected_controversy"],
            supportive_pmids=set(item.get("supportive_pmids", [])),
            contrary_pmids=set(item.get("contrary_pmids", [])),
            unclear_pmids=set(item.get("unclear_pmids", [])),
            notes=item.get("notes"),
        )
        for item in payload["tasks"]
    ]


def build_gold_articles(tasks: list[GoldTask], demo_report: Path) -> dict[str, list[Article]]:
    articles_by_task: dict[str, list[Article]] = {}
    for task in tasks:
        if task.task_id == "omega3_cardiovascular":
            articles_by_task[task.task_id] = parse_articles_from_report(demo_report)
        elif task.task_id == "oa_exercise":
            articles_by_task[task.task_id] = [
                Article(
                    pmid="33666347",
                    title="Effects of exercise on knee osteoarthritis: A systematic review.",
                    abstract="Exercise was effective and improved pain outcomes.",
                ),
                Article(
                    pmid="35881705",
                    title="The Benefits of Adding Manual Therapy to Exercise Therapy for Improving Pain and Function.",
                    abstract="The intervention showed benefit for pain and function.",
                ),
                Article(
                    pmid="33591346",
                    title="Effect of High-Intensity Strength Training on Knee Pain.",
                    abstract="The trial found no significant difference in the primary pain outcome.",
                ),
            ]
        elif task.task_id == "cbt_insomnia":
            articles_by_task[task.task_id] = [
                Article(
                    pmid="CBT1",
                    title="Cognitive behavioral therapy for insomnia improves sleep outcomes.",
                    abstract="CBT-I improved insomnia severity and sleep quality.",
                ),
                Article(
                    pmid="CBT2",
                    title="Digital cognitive behavioral therapy for insomnia is beneficial.",
                    abstract="The intervention was effective for adult insomnia symptoms.",
                ),
            ]
        elif task.task_id == "low_carb_diabetes":
            articles_by_task[task.task_id] = [
                Article(
                    pmid="LCD1",
                    title="Low carbohydrate diet improves glycemic control in type 2 diabetes.",
                    abstract="Low carbohydrate diets reduced HbA1c in short-term follow-up.",
                ),
                Article(
                    pmid="LCD2",
                    title="Long-term effects of low carbohydrate diets remain uncertain.",
                    abstract="Benefits decreased over time and adherence varied across studies.",
                ),
            ]
        elif task.task_id == "resistance_training_sarcopenia":
            articles_by_task[task.task_id] = [
                Article(
                    pmid="RT1",
                    title="Resistance training improves muscle strength in older adults with sarcopenia.",
                    abstract="Resistance training improved strength and physical performance.",
                ),
                Article(
                    pmid="RT2",
                    title="Progressive resistance exercise is beneficial for sarcopenia.",
                    abstract="The intervention increased muscle strength.",
                ),
            ]
    return articles_by_task


def parse_articles_from_report(path: Path) -> list[Article]:
    text = path.read_text(encoding="utf-8")
    articles: list[Article] = []
    sections = text.split("\n### ")[1:]
    for section in sections:
        title = section.splitlines()[0].strip()
        pmid = _extract_field(section, "- Reference ID: [", "]")
        abstract = section.split("**Abstract excerpt**", 1)[1].strip() if "**Abstract excerpt**" in section else ""
        if pmid:
            articles.append(Article(pmid=pmid, title=title, abstract=abstract))
    return articles


def evaluate_task(
    task: GoldTask,
    articles: list[Article],
    extractor: DirectionExtractor | None = None,
) -> GoldTaskResult:
    summary = build_controversy_summary(
        articles=articles,
        evidence_assessments=[],
        extractor=extractor or RuleBasedDirectionExtractor(),
    )
    predicted_supportive = _pmids(summary.supportive)
    predicted_contrary = _pmids(summary.contrary)
    predicted_unclear = _pmids(summary.unclear)
    predicted_controversy = bool(predicted_supportive and predicted_contrary)
    labeled_pmids = task.supportive_pmids | task.contrary_pmids | task.unclear_pmids
    direction_accuracy = _direction_accuracy(
        task=task,
        predicted_supportive=predicted_supportive,
        predicted_contrary=predicted_contrary,
        predicted_unclear=predicted_unclear,
        labeled_pmids=labeled_pmids,
    )
    grounding_counts = _count_grounding(summary)
    return GoldTaskResult(
        task=task,
        predicted_controversy=predicted_controversy,
        direction_accuracy=direction_accuracy,
        true_positive=task.expected_controversy and predicted_controversy,
        false_positive=(not task.expected_controversy) and predicted_controversy,
        false_negative=task.expected_controversy and not predicted_controversy,
        predicted_supportive=predicted_supportive,
        predicted_contrary=predicted_contrary,
        predicted_unclear=predicted_unclear,
        article_count=len(articles),
        grounding_counts=grounding_counts,
    )


def _count_grounding(summary: ControversySummary) -> Counter:
    counts: Counter = Counter()
    for item in (*summary.supportive, *summary.contrary, *summary.unclear):
        status = _item_grounding_status(item)
        counts[status] += 1
    return counts


def _item_grounding_status(item: ControversyItem) -> GroundingStatus:
    extraction = item.extraction
    if extraction is None or extraction.grounding is None:
        return GroundingStatus.NOT_APPLICABLE
    return extraction.grounding.status


def render_gold_eval_markdown(results: list[GoldTaskResult]) -> str:
    labeled_results = [result for result in results if result.direction_accuracy is not None]
    accuracy = _avg(result.direction_accuracy for result in labeled_results)
    expected_positive = sum(1 for result in results if result.task.expected_controversy)
    predicted_positive = sum(1 for result in results if result.predicted_controversy)
    true_positive = sum(1 for result in results if result.true_positive)
    precision = true_positive / predicted_positive if predicted_positive else 0.0
    recall = true_positive / expected_positive if expected_positive else 0.0

    grounding_totals = _aggregate_grounding(results)
    total_items = sum(grounding_totals.values())
    quoted_items = total_items - grounding_totals[GroundingStatus.NOT_APPLICABLE]
    exact_rate = _rate(grounding_totals[GroundingStatus.EXACT], total_items)
    fuzzy_rate = _rate(grounding_totals[GroundingStatus.FUZZY], total_items)
    hallucinated_rate = _rate(grounding_totals[GroundingStatus.HALLUCINATED], total_items)
    no_quote_rate = _rate(grounding_totals[GroundingStatus.NOT_APPLICABLE], total_items)
    grounded_rate = _rate(
        grounding_totals[GroundingStatus.EXACT] + grounding_totals[GroundingStatus.FUZZY],
        total_items,
    )

    lines = [
        "# Gold Controversy Evaluation",
        "",
        f"**Generated At:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"**Tasks:** {len(results)}",
        "",
        "## Summary",
        "",
        f"- Controversy precision: {_percent(precision)}",
        f"- Controversy recall: {_percent(recall)}",
        f"- Direction accuracy on PMID-labeled tasks: {_percent(accuracy)}",
        "",
        "## Quote Grounding",
        "",
        f"- Articles evaluated: {total_items}",
        f"- Items with a quote: {quoted_items}/{total_items}",
        f"- Grounded quote rate (exact + fuzzy): {_percent(grounded_rate)}",
        f"- Exact quote rate: {_percent(exact_rate)}",
        f"- Fuzzy quote rate: {_percent(fuzzy_rate)}",
        f"- Hallucinated quote rate: {_percent(hallucinated_rate)}",
        f"- No-quote rate: {_percent(no_quote_rate)}",
        "",
        "Interpretation: hallucinated quotes are LLM outputs whose supporting quote could not be located in the source abstract; the extractor halves their confidence, which downstream demotes the direction to UNCLEAR when confidence falls below 0.4.",
        "",
        "## Task Results",
        "",
        "| Task | Expected Controversy | Predicted Controversy | Direction Accuracy | Pred Supportive | Pred Contrary | Pred Unclear | Grounding (exact/fuzzy/hall/none) | Notes |",
        "| --- | --- | --- | ---: | --- | --- | --- | --- | --- |",
    ]
    for result in results:
        lines.append(
            "| "
            f"{result.task.task_id} | "
            f"{'yes' if result.task.expected_controversy else 'no'} | "
            f"{'yes' if result.predicted_controversy else 'no'} | "
            f"{_percent(result.direction_accuracy) if result.direction_accuracy is not None else 'n/a'} | "
            f"{_render_pmids(result.predicted_supportive)} | "
            f"{_render_pmids(result.predicted_contrary)} | "
            f"{_render_pmids(result.predicted_unclear)} | "
            f"{_render_grounding_cell(result.grounding_counts)} | "
            f"{result.task.notes or ''} |"
        )
    lines.extend(
        [
            "",
            "## Limitations",
            "",
            "- This is a deliberately small hand-labeled benchmark, intended to reduce demo risk rather than provide clinical-grade validation.",
            "- Some tasks only label controversy presence, not PMID-level directions, so direction accuracy is computed only where PMID labels exist.",
            "- Rule-based direction extraction remains interpretable but brittle for conditional or nuanced medical conclusions; it also produces no supporting quotes, so all grounding rates collapse to 100% no-quote.",
            "- Grounding fuzzy matches use a 0.85 token-overlap threshold on a windowed scan; they are a heuristic, not semantic entailment.",
        ]
    )
    return "\n".join(lines) + "\n"


def _aggregate_grounding(results: list[GoldTaskResult]) -> Counter:
    totals: Counter = Counter()
    for result in results:
        totals.update(result.grounding_counts)
    for status in GroundingStatus:
        totals.setdefault(status, 0)
    return totals


def _rate(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 0.0
    return numerator / denominator


def _render_grounding_cell(counts: Counter) -> str:
    if not counts:
        return "-"
    return (
        f"{counts[GroundingStatus.EXACT]}/"
        f"{counts[GroundingStatus.FUZZY]}/"
        f"{counts[GroundingStatus.HALLUCINATED]}/"
        f"{counts[GroundingStatus.NOT_APPLICABLE]}"
    )


def _direction_accuracy(
    task: GoldTask,
    predicted_supportive: set[str],
    predicted_contrary: set[str],
    predicted_unclear: set[str],
    labeled_pmids: set[str],
) -> float | None:
    if not labeled_pmids:
        return None
    correct = 0
    for pmid in labeled_pmids:
        if pmid in task.supportive_pmids and pmid in predicted_supportive:
            correct += 1
        elif pmid in task.contrary_pmids and pmid in predicted_contrary:
            correct += 1
        elif pmid in task.unclear_pmids and pmid in predicted_unclear:
            correct += 1
    return correct / len(labeled_pmids)


def _extract_field(text: str, prefix: str, suffix: str) -> str | None:
    if prefix not in text:
        return None
    value = text.split(prefix, 1)[1]
    return value.split(suffix, 1)[0]


def _pmids(items: object) -> set[str]:
    return {item.pmid for item in items}


def _render_pmids(pmids: set[str]) -> str:
    return ", ".join(sorted(pmids)) if pmids else "-"


def _avg(values: object) -> float:
    values = list(values)
    if not values:
        return 0.0
    return sum(values) / len(values)


def _percent(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.0f}%"


if __name__ == "__main__":
    main()

