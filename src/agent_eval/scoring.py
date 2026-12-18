"""Combine rule checks and judge scores into per-case and aggregate scores."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence

from .config import ScoringConfig
from .models import CaseResult, CheckResult, JudgeResult


def rule_score(checks: Sequence[CheckResult]) -> float | None:
    if not checks:
        return None
    total = sum(c.weight for c in checks)
    if total <= 0:
        return None
    return round(sum(c.weight for c in checks if c.passed) / total, 4)


def combine(rule: float | None, judge: float | None, cfg: ScoringConfig) -> float:
    parts: list[tuple[float, float]] = []
    if rule is not None and cfg.rule_weight > 0:
        parts.append((rule, cfg.rule_weight))
    if judge is not None and cfg.judge_weight > 0:
        parts.append((judge, cfg.judge_weight))
    if not parts:
        # fall back to whichever signal exists, even if its weight is 0
        return rule if rule is not None else (judge if judge is not None else 0.0)
    return round(sum(s * w for s, w in parts) / sum(w for _, w in parts), 4)


def score_case(
    result: CaseResult,
    checks: list[CheckResult],
    judge: JudgeResult | None,
    cfg: ScoringConfig,
) -> CaseResult:
    result.checks = checks
    result.judge = judge
    result.rule_score = rule_score(checks)
    result.judge_score = judge.normalized if judge else None
    if result.error:
        result.score, result.passed = 0.0, False
        return result
    result.score = combine(result.rule_score, result.judge_score, cfg)
    critical_fail = any(c.critical and not c.passed for c in checks)
    result.passed = result.score >= cfg.pass_threshold and not critical_fail
    return result


def weighted_mean(pairs: Sequence[tuple[float, float]]) -> float:
    total = sum(w for _, w in pairs)
    return round(sum(s * w for s, w in pairs) / total, 4) if total else 0.0


def aggregate(cases: Sequence[CaseResult]) -> float:
    return weighted_mean([(c.score, c.weight) for c in cases])


def by_category(cases: Sequence[CaseResult]) -> dict[str, float]:
    groups: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for c in cases:
        groups[c.category].append((c.score, c.weight))
    return {cat: weighted_mean(v) for cat, v in sorted(groups.items())}


def mean_component(cases: Sequence[CaseResult], attr: str) -> float | None:
    vals = [(getattr(c, attr), c.weight) for c in cases if getattr(c, attr) is not None]
    return weighted_mean(vals) if vals else None
