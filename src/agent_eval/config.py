"""Harness configuration (scoring weights, pass threshold, gate tolerances)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class ScoringConfig:
    rule_weight: float = 0.6
    judge_weight: float = 0.4
    pass_threshold: float = 0.7

    def __post_init__(self) -> None:
        if self.rule_weight < 0 or self.judge_weight < 0:
            raise ValueError("scoring weights must be >= 0")
        if self.rule_weight + self.judge_weight == 0:
            raise ValueError("at least one scoring weight must be > 0")
        if not 0 <= self.pass_threshold <= 1:
            raise ValueError("pass_threshold must be in [0, 1]")


@dataclass
class GateConfig:
    max_aggregate_drop: float = 0.02
    fail_on_new_failures: bool = True
    max_category_drop: float | None = 0.10


@dataclass
class HarnessConfig:
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    gate: GateConfig = field(default_factory=GateConfig)
    prompts_dir: str = "prompts"
    fixtures_dir: str = "fixtures"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def load_config(path: str | Path | None) -> HarnessConfig:
    if path is None or not Path(path).exists():
        return HarnessConfig()
    raw: dict[str, Any] = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    return HarnessConfig(
        scoring=ScoringConfig(**(raw.get("scoring") or {})),
        gate=GateConfig(**(raw.get("gate") or {})),
        prompts_dir=str(raw.get("prompts_dir", "prompts")),
        fixtures_dir=str(raw.get("fixtures_dir", "fixtures")),
    )
