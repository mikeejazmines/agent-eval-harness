"""CI regression gate: compare a run against a committed baseline."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .config import GateConfig
from .models import RunResult


@dataclass
class Snapshot:
    """The minimal shape the gate needs; built from a baseline file or a full run result."""

    target: str
    aggregate: float
    by_category: dict[str, float]
    cases: dict[str, dict[str, Any]]  # id -> {score, passed, category}

    @classmethod
    def from_run(cls, run: RunResult) -> Snapshot:
        return cls(
            target=run.target,
            aggregate=run.aggregate,
            by_category=dict(run.by_category),
            cases={
                c.case_id: {"score": c.score, "passed": c.passed, "category": c.category}
                for c in run.cases
            },
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Snapshot:
        cases = data.get("cases", {})
        if isinstance(cases, list):  # a full results file
            return cls.from_run(RunResult.from_dict(data))
        return cls(
            target=str(data.get("target", "")),
            aggregate=float(data["aggregate"]),
            by_category={k: float(v) for k, v in data.get("by_category", {}).items()},
            cases={str(k): dict(v) for k, v in cases.items()},
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "aggregate": self.aggregate,
            "by_category": self.by_category,
            "cases": {k: self.cases[k] for k in sorted(self.cases)},
        }


def load_snapshot(path: str | Path) -> Snapshot:
    return Snapshot.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def write_baseline(run: RunResult, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {"kind": "agent-eval-baseline", "judge": run.judge, **Snapshot.from_run(run).to_dict()}
    p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return p


@dataclass
class GateResult:
    passed: bool
    baseline_aggregate: float
    current_aggregate: float
    failures: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    improvements: list[str] = field(default_factory=list)
    new_failures: list[str] = field(default_factory=list)

    @property
    def delta(self) -> float:
        return round(self.current_aggregate - self.baseline_aggregate, 4)

    def render(self, markdown: bool = False) -> str:
        status = "PASSED" if self.passed else "FAILED"
        head = (
            f"Regression gate {status}: aggregate {self.current_aggregate:.3f} vs baseline "
            f"{self.baseline_aggregate:.3f} (delta {self.delta:+.3f})"
        )
        lines = [f"## {'✅' if self.passed else '❌'} {head}" if markdown else head]
        for title, items in (
            ("Regressions", self.failures),
            ("Warnings", self.warnings),
            ("Improvements", self.improvements),
        ):
            if items:
                lines.append(f"\n### {title}" if markdown else f"{title}:")
                lines += [f"- {i}" if markdown else f"  - {i}" for i in items]
        return "\n".join(lines) + "\n"


def evaluate_gate(current: Snapshot, baseline: Snapshot, cfg: GateConfig) -> GateResult:
    res = GateResult(True, baseline.aggregate, current.aggregate)
    drop = round(baseline.aggregate - current.aggregate, 4)
    if drop > cfg.max_aggregate_drop:
        res.failures.append(
            f"aggregate score dropped by {drop:.3f} ({baseline.aggregate:.3f} -> "
            f"{current.aggregate:.3f}), tolerance is {cfg.max_aggregate_drop:.3f}"
        )
    elif drop < 0:
        res.improvements.append(f"aggregate improved by {-drop:.3f}")

    if cfg.max_category_drop is not None:
        for cat, base_score in sorted(baseline.by_category.items()):
            cur = current.by_category.get(cat)
            if cur is None:
                continue
            cdrop = round(base_score - cur, 4)
            if cdrop > cfg.max_category_drop:
                res.failures.append(
                    f"category '{cat}' dropped by {cdrop:.3f} ({base_score:.3f} -> {cur:.3f}),"
                    f" tolerance is {cfg.max_category_drop:.3f}"
                )

    for cid, base in sorted(baseline.cases.items()):
        cur_case = current.cases.get(cid)
        if cur_case is None:
            res.warnings.append(f"case {cid} is in the baseline but was not run")
            continue
        if base.get("passed") and not cur_case.get("passed"):
            res.new_failures.append(cid)
            msg = (
                f"case {cid} ({cur_case.get('category', '?')}) was passing, now fails "
                f"(score {float(base['score']):.2f} -> {float(cur_case['score']):.2f})"
            )
            (res.failures if cfg.fail_on_new_failures else res.warnings).append(msg)
        elif not base.get("passed") and cur_case.get("passed"):
            res.improvements.append(f"case {cid} now passes")
    for cid in sorted(set(current.cases) - set(baseline.cases)):
        res.warnings.append(f"case {cid} is new (not in baseline); run `agent-eval baseline`")
    res.passed = not res.failures
    return res
