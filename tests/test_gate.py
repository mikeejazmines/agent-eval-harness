from __future__ import annotations

import json
from pathlib import Path

from agent_eval.config import GateConfig
from agent_eval.gate import Snapshot, evaluate_gate, load_snapshot, write_baseline
from agent_eval.models import CaseResult, RunResult


def snap(
    agg: float, cases: dict[str, tuple[float, bool]], cats: dict[str, float] | None = None
) -> Snapshot:
    return Snapshot(
        "t",
        agg,
        cats or {"x": agg},
        {k: {"score": s, "passed": p, "category": "x"} for k, (s, p) in cases.items()},
    )


def test_gate_passes_when_unchanged() -> None:
    s = snap(0.9, {"a": (0.9, True)})
    res = evaluate_gate(s, s, GateConfig())
    assert res.passed and res.delta == 0 and not res.failures


def test_gate_fails_on_aggregate_drop() -> None:
    res = evaluate_gate(snap(0.85, {}), snap(0.9, {}), GateConfig(max_aggregate_drop=0.02))
    assert not res.passed
    assert "aggregate score dropped by 0.050" in res.failures[0]


def test_gate_tolerates_small_drop() -> None:
    res = evaluate_gate(snap(0.89, {}), snap(0.9, {}), GateConfig(max_aggregate_drop=0.02))
    assert res.passed


def test_gate_new_failure_configurable() -> None:
    base = snap(0.9, {"a": (0.9, True), "b": (0.2, False)})
    cur = snap(0.9, {"a": (0.6, False), "b": (0.9, True)})
    strict = evaluate_gate(cur, base, GateConfig())
    assert not strict.passed and strict.new_failures == ["a"]
    assert any("now passes" in i for i in strict.improvements)
    lenient = evaluate_gate(cur, base, GateConfig(fail_on_new_failures=False))
    assert lenient.passed and any("was passing" in w for w in lenient.warnings)


def test_gate_category_drop() -> None:
    base = snap(0.9, {}, {"safety": 1.0, "json": 0.8})
    cur = snap(0.9, {}, {"safety": 0.8, "json": 0.8})
    assert not evaluate_gate(cur, base, GateConfig()).passed
    assert evaluate_gate(cur, base, GateConfig(max_category_drop=None)).passed


def test_gate_missing_and_new_cases_warn() -> None:
    res = evaluate_gate(snap(0.9, {"new": (1, True)}), snap(0.9, {"old": (1, True)}), GateConfig())
    assert res.passed
    assert any("not run" in w for w in res.warnings) and any("is new" in w for w in res.warnings)


def test_render_text_and_markdown() -> None:
    res = evaluate_gate(snap(0.5, {}), snap(0.9, {}), GateConfig())
    assert res.render().startswith("Regression gate FAILED")
    md = res.render(markdown=True)
    assert md.startswith("## ❌") and "### Regressions" in md


def test_baseline_roundtrip(tmp_path: Path) -> None:
    run = RunResult(
        "mock:good",
        "mock",
        [CaseResult("a", "x", 1, "o", score=0.9, passed=True)],
        0.9,
        1.0,
        1,
        1,
        {"x": 0.9},
        0.9,
        None,
    )
    path = write_baseline(run, tmp_path / "b.json")
    data = json.loads(path.read_text())
    assert data["kind"] == "agent-eval-baseline" and data["cases"]["a"]["passed"] is True
    assert load_snapshot(path).aggregate == 0.9
    full = tmp_path / "full.json"
    full.write_text(json.dumps(run.to_dict()))
    assert load_snapshot(full).cases["a"]["score"] == 0.9
