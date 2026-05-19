from __future__ import annotations

import argparse
from pathlib import Path

from .cross_source import verify_with_semantic_scholar
from .controversy import build_controversy_summary
from .evidence import assess_articles
from .fusion import enrich_with_semantic_scholar
from .llm_extractor import DEFAULT_MODEL as DEFAULT_LLM_MODEL, build_extractor
from .pubmed import PubMedClient
from .report import build_review_report, render_markdown
from .verification import check_citations
from .semantic_scholar import SemanticScholarClient


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a PubMed-based medical literature review.")
    parser.add_argument("query", help="Medical literature search query.")
    parser.add_argument("--max-results", type=int, default=10, help="Maximum PubMed articles to retrieve.")
    parser.add_argument(
        "--min-results",
        type=int,
        default=3,
        help="Trigger query fallback until at least this many unique PubMed articles are found.",
    )
    parser.add_argument(
        "--no-fallback",
        action="store_true",
        help="Disable query rewriting fallback and use the original query only.",
    )
    parser.add_argument("--email", default=None, help="Optional email passed to NCBI E-utilities.")
    parser.add_argument("--s2-api-key", default=None, help="Optional Semantic Scholar API key.")
    parser.add_argument(
        "--s2-enrichment-results",
        type=int,
        default=5,
        help="Maximum Semantic Scholar papers to consider for multi-source controversy enrichment.",
    )
    parser.add_argument(
        "--skip-s2-enrichment",
        action="store_true",
        help="Skip Semantic Scholar search enrichment for controversy analysis.",
    )
    parser.add_argument(
        "--skip-cross-source-check",
        action="store_true",
        help="Skip Semantic Scholar DOI/title/year cross-source verification.",
    )
    parser.add_argument(
        "--direction-extractor",
        choices=("rule", "llm"),
        default="rule",
        help="Conclusion-direction extractor for controversy analysis.",
    )
    parser.add_argument(
        "--deepseek-api-key",
        default=None,
        help="DeepSeek API key (falls back to DEEPSEEK_API_KEY env var) for --direction-extractor llm.",
    )
    parser.add_argument(
        "--llm-model",
        default=DEFAULT_LLM_MODEL,
        help="Model name for the LLM extractor (DeepSeek chat-completions compatible).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Markdown output path. Defaults to outputs/<slug>.md.",
    )
    args = parser.parse_args()

    output_path = args.output or Path("outputs") / f"{_slugify(args.query)}.md"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    client = PubMedClient(email=args.email)
    if args.no_fallback:
        articles = client.search_articles(query=args.query, max_results=args.max_results)
        search_attempts = []
    else:
        articles, search_attempts = client.search_articles_with_fallback(
            query=args.query,
            max_results=args.max_results,
            min_results=args.min_results,
        )
    s2_client = SemanticScholarClient(api_key=args.s2_api_key)
    if not args.skip_s2_enrichment:
        articles, s2_attempts = enrich_with_semantic_scholar(
            query=args.query,
            articles=articles,
            client=s2_client,
            max_results=args.s2_enrichment_results,
            min_results=args.min_results,
        )
        search_attempts.extend(s2_attempts)

    citation_checks = check_citations(articles)
    if not args.skip_cross_source_check:
        citation_checks = verify_with_semantic_scholar(
            articles=articles,
            citation_checks=citation_checks,
            client=s2_client,
        )
    evidence_assessments = assess_articles(articles)
    controversy_summary = build_controversy_summary(
        articles,
        evidence_assessments,
        extractor=build_extractor(
            args.direction_extractor,
            deepseek_api_key=args.deepseek_api_key,
            llm_model=args.llm_model,
        ),
    )
    report = build_review_report(
        query=args.query,
        articles=articles,
        citation_checks=citation_checks,
        evidence_assessments=evidence_assessments,
        search_attempts=search_attempts,
        controversy_summary=controversy_summary,
    )
    output_path.write_text(render_markdown(report), encoding="utf-8")

    print(f"Generated report: {output_path}")
    print(f"Articles retrieved: {len(articles)}")


def _slugify(value: str) -> str:
    slug = "".join(char.lower() if char.isalnum() else "-" for char in value)
    slug = "-".join(part for part in slug.split("-") if part)
    return slug[:80] or "medical-review"


if __name__ == "__main__":
    main()
