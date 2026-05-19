from med_review_agent.cross_source import apply_cross_source_check
from med_review_agent.cross_source import verify_with_semantic_scholar
from med_review_agent.models import Article, CrossSourceStatus
from med_review_agent.semantic_scholar import SemanticScholarPaper, SemanticScholarRateLimitError
from med_review_agent.verification import check_citation


def test_cross_source_verified_when_doi_title_and_year_match() -> None:
    article = Article(
        pmid="1",
        title="Exercise therapy for knee osteoarthritis pain.",
        journal="Journal",
        year="2024",
        doi="10.1000/example",
    )
    paper = SemanticScholarPaper(
        title="Exercise therapy for knee osteoarthritis pain.",
        year=2024,
        doi="10.1000/example",
        url="https://www.semanticscholar.org/paper/example",
    )

    result = apply_cross_source_check(article, check_citation(article), paper)

    assert result.cross_source_status == CrossSourceStatus.VERIFIED
    assert result.verification_level == "verified"


def test_cross_source_verified_with_lightweight_title_similarity() -> None:
    article = Article(
        pmid="1",
        title="Effects of beta-blocker therapy on non-small-cell lung cancer outcomes.",
        journal="Journal",
        year="2024",
        doi="10.1000/example",
    )
    paper = SemanticScholarPaper(
        title="Effects of β blocker therapy on non small cell lung cancer outcomes",
        year=2024,
        doi="10.1000/example",
        url=None,
    )

    result = apply_cross_source_check(article, check_citation(article), paper)

    assert result.cross_source_status == CrossSourceStatus.VERIFIED


def test_cross_source_likely_verified_when_doi_matches_and_title_is_similar() -> None:
    article = Article(
        pmid="1",
        title="Effect of high-intensity strength training on knee pain.",
        journal="Journal",
        year="2024",
        doi="10.1000/example",
    )
    paper = SemanticScholarPaper(
        title="Effects of high intensity strength training on knee pain",
        year=2023,
        doi="10.1000/example",
        url=None,
    )

    result = apply_cross_source_check(article, check_citation(article), paper)

    assert result.cross_source_status == CrossSourceStatus.LIKELY_VERIFIED
    assert result.verification_level == "likely_verified"


def test_cross_source_unverified_when_doi_mismatch() -> None:
    article = Article(
        pmid="1",
        title="Exercise therapy for knee osteoarthritis pain.",
        journal="Journal",
        year="2024",
        doi="10.1000/example",
    )
    paper = SemanticScholarPaper(
        title="Exercise therapy for knee osteoarthritis pain.",
        year=2024,
        doi="10.1000/other",
        url=None,
    )

    result = apply_cross_source_check(article, check_citation(article), paper)

    assert result.cross_source_status == CrossSourceStatus.UNVERIFIED
    assert result.verification_level == "unverified"


def test_cross_source_unverified_when_semantic_scholar_missing() -> None:
    article = Article(
        pmid="1",
        title="Exercise therapy for knee osteoarthritis pain.",
        journal="Journal",
        year="2024",
        doi="10.1000/example",
    )

    result = apply_cross_source_check(article, check_citation(article), None)

    assert result.cross_source_status == CrossSourceStatus.UNVERIFIED
    assert "did not return" in result.cross_source_reason


def test_cross_source_rate_limit_is_not_checked_instead_of_crashing() -> None:
    class RateLimitedClient:
        def find_by_doi(self, doi: str) -> None:
            raise SemanticScholarRateLimitError("limited")

        def find_by_title(self, title: str) -> None:
            raise SemanticScholarRateLimitError("limited")

    article = Article(
        pmid="1",
        title="Exercise therapy for knee osteoarthritis pain.",
        journal="Journal",
        year="2024",
        doi="10.1000/example",
    )

    result = verify_with_semantic_scholar(
        articles=[article],
        citation_checks=[check_citation(article)],
        client=RateLimitedClient(),
    )[0]

    assert result.cross_source_status == CrossSourceStatus.NOT_CHECKED
    assert "rate limit" in result.cross_source_reason
