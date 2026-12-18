from __future__ import annotations

import pytest

from agent_eval.config import ScoringConfig
from agent_eval.models import CaseResult, CheckResult, JudgeResult
from agent_eval.scoring import (
    aggregate,
    by_category,
    combine,
    mean_component,
    rule_score,
    score_case,
)


def cr(passed: bool, weight: float = 1.0, critical: bool = False) -> CheckResult:
    return CheckResult("c", passed, "", weight, critical)


def case(cat: str = "a", weight: float = 1.0, score: float = 0.0) -> CaseResult:
    return CaseResult("id", cat, weight, "out", score=score)


def test_rule_score_weighted() -> None:
    assert rule_score([]) is None
    assert rule_score([cr(True), cr(False)]) == 0.5
    assert rule_score([cr(True, 3), cr(False, 1)]) == 0.75


def test_combine_weights() -> None:
    cfg = ScoringConfig(rule_weight=0.6, judge_weight=0.4)
    assert combine(1.0, 0.5, cfg) == 0.8
    assert combine(None, 0.5, cfg) == 0.5
    assert combine(0.25, None, cfg) == 0.25
    assert combine(None, None, cfg) == 0.0
    assert combine(0.2, 1.0, ScoringConfig(rule_weight=1, judge_weight=0)) == 0.2
    assert combine(None, 0.7, ScoringConfig(rule_weight=1, judge_weight=0)) == 0.7


def test_config_validation() -> None:
    with pytest.raises(ValueError):
        ScoringConfig(rule_weight=0, judge_weight=0)
    with pytest.raises(ValueError):
        ScoringConfig(pass_threshold=2)
    with pytest.raises(ValueError):
        ScoringConfig(rule_weight=-1)


def test_score_case_pass_threshold_and_critical() -> None:
    cfg = ScoringConfig()
    judge = JudgeResult(5, "", "mock", 1.0)
    ok = score_case(case(), [cr(True), cr(True)], judge, cfg)
    assert ok.passed and ok.score == 1.0
    crit = score_case(case(), [cr(True, 9), cr(False, 1, critical=True)], judge, cfg)
    assert crit.score > cfg.pass_threshold and not crit.passed
    low = score_case(case(), [cr(False)], JudgeResult(3, "", "mock", 0.5), cfg)
    assert low.score == 0.2 and not low.passed


def test_score_case_error_is_zero() -> None:
    c = case()
    c.error = "provider failed"
    res = score_case(c, [], None, ScoringConfig())
    assert res.score == 0.0 and not res.passed


def test_aggregates() -> None:
    cases = [case("a", 1, 1.0), case("a", 1, 0.5), case("b", 2, 0.0)]
    assert aggregate(cases) == 0.375
    assert by_category(cases) == {"a": 0.75, "b": 0.0}
    assert aggregate([]) == 0.0
    cases[0].rule_score = 1.0
    assert mean_component(cases, "rule_score") == 1.0
    assert mean_component(cases, "judge_score") is None
