import json
import http.client
import urllib.error

import pytest

from med_review_agent.semantic_scholar import (
    SemanticScholarClient,
    SemanticScholarRateLimitError,
    SemanticScholarTransientError,
)


def test_semantic_scholar_client_reads_from_cache_without_network(tmp_path) -> None:
    cache_dir = tmp_path / "s2"
    cache_dir.mkdir()
    cache_file = cache_dir / "doi-10-1000-example.json"
    cache_file.write_text(
        json.dumps(
            {
                "data": {
                    "title": "Cached paper",
                    "year": 2024,
                    "externalIds": {"DOI": "10.1000/example"},
                    "url": "https://example.test/paper",
                }
            }
        ),
        encoding="utf-8",
    )
    client = SemanticScholarClient(cache_dir=cache_dir)

    paper = client.find_by_doi("10.1000/example")

    assert paper is not None
    assert paper.title == "Cached paper"
    assert paper.year == 2024
    assert paper.doi == "10.1000/example"


def test_semantic_scholar_client_retries_429(monkeypatch, tmp_path) -> None:
    attempts = {"count": 0}

    def always_rate_limited(request, timeout):
        attempts["count"] += 1
        raise urllib.error.HTTPError(
            request.full_url,
            429,
            "rate limited",
            hdrs=None,
            fp=None,
        )

    monkeypatch.setattr("urllib.request.urlopen", always_rate_limited)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    client = SemanticScholarClient(cache_dir=tmp_path, max_retries=2, retry_delay_seconds=0)

    with pytest.raises(SemanticScholarRateLimitError):
        client.find_by_doi("10.1000/example")

    assert attempts["count"] == 3


def test_semantic_scholar_client_retries_transient_url_errors(monkeypatch, tmp_path) -> None:
    attempts = {"count": 0}

    def transient_error(request, timeout):
        attempts["count"] += 1
        raise urllib.error.URLError("temporary ssl failure")

    monkeypatch.setattr("urllib.request.urlopen", transient_error)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    client = SemanticScholarClient(cache_dir=tmp_path, max_retries=1, retry_delay_seconds=0)

    with pytest.raises(SemanticScholarTransientError):
        client.find_by_doi("10.1000/example")

    assert attempts["count"] == 2


def test_semantic_scholar_client_retries_remote_disconnect(monkeypatch, tmp_path) -> None:
    attempts = {"count": 0}

    def remote_disconnect(request, timeout):
        attempts["count"] += 1
        raise http.client.RemoteDisconnected("remote closed connection")

    monkeypatch.setattr("urllib.request.urlopen", remote_disconnect)
    monkeypatch.setattr("time.sleep", lambda seconds: None)
    client = SemanticScholarClient(cache_dir=tmp_path, max_retries=1, retry_delay_seconds=0)

    with pytest.raises(SemanticScholarTransientError):
        client.find_by_pmid("12345")

    assert attempts["count"] == 2
