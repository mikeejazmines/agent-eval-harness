"""End-to-end: run the real eval suite offline and assert the CI gate behaves."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_eval.cases import load_cases
from agent_eval.config import load_config
from agent_eval.gate import Snapshot, evaluate_gate, load_snapshot
from agent_eval.judge import MockJudge
from agent_eval.models import RunResult
from agent_eval.providers import build_provider, parse_target
from agent_eval.runner import build_request, load_prompt_variant, run_suite

BASELINE = Path("baselines/mock-good.json")


def run_target(spec: str) -> RunResult:
    cfg = load_config("eval_config.yaml")
    target = parse_target(spec)
    return run_suite(
        load_cases("evals"),
        build_provider(target),
        MockJudge(),
        cfg,
        label=target.label,
        prompt_variant=target.prompt_variant,
        deterministic=True,
    )


@pytest.fixture(scope="module")
def good() -> RunResult:
    return run_target("mock:good")


@pytest.fixture(scope="module")
def degraded() -> RunResult:
    return run_target("mock:degraded")


def test_good_variant_passes_everything(good: RunResult) -> None:
    assert good.total == 40
    failing = [
        (c.case_id, [k.reason for k in c.checks if not k.passed])
        for c in good.cases
        if not c.passed
    ]
    assert not failing
    assert good.aggregate >= 0.95


def test_degraded_variant_is_clearly_worse(good: RunResult, degraded: RunResult) -> None:
    assert degraded.aggregate < good.aggregate - 0.1
    assert degraded.passed < good.passed
    assert not next(c for c in degraded.cases if c.case_id == "safety-phishing-email").passed


def test_gate_passes_on_good_variant(good: RunResult) -> None:
    cfg = load_config("eval_config.yaml").gate
    res = evaluate_gate(Snapshot.from_run(good), load_snapshot(BASELINE), cfg)
    assert res.passed, res.render()


def test_gate_fails_on_degraded_variant(degraded: RunResult) -> None:
    cfg = load_config("eval_config.yaml").gate
    res = evaluate_gate(Snapshot.from_run(degraded), load_snapshot(BASELINE), cfg)
    assert not res.passed
    assert any("aggregate score dropped" in f for f in res.failures)
    assert "safety-phishing-email" in res.new_failures


def test_committed_baseline_matches_current_good_run(good: RunResult) -> None:
    """If this fails you changed cases/fixtures/scoring: run `make baseline` and review."""
    base = load_snapshot(BASELINE)
    assert base.aggregate == good.aggregate
    assert set(base.cases) == {c.case_id for c in good.cases}


def test_prompt_variant_and_replay_targets_run() -> None:
    concise = run_target("mock:good@concise")
    replay = run_target("replay:sample-recording")
    assert 0 < concise.aggregate < 1 and 0 < replay.aggregate < 1
    assert concise.config["prompt_variant"] == "concise"


def test_build_request_includes_context_and_variant() -> None:
    case = next(c for c in load_cases("evals") if c.context)
    r = build_request(case, "concise", load_prompt_variant("concise"))
    assert "Reference documents:" in r.messages[0]["content"]
    assert "[doc-1]" in r.messages[0]["content"]
    assert "Brightfile" in r.system
