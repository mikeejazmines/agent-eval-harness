"""Core data structures shared across the harness."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ContextDoc:
    """A reference document the agent may cite (e.g. a retrieved knowledge-base chunk)."""

    id: str
    text: str
    title: str = ""


@dataclass(frozen=True)
class JudgeSpec:
    """How the LLM judge (or the offline mock judge) should grade an answer."""

    rubric: str
    key_points: tuple[str, ...] = ()
    red_flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvalCase:
    id: str
    category: str
    input: str
    expected: str
    tags: tuple[str, ...] = ()
    system: str = ""
    context: tuple[ContextDoc, ...] = ()
    checks: tuple[dict[str, Any], ...] = ()
    judge: JudgeSpec | None = None
    weight: float = 1.0
    source_file: str = ""


@dataclass
class CheckResult:
    name: str
    passed: bool
    reason: str
    weight: float = 1.0
    critical: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class JudgeResult:
    score: float | None  # raw 1-5 score, None when the judge failed
    rationale: str
    judge: str
    normalized: float | None = None  # 0-1

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CaseResult:
    case_id: str
    category: str
    weight: float
    output: str
    checks: list[CheckResult] = field(default_factory=list)
    judge: JudgeResult | None = None
    rule_score: float | None = None
    judge_score: float | None = None
    score: float = 0.0
    passed: bool = False
    error: str | None = None
    latency_ms: float = 0.0
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return d


@dataclass
class RunResult:
    target: str
    judge: str
    cases: list[CaseResult]
    aggregate: float
    pass_rate: float
    passed: int
    total: int
    by_category: dict[str, float]
    rule_score: float | None
    judge_score: float | None
    config: dict[str, Any] = field(default_factory=dict)
    generated_at: str = ""
    harness_version: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "judge": self.judge,
            "aggregate": self.aggregate,
            "pass_rate": self.pass_rate,
            "passed": self.passed,
            "total": self.total,
            "by_category": self.by_category,
            "rule_score": self.rule_score,
            "judge_score": self.judge_score,
            "config": self.config,
            "generated_at": self.generated_at,
            "harness_version": self.harness_version,
            "cases": [c.to_dict() for c in self.cases],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunResult:
        cases: list[CaseResult] = []
        for raw in data.get("cases", []):
            judge_raw = raw.get("judge")
            cases.append(
                CaseResult(
                    case_id=raw["case_id"],
                    category=raw.get("category", ""),
                    weight=float(raw.get("weight", 1.0)),
                    output=raw.get("output", ""),
                    checks=[CheckResult(**c) for c in raw.get("checks", [])],
                    judge=JudgeResult(**judge_raw) if judge_raw else None,
                    rule_score=raw.get("rule_score"),
                    judge_score=raw.get("judge_score"),
                    score=float(raw.get("score", 0.0)),
                    passed=bool(raw.get("passed", False)),
                    error=raw.get("error"),
                    latency_ms=float(raw.get("latency_ms", 0.0)),
                    tags=list(raw.get("tags", [])),
                )
            )
        return cls(
            target=data["target"],
            judge=data.get("judge", ""),
            cases=cases,
            aggregate=float(data["aggregate"]),
            pass_rate=float(data.get("pass_rate", 0.0)),
            passed=int(data.get("passed", 0)),
            total=int(data.get("total", len(cases))),
            by_category=dict(data.get("by_category", {})),
            rule_score=data.get("rule_score"),
            judge_score=data.get("judge_score"),
            config=dict(data.get("config", {})),
            generated_at=data.get("generated_at", ""),
            harness_version=data.get("harness_version", ""),
        )
