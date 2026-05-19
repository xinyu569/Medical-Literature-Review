from __future__ import annotations

import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .models import Article, SearchAttempt


BASE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"


class PubMedTransientError(RuntimeError):
    pass


class PubMedClient:
    def __init__(self, email: str | None = None, tool: str = "medical-review-agent") -> None:
        self.email = email
        self.tool = tool

    def search(self, query: str, max_results: int = 10) -> list[str]:
        params = {
            "db": "pubmed",
            "term": query,
            "retmode": "json",
            "retmax": str(max_results),
            "sort": "relevance",
            "tool": self.tool,
        }
        if self.email:
            params["email"] = self.email

        url = f"{BASE_URL}/esearch.fcgi?{urllib.parse.urlencode(params)}"
        data = _read_url(url)
        # Avoid pulling in a dependency for a tiny JSON payload.
        import json

        payload = json.loads(data.decode("utf-8"))
        return payload.get("esearchresult", {}).get("idlist", [])

    def fetch_articles(self, pmids: list[str]) -> list[Article]:
        if not pmids:
            return []

        params = {
            "db": "pubmed",
            "id": ",".join(pmids),
            "retmode": "xml",
            "tool": self.tool,
        }
        if self.email:
            params["email"] = self.email

        url = f"{BASE_URL}/efetch.fcgi?{urllib.parse.urlencode(params)}"
        data = _read_url(url)
        return parse_pubmed_xml(data)

    def search_articles(self, query: str, max_results: int = 10) -> list[Article]:
        pmids = self.search(query=query, max_results=max_results)
        time.sleep(0.34)
        return self.fetch_articles(pmids)

    def search_articles_with_fallback(
        self,
        query: str,
        max_results: int = 10,
        min_results: int = 3,
    ) -> tuple[list[Article], list[SearchAttempt]]:
        seen_pmids: set[str] = set()
        selected_pmids: list[str] = []
        attempts: list[SearchAttempt] = []

        for candidate in build_query_candidates(query):
            pmids = self.search(query=candidate, max_results=max_results)
            attempts.append(
                SearchAttempt(
                    source="PubMed",
                    query=candidate,
                    result_count=len(pmids),
                    used=False,
                    note="original query" if candidate == query else "fallback query rewrite",
                )
            )

            for pmid in pmids:
                if pmid not in seen_pmids:
                    seen_pmids.add(pmid)
                    selected_pmids.append(pmid)
                if len(selected_pmids) >= max_results:
                    break

            if len(selected_pmids) >= min_results or len(selected_pmids) >= max_results:
                break

            time.sleep(0.34)

        used_queries = _used_queries(attempts, selected_pmids)
        attempts = [
            SearchAttempt(
                source=attempt.source,
                query=attempt.query,
                result_count=attempt.result_count,
                used=attempt.query in used_queries,
                note=attempt.note,
            )
            for attempt in attempts
        ]

        time.sleep(0.34)
        return self.fetch_articles(selected_pmids[:max_results]), attempts


def build_query_candidates(query: str) -> list[str]:
    normalized = " ".join(query.split())
    candidates = [normalized]

    key_terms = _drop_common_words(normalized)
    if key_terms and key_terms != normalized:
        candidates.append(key_terms)

    if " " in key_terms:
        candidates.append(" AND ".join(key_terms.split()))
        candidates.append(f"({key_terms}) AND systematic review")

    deduped: list[str] = []
    for candidate in candidates:
        if candidate and candidate not in deduped:
            deduped.append(candidate)
    return deduped


def _drop_common_words(query: str) -> str:
    stopwords = {
        "a",
        "an",
        "and",
        "are",
        "for",
        "in",
        "is",
        "of",
        "on",
        "the",
        "to",
        "what",
        "with",
    }
    terms = [term for term in query.split() if term.lower() not in stopwords]
    return " ".join(terms)


def _used_queries(attempts: list[SearchAttempt], selected_pmids: list[str]) -> set[str]:
    if not selected_pmids:
        return set()

    used: set[str] = set()
    remaining = len(selected_pmids)
    for attempt in attempts:
        if remaining <= 0:
            break
        if attempt.result_count:
            used.add(attempt.query)
            remaining -= attempt.result_count
    return used


def _read_url(url: str, timeout: int = 60, max_retries: int = 4) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "medical-review-agent/0.1"})
    for attempt in range(max_retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < max_retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            raise PubMedTransientError(f"PubMed HTTP error {exc.code}.") from exc
        except urllib.error.URLError as exc:
            if attempt < max_retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            raise PubMedTransientError("PubMed transient network error.") from exc
        except (TimeoutError, ConnectionError) as exc:
            if attempt < max_retries:
                time.sleep(0.5 * (attempt + 1))
                continue
            raise PubMedTransientError(f"PubMed socket-level error: {exc}") from exc
    raise PubMedTransientError("PubMed request failed after retries.")


def parse_pubmed_xml(data: bytes) -> list[Article]:
    root = ET.fromstring(data)
    articles: list[Article] = []

    for item in root.findall(".//PubmedArticle"):
        pmid = _text(item, ".//MedlineCitation/PMID")
        article_node = item.find(".//MedlineCitation/Article")
        if not pmid or article_node is None:
            continue

        title = _collect_text(article_node.find("ArticleTitle"))
        journal = _text(article_node, "Journal/Title")
        year = _extract_year(article_node)
        abstract = _extract_abstract(article_node)
        doi = _extract_doi(item)
        publication_types = tuple(
            text
            for node in article_node.findall("PublicationTypeList/PublicationType")
            if (text := _collect_text(node))
        )

        articles.append(
            Article(
                pmid=pmid,
                title=title or "Untitled",
                journal=journal,
                year=year,
                doi=doi,
                abstract=abstract,
                publication_types=publication_types,
                source="PubMed",
            )
        )

    return articles


def _text(node: ET.Element, path: str) -> str | None:
    child = node.find(path)
    if child is None or child.text is None:
        return None
    return child.text.strip()


def _collect_text(node: ET.Element | None) -> str | None:
    if node is None:
        return None
    text = " ".join(part.strip() for part in node.itertext() if part.strip())
    return text or None


def _extract_year(article_node: ET.Element) -> str | None:
    for path in (
        "Journal/JournalIssue/PubDate/Year",
        "ArticleDate/Year",
        "Journal/JournalIssue/PubDate/MedlineDate",
    ):
        value = _text(article_node, path)
        if value:
            return value[:4]
    return None


def _extract_abstract(article_node: ET.Element) -> str | None:
    parts = []
    for abstract_text in article_node.findall("Abstract/AbstractText"):
        label = abstract_text.attrib.get("Label")
        text = _collect_text(abstract_text)
        if not text:
            continue
        parts.append(f"{label}: {text}" if label else text)
    return "\n".join(parts) if parts else None


def _extract_doi(pubmed_article: ET.Element) -> str | None:
    for article_id in pubmed_article.findall(".//PubmedData/ArticleIdList/ArticleId"):
        if article_id.attrib.get("IdType") == "doi" and article_id.text:
            return article_id.text.strip()
    for elocation in pubmed_article.findall(".//ELocationID"):
        if elocation.attrib.get("EIdType") == "doi" and elocation.text:
            return elocation.text.strip()
    return None
