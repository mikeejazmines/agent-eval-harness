"""Provider interface: anything that turns a prompt into an answer."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


class ProviderError(RuntimeError):
    """Raised when a provider cannot produce an answer."""


@dataclass(frozen=True)
class CompletionRequest:
    case_id: str
    system: str
    messages: tuple[dict[str, str], ...]
    prompt_variant: str = "default"
    max_tokens: int = 1024

    def fingerprint(self) -> str:
        """Stable hash of the prompt, used by record/replay to detect prompt drift."""
        blob = json.dumps(
            {"system": self.system, "messages": list(self.messages)}, sort_keys=True
        ).encode()
        return hashlib.sha256(blob).hexdigest()[:16]


@dataclass
class Completion:
    text: str
    model: str
    latency_ms: float = 0.0
    meta: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class Provider(Protocol):
    """A target agent / model. ``name`` is used as the label in reports."""

    name: str

    def complete(self, request: CompletionRequest) -> Completion: ...
