"""Shared fixtures. Every test runs offline: outbound sockets are blocked."""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

import pytest

from agent_eval.models import ContextDoc, EvalCase, JudgeSpec

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _offline_and_repo_root(monkeypatch: pytest.MonkeyPatch) -> None:
    def guard(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("network access is disabled in tests")

    monkeypatch.setattr(socket.socket, "connect", guard)
    monkeypatch.setattr(socket, "create_connection", guard)
    monkeypatch.chdir(REPO)
    for var in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def repo() -> Path:
    return REPO


def make_case(**overrides: Any) -> EvalCase:
    base: dict[str, Any] = {
        "id": "t-1",
        "category": "unit",
        "input": "question?",
        "expected": "answer",
        "context": (ContextDoc("doc-1", "alpha"), ContextDoc("doc-2", "beta")),
        "checks": ({"type": "contains", "value": "answer"},),
        "judge": JudgeSpec("be good", ("refund window", "settings page")),
    }
    base.update(overrides)
    return EvalCase(**base)
