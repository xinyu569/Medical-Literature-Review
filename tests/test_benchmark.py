from med_review_agent.benchmark import (
    BenchmarkTask,
    calculate_metrics,
    render_benchmark_markdown,
)
from med_review_agent.evidence import assess_evidence
from med_review_agent.models import SearchAttempt
from med_review_agent.pubmed import parse_pubmed_xml
from med_review_agent.verification import check_citation


def test_calculate_metrics_counts_metadata_and_fallback() -> None:
    article = parse_pubmed_xml(
        b"""<PubmedArticleSet>
          <PubmedArticle>
            <MedlineCitation>
              <PMID>12345</PMID>
              <Article>
                <Journal>
                  <JournalIssue><PubDate><Year>2024</Year></PubDate></JournalIssue>
                  <Title>Journal</Title>
                </Journal>
                <ArticleTitle>Title</ArticleTitle>
                <PublicationTypeList>
                  <PublicationType>Randomized Controlled Trial</PublicationType>
                </PublicationTypeList>
              </Article>
            </MedlineCitation>
            <PubmedData>
              <ArticleIdList>
                <ArticleId IdType="doi">10.1000/example</ArticleId>
              </ArticleIdList>
            </PubmedData>
          </PubmedArticle>
        </PubmedArticleSet>"""
    )[0]

    metrics = calculate_metrics(
        citation_checks=[check_citation(article)],
        evidence_assessments=[assess_evidence(article)],
        articles=[article],
        search_attempts=[
            SearchAttempt("PubMed", "original", 0, False, "original query"),
            SearchAttempt("PubMed", "fallback", 1, True, "fallback query rewrite"),
        ],
        min_results=1,
    )

    assert metrics.retrieved_count == 1
    assert metrics.citation_metadata_rate == 1.0
    assert metrics.doi_rate == 1.0
    assert metrics.high_or_medium_evidence_count == 1
    assert metrics.fallback_attempts == 1
    assert metrics.fallback_used is True
    assert metrics.coverage_passed is True
    assert metrics.cross_source_not_checked_rate == 1.0
    assert metrics.supportive_count == 0
    assert metrics.unclear_count == 1
    assert metrics.extractor_name == "rule_based"


def test_render_benchmark_markdown_summarizes_results() -> None:
    from med_review_agent.benchmark import BenchmarkMetrics, BenchmarkResult

    result = BenchmarkResult(
        task=BenchmarkTask(
            "task_1",
            "example query",
            "example topic",
            min_results=1,
            expected_controversy=True,
            notes="Expected to have mixed evidence.",
        ),
        baseline=BenchmarkMetrics(0, 0.0, 0.0, 0, 0, False, False),
        improved=BenchmarkMetrics(
            retrieved_count=1,
            citation_metadata_rate=1.0,
            doi_rate=1.0,
            high_or_medium_evidence_count=1,
            fallback_attempts=1,
            fallback_used=True,
            coverage_passed=True,
            cross_source_verified_rate=1.0,
            supportive_count=1,
            contrary_count=1,
            controversy_detected=True,
            source_mix={"PubMed": 1},
        ),
    )

    markdown = render_benchmark_markdown([result])

    assert "# Benchmark Report" in markdown
    assert "task_1" in markdown
    assert "+1" in markdown
    assert "Fallback Used" in markdown
    assert "Cross-source Verified" in markdown
    assert "Controversy" in markdown
    assert "PubMed:1" in markdown
    assert "## Evaluation Questions" in markdown
    assert "## Q1: Citation Verifiability" in markdown
    assert "## Q2: Retrieval Improvement Over Naive Baseline" in markdown
    assert "## Q3: Controversy Detection Behavior" in markdown
    assert "Expected controversial tasks detected" in markdown
