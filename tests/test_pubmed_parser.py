from med_review_agent.evidence import assess_evidence
from med_review_agent.models import EvidenceLevel
import pytest

from med_review_agent.pubmed import (
    PubMedTransientError,
    _read_url,
    build_query_candidates,
    parse_pubmed_xml,
)
from med_review_agent.report import build_review_report, render_markdown
from med_review_agent.verification import check_citation


def test_parse_pubmed_xml_extracts_core_fields() -> None:
    xml = b"""<?xml version="1.0"?>
    <PubmedArticleSet>
      <PubmedArticle>
        <MedlineCitation>
          <PMID>12345</PMID>
          <Article>
            <Journal>
              <JournalIssue><PubDate><Year>2024</Year></PubDate></JournalIssue>
              <Title>Journal of Useful Tests</Title>
            </Journal>
            <ArticleTitle>Exercise therapy for knee osteoarthritis pain.</ArticleTitle>
            <Abstract><AbstractText>Exercise improved pain outcomes.</AbstractText></Abstract>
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
    </PubmedArticleSet>
    """

    articles = parse_pubmed_xml(xml)

    assert len(articles) == 1
    article = articles[0]
    assert article.pmid == "12345"
    assert article.title == "Exercise therapy for knee osteoarthritis pain."
    assert article.journal == "Journal of Useful Tests"
    assert article.year == "2024"
    assert article.doi == "10.1000/example"
    assert article.publication_types == ("Randomized Controlled Trial",)


def test_citation_and_evidence_checks() -> None:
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
                  <PublicationType>Meta-Analysis</PublicationType>
                </PublicationTypeList>
              </Article>
            </MedlineCitation>
          </PubmedArticle>
        </PubmedArticleSet>"""
    )[0]

    citation = check_citation(article)
    evidence = assess_evidence(article)

    assert citation.verified is True
    assert citation.verification_level == "pmid_resolved"
    assert evidence.level == EvidenceLevel.HIGH


def test_citation_check_includes_doi_resolution_url() -> None:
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

    citation = check_citation(article)

    assert citation.verified is True
    assert citation.doi_url == "https://doi.org/10.1000/example"
    assert citation.verification_level == "pmid_and_doi_resolved"


def test_build_query_candidates_rewrites_common_question_words() -> None:
    candidates = build_query_candidates("what is the effect of exercise therapy on knee osteoarthritis pain")

    assert candidates[0] == "what is the effect of exercise therapy on knee osteoarthritis pain"
    assert "effect exercise therapy knee osteoarthritis pain" in candidates
    assert "effect AND exercise AND therapy AND knee AND osteoarthritis AND pain" in candidates


def test_render_markdown_includes_search_trace() -> None:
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
              </Article>
            </MedlineCitation>
          </PubmedArticle>
        </PubmedArticleSet>"""
    )[0]
    report = build_review_report(
        query="example query",
        articles=[article],
        citation_checks=[check_citation(article)],
        evidence_assessments=[assess_evidence(article)],
        search_attempts=[],
    )

    markdown = render_markdown(report)

    assert "## Search Trace" in markdown
    assert "Verification level: pmid_resolved" in markdown


def test_read_url_retries_socket_timeout(monkeypatch) -> None:
    attempts = {"count": 0}

    def timeout(_request, timeout):
        attempts["count"] += 1
        raise TimeoutError("read operation timed out")

    monkeypatch.setattr("urllib.request.urlopen", timeout)
    monkeypatch.setattr("time.sleep", lambda seconds: None)

    with pytest.raises(PubMedTransientError):
        _read_url("https://example.test", max_retries=1)

    assert attempts["count"] == 2
