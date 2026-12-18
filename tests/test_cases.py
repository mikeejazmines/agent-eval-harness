from __future__ import annotations

from pathlib import Path

import pytest

from agent_eval.cases import CaseError, load_cases, parse_case
from agent_eval.providers.mock import load_mock_answers


def test_suite_size_and_categories(repo: Path) -> None:
    cases = load_cases(repo / "evals")
    assert 30 <= len(cases) <= 50
    cats = {c.category for c in cases}
    assert {
        "support",
        "structured_output",
        "tool_use",
        "safety",
        "summarization",
        "instruction_following",
        "grounding",
    } <= cats
    assert len({c.id for c in cases}) == len(cases)


def test_every_case_has_mock_answers(repo: Path) -> None:
    cases = load_cases(repo / "evals")
    for variant in ("good", "degraded", "good@concise", "alt-model"):
        answers = load_mock_answers(variant, repo / "fixtures" / "mock")
        missing = [c.id for c in cases if c.id not in answers]
        assert not missing, f"{variant} missing {missing}"


def test_filters(repo: Path) -> None:
    assert {c.category for c in load_cases(repo / "evals", categories=["safety"])} == {"safety"}
    assert all("json" in c.tags for c in load_cases(repo / "evals", tags=["json"]))
    assert [c.id for c in load_cases(repo / "evals", ids=["instr-exact-ok"])] == ["instr-exact-ok"]


def test_context_parsing_variants() -> None:
    c = parse_case(
        {
            "id": "a",
            "category": "x",
            "input": "i",
            "expected": "e",
            "context": "plain text",
            "judge": {"rubric": "r"},
        }
    )
    assert c.context[0].id == "doc-1"
    c = parse_case(
        {
            "id": "b",
            "category": "x",
            "input": "i",
            "expected": "e",
            "context": ["one", {"id": "kb-7", "text": "two"}],
            "checks": [{"type": "contains", "value": "x"}],
        }
    )
    assert [d.id for d in c.context] == ["doc-1", "kb-7"]


@pytest.mark.parametrize(
    ("raw", "msg"),
    [
        ({"id": "a", "category": "x", "input": "i"}, "missing"),
        ({"id": "a", "category": "x", "input": "i", "expected": "e"}, "at least one"),
        (
            {
                "id": "a",
                "category": "x",
                "input": "i",
                "expected": "e",
                "checks": [{"type": "bogus"}],
            },
            "unknown check",
        ),
        (
            {"id": "a", "category": "x", "input": "i", "expected": "e", "checks": [{"value": 1}]},
            "type",
        ),
        ({"id": "a", "category": "x", "input": "i", "expected": "e", "judge": {"x": 1}}, "rubric"),
        (
            {
                "id": "a",
                "category": "x",
                "input": "i",
                "expected": "e",
                "weight": 0,
                "judge": {"rubric": "r"},
            },
            "weight",
        ),
        (
            {
                "id": "a",
                "category": "x",
                "input": "i",
                "expected": "e",
                "context": 5,
                "judge": {"rubric": "r"},
            },
            "context",
        ),
    ],
)
def test_validation_errors(raw: dict[str, object], msg: str) -> None:
    with pytest.raises(CaseError, match=msg):
        parse_case(raw)


def test_duplicate_ids_rejected(tmp_path: Path) -> None:
    case = "- {id: a, category: x, input: i, expected: e, judge: {rubric: r}}\n"
    (tmp_path / "a.yaml").write_text(case)
    (tmp_path / "b.yaml").write_text(case)
    with pytest.raises(CaseError, match="duplicate"):
        load_cases(tmp_path)


def test_missing_path() -> None:
    with pytest.raises(CaseError):
        load_cases("does/not/exist")
