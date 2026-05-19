from __future__ import annotations

import json
from pathlib import Path


GOLD_25_PATH = Path("benchmarks/gold_25_tasks.json")


def test_gold_25_has_expected_size_and_unique_ids() -> None:
    payload = json.loads(GOLD_25_PATH.read_text(encoding="utf-8"))
    tasks = payload["tasks"]

    assert len(tasks) == 25
    assert len({task["id"] for task in tasks}) == 25


def test_gold_25_tasks_have_required_ab_eval_fields() -> None:
    payload = json.loads(GOLD_25_PATH.read_text(encoding="utf-8"))
    allowed_failure_modes = set(payload["failure_modes"])
    allowed_actions = {
        "rewrite_query",
        "search_s2",
        "fetch_full_abstract",
        "contrarian_search",
        "stop",
    }

    for task in payload["tasks"]:
        assert task["id"]
        assert task["query"]
        assert isinstance(task["expected_controversy"], bool)
        assert task["failure_mode"] in allowed_failure_modes
        assert task["expected_agent_action"] in allowed_actions
        assert "supportive_pmids" in task
        assert "contrary_pmids" in task
        assert "unclear_pmids" in task
        assert task["notes"]


def test_gold_25_has_balanced_positive_and_negative_controls() -> None:
    payload = json.loads(GOLD_25_PATH.read_text(encoding="utf-8"))
    tasks = payload["tasks"]
    positives = [task for task in tasks if task["expected_controversy"]]
    negatives = [task for task in tasks if not task["expected_controversy"]]

    assert len(positives) >= 15
    assert len(negatives) >= 5
    assert any(task["failure_mode"] == "abstract_missing" for task in tasks)
    assert any(task["failure_mode"] == "contrary_underrepresented" for task in tasks)
    assert any(task["failure_mode"] == "implicit_controversy" for task in tasks)
    assert any(task["failure_mode"] == "sparse_retrieval" for task in tasks)
