"""Deterministic offline provider backed by YAML fixtures.

``fixtures/mock/<variant>.yaml`` maps ``case_id -> answer``. A variant may declare
``inherits: <other variant>`` and only override some answers; this is how the deliberately
degraded variant is defined (it differs from ``good`` on a subset of cases).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .base import Completion, CompletionRequest, ProviderError

DEFAULT_FIXTURE_DIR = Path("fixtures/mock")


def load_mock_answers(
    variant: str, fixture_dir: Path, _seen: tuple[str, ...] = ()
) -> dict[str, str]:
    if variant in _seen:
        raise ProviderError(f"mock fixture inheritance cycle: {' -> '.join((*_seen, variant))}")
    path = fixture_dir / f"{variant}.yaml"
    if not path.exists():
        raise ProviderError(f"mock fixture not found: {path}")
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    answers: dict[str, str] = {}
    parent = data.get("inherits")
    if parent:
        answers.update(load_mock_answers(str(parent), fixture_dir, (*_seen, variant)))
    for case_id, answer in (data.get("answers") or {}).items():
        answers[str(case_id)] = str(answer).rstrip("\n")
    return answers


class MockProvider:
    """Returns canned answers; never touches the network.

    Prompt variants are simulated with overlay fixtures: a request made with prompt variant
    ``concise`` against ``mock:good`` uses ``good@concise.yaml`` if it exists (which usually
    ``inherits: good``), otherwise ``good.yaml``.
    """

    def __init__(self, variant: str = "good", fixture_dir: str | Path | None = None) -> None:
        self.variant = variant
        self.fixture_dir = Path(fixture_dir) if fixture_dir else DEFAULT_FIXTURE_DIR
        self.answers = load_mock_answers(variant, self.fixture_dir)
        self._overlays: dict[str, dict[str, str]] = {}
        self.name = f"mock:{variant}"

    def _answers_for(self, prompt_variant: str) -> tuple[dict[str, str], str]:
        if prompt_variant == "default":
            return self.answers, self.variant
        key = f"{self.variant}@{prompt_variant}"
        if key not in self._overlays:
            path = self.fixture_dir / f"{key}.yaml"
            self._overlays[key] = (
                load_mock_answers(key, self.fixture_dir) if path.exists() else self.answers
            )
        return self._overlays[key], key

    def complete(self, request: CompletionRequest) -> Completion:
        answers, source = self._answers_for(request.prompt_variant)
        if request.case_id not in answers:
            raise ProviderError(f"mock variant {source!r} has no answer for {request.case_id}")
        return Completion(
            text=answers[request.case_id],
            model=self.name,
            latency_ms=0.0,
            meta={"fixture": str(self.fixture_dir / f"{source}.yaml")},
        )
