from __future__ import annotations

import json
import http.client
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path


BASE_URL = "https://api.semanticscholar.org/graph/v1"


@dataclass(frozen=True)
class SemanticScholarPaper:
    title: str | None
    year: int | None
    doi: str | None
    url: str | None
    paper_id: str | None = None
    venue: str | None = None
    abstract: str | None = None
    publication_types: tuple[str, ...] = ()


class SemanticScholarRateLimitError(RuntimeError):
    pass


class SemanticScholarTransientError(RuntimeError):
    pass


class SemanticScholarClient:
    def __init__(
        self,
        api_key: str | None = None,
        cache_dir: Path | None = Path(".cache/semantic_scholar"),
        max_retries: int = 2,
        retry_delay_seconds: float = 1.0,
    ) -> None:
        self.api_key = api_key
        self.cache_dir = cache_dir
        self.max_retries = max_retries
        self.retry_delay_seconds = retry_delay_seconds

    def find_by_doi(self, doi: str) -> SemanticScholarPaper | None:
        paper_id = f"DOI:{doi}"
        fields = "title,year,externalIds,url"
        url = f"{BASE_URL}/paper/{urllib.parse.quote(paper_id, safe=':')}?fields={fields}"
        payload = self._read_json(url, cache_key=f"doi-{_cache_safe(doi)}")
        if not payload:
            return None
        return _parse_paper(payload)

    def find_by_pmid(self, pmid: str) -> SemanticScholarPaper | None:
        paper_id = f"PMID:{pmid}"
        fields = "paperId,title,year,externalIds,url,venue,abstract,publicationTypes"
        url = f"{BASE_URL}/paper/{urllib.parse.quote(paper_id, safe=':')}?fields={fields}"
        payload = self._read_json(url, cache_key=f"pmid-{_cache_safe(pmid)}")
        if not payload:
            return None
        return _parse_paper(payload)

    def find_by_title(self, title: str) -> SemanticScholarPaper | None:
        params = {
            "query": title,
            "fields": "title,year,externalIds,url",
            "limit": "1",
        }
        url = f"{BASE_URL}/paper/search?{urllib.parse.urlencode(params)}"
        payload = self._read_json(url, cache_key=f"title-{_cache_safe(title)}")
        data = payload.get("data", []) if payload else []
        if not data:
            return None
        return _parse_paper(data[0])

    def search(self, query: str, limit: int = 5) -> list[SemanticScholarPaper]:
        params = {
            "query": query,
            "fields": "paperId,title,year,externalIds,url,venue,abstract,publicationTypes",
            "limit": str(limit),
        }
        url = f"{BASE_URL}/paper/search?{urllib.parse.urlencode(params)}"
        payload = self._read_json(url, cache_key=f"search-{_cache_safe(query)}-{limit}")
        data = payload.get("data", []) if payload else []
        return [_parse_paper(item) for item in data]

    def _read_json(self, url: str, cache_key: str) -> dict | None:
        cached = self._read_cache(cache_key)
        if cached is not None:
            return cached

        headers = {"User-Agent": "medical-review-agent/0.1"}
        if self.api_key:
            headers["x-api-key"] = self.api_key
        request = urllib.request.Request(url, headers=headers)

        for attempt in range(self.max_retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                    self._write_cache(cache_key, payload)
                    return payload
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    self._write_cache(cache_key, None)
                    return None
                if exc.code == 429:
                    if attempt < self.max_retries:
                        time.sleep(self.retry_delay_seconds * (attempt + 1))
                        continue
                    raise SemanticScholarRateLimitError("Semantic Scholar API rate limit exceeded.") from exc
                raise
            except (urllib.error.URLError, http.client.RemoteDisconnected, TimeoutError, ConnectionError) as exc:
                if attempt < self.max_retries:
                    time.sleep(self.retry_delay_seconds * (attempt + 1))
                    continue
                raise SemanticScholarTransientError("Semantic Scholar API transient network error.") from exc

        return None

    def _cache_path(self, cache_key: str) -> Path | None:
        if self.cache_dir is None:
            return None
        return self.cache_dir / f"{cache_key}.json"

    def _read_cache(self, cache_key: str) -> dict | None:
        path = self._cache_path(cache_key)
        if path is None or not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload["data"]

    def _write_cache(self, cache_key: str, payload: dict | None) -> None:
        path = self._cache_path(cache_key)
        if path is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"data": payload}, ensure_ascii=False, indent=2), encoding="utf-8")


def _parse_paper(payload: dict) -> SemanticScholarPaper:
    external_ids = payload.get("externalIds") or {}
    return SemanticScholarPaper(
        paper_id=payload.get("paperId"),
        title=payload.get("title"),
        year=payload.get("year"),
        doi=external_ids.get("DOI"),
        url=payload.get("url"),
        venue=payload.get("venue"),
        abstract=payload.get("abstract"),
        publication_types=tuple(payload.get("publicationTypes") or ()),
    )


def _cache_safe(value: str) -> str:
    normalized = value.strip().lower()
    return "".join(char if char.isalnum() else "-" for char in normalized).strip("-")[:120]
