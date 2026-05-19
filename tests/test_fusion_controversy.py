from med_review_agent.controversy import (
    DirectionExtraction,
    build_controversy_summary,
    classify_direction,
)
from med_review_agent.evidence import assess_articles
from med_review_agent.fusion import deduplicate_articles, enrich_with_semantic_scholar
from med_review_agent.models import Article, ConclusionDirection, SearchAttempt
from med_review_agent.report import build_review_report, render_markdown
from med_review_agent.semantic_scholar import SemanticScholarPaper
from med_review_agent.verification import check_citations


class FakeSemanticScholarClient:
    def search(self, query: str, limit: int) -> list[SemanticScholarPaper]:
        return [
            SemanticScholarPaper(
                title="Exercise therapy improves knee osteoarthritis pain",
                year=2024,
                doi="10.1000/s2",
                url="https://www.semanticscholar.org/paper/s2",
                paper_id="s2-paper",
                venue="Example Venue",
                abstract="Exercise therapy improved pain outcomes.",
                publication_types=("JournalArticle",),
            )
        ]


def test_deduplicate_articles_uses_doi_and_title_similarity() -> None:
    pubmed = Article(
        pmid="1",
        title="Exercise therapy for knee osteoarthritis pain.",
        year="2024",
        doi="10.1000/example",
    )
    s2_same_doi = Article(
        pmid="S2:abc",
        title="Exercise therapy for knee osteoarthritis pain",
        year="2024",
        doi="10.1000/example",
        source="Semantic Scholar",
    )
    s2_same_title = Article(
        pmid="S2:def",
        title="Exercise therapy for knee osteoarthritis pain",
        year="2024",
        source="Semantic Scholar",
    )

    deduped = deduplicate_articles([pubmed, s2_same_doi, s2_same_title])

    assert deduped == [pubmed]


def test_enrich_with_semantic_scholar_adds_unique_s2_articles() -> None:
    articles, attempts = enrich_with_semantic_scholar(
        query="exercise knee pain",
        articles=[],
        client=FakeSemanticScholarClient(),
        max_results=1,
        min_results=3,
    )

    assert len(articles) == 1
    assert articles[0].source == "Semantic Scholar"
    assert attempts == [
        SearchAttempt(
            source="Semantic Scholar",
            query="exercise knee pain",
            result_count=1,
            used=True,
            note="multi-source enrichment added 1 unique articles",
        )
    ]


def test_classify_direction_detects_supportive_and_contrary_text() -> None:
    supportive, _ = classify_direction(
        Article(
            pmid="1",
            title="Exercise therapy improves pain",
            abstract="The intervention reduced pain.",
        )
    )
    contrary, _ = classify_direction(
        Article(
            pmid="2",
            title="Exercise therapy trial",
            abstract="The intervention did not improve pain.",
        )
    )

    assert supportive == ConclusionDirection.SUPPORTIVE
    assert contrary == ConclusionDirection.CONTRARY


def test_report_renders_controversy_snapshot() -> None:
    articles = [
        Article(
            pmid="1",
            title="Exercise therapy improves pain",
            journal="Journal",
            year="2024",
            abstract="Exercise improved pain.",
        )
    ]
    evidence = assess_articles(articles)
    report = build_review_report(
        query="exercise pain",
        articles=articles,
        citation_checks=check_citations(articles),
        evidence_assessments=evidence,
        controversy_summary=build_controversy_summary(articles, evidence),
    )

    markdown = render_markdown(report)

    assert "## Controversy Snapshot" in markdown
    assert "Supportive evidence: 1" in markdown
    assert "Source mix: PubMed: 1" in markdown


def test_controversy_summary_accepts_pluggable_extractor() -> None:
    class FakeExtractor:
        name = "fake"

        def extract(self, article: Article) -> DirectionExtraction:
            return DirectionExtraction(
                direction=ConclusionDirection.CONTRARY,
                reason="forced contrary",
                extractor=self.name,
            )

    articles = [
        Article(
            pmid="1",
            title="Exercise therapy improves pain",
            abstract="Exercise improved pain.",
        )
    ]

    summary = build_controversy_summary(
        articles=articles,
        evidence_assessments=assess_articles(articles),
        extractor=FakeExtractor(),
    )

    assert len(summary.contrary) == 1
    assert summary.contrary[0].reason == "forced contrary (extractor: fake)"
