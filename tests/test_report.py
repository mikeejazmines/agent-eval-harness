from __future__ import annotations

from pathlib import Path

import pytest

from agent_eval.models import CaseResult, CheckResult, JudgeResult, RunResult
from agent_eval.report import load_run, render_markdown, summary_json, write_json


def run(target: str, scores: dict[str, float]) -> RunResult:
    cases = []
    for cid, s in scores.items():
        c = CaseResult(cid, "cat-" + cid[0], 1.0, "out", score=s, passed=s >= 0.7)
        if s < 0.7:
            c.checks = [CheckResult("contains:x", False, "missing ['x']", 1, True)]
            c.judge = JudgeResult(2, "weak | answer", "mock", 0.25)
        cases.append(c)
    agg = sum(scores.values()) / len(scores)
    cats: dict[str, list[float]] = {}
    for c in cases:
        cats.setdefault(c.category, []).append(c.score)
    passed = sum(c.passed for c in cases)
    return RunResult(
        target,
        "mock",
        cases,
        agg,
        passed / len(cases),
        passed,
        len(cases),
        {k: sum(v) / len(v) for k, v in cats.items()},
        None,
        None,
    )


def test_markdown_has_comparison_table() -> None:
    a = run("mock:good", {"a1": 1.0, "b1": 0.9})
    b = run("mock:degraded", {"a1": 0.3, "b1": 0.9})
    md = render_markdown([a, b], note="demo data")
    assert "> demo data" in md
    assert "| category | `mock:good` | `mock:degraded` |" in md
    assert "**aggregate (weighted)**" in md
    assert "| `a1` | cat-a | 1.00 ✅ | 0.30 ❌ |" in md
    assert "**1.00**" in md  # best-in-row highlight
    assert "✗ `contains:x` (critical): missing ['x']" in md
    assert "weak \\| answer" in md  # pipes escaped
    assert "All 2 cases passed for `mock:good`." in md


def test_markdown_handles_missing_and_errored_cases() -> None:
    a = run("x", {"a1": 1.0})
    b = run("y", {"b1": 1.0})
    b.cases[0].error = "boom"
    b.cases[0].passed = False
    md = render_markdown([a, b])
    assert "n/a" in md and "ERR ❌" in md and "error: boom" in md
    with pytest.raises(ValueError):
        render_markdown([])


def test_json_roundtrip(tmp_path: Path) -> None:
    r = run("mock:good", {"a1": 1.0, "b1": 0.2})
    path = write_json(r, tmp_path / "sub" / "r.json")
    back = load_run(path)
    assert back.to_dict() == r.to_dict()
    assert summary_json([r])["targets"][0]["target"] == "mock:good"
