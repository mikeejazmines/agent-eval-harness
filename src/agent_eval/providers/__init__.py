"""Provider registry and target-spec parsing.

A *target spec* is ``provider[:model][@prompt_variant]``, e.g.::

    mock:good              offline canned answers (default)
    mock:degraded          deliberately worse canned answers
    replay:sample-recording@concise
    anthropic:claude-opus-5-5@default   (opt-in, needs ANTHROPIC_API_KEY)
    openai:<model>                      (opt-in, needs OPENAI_API_KEY)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .base import Completion, CompletionRequest, Provider, ProviderError
from .mock import MockProvider
from .replay import RecordingProvider, ReplayProvider

REAL_PROVIDERS = {"anthropic", "openai"}


@dataclass(frozen=True)
class TargetSpec:
    provider: str
    model: str
    prompt_variant: str = "default"

    @property
    def label(self) -> str:
        base = f"{self.provider}:{self.model}" if self.model else self.provider
        return base if self.prompt_variant == "default" else f"{base}@{self.prompt_variant}"

    @property
    def slug(self) -> str:
        return "".join(
            c if c.isalnum() or c in "-_." else "-" for c in self.label.replace(":", "-")
        )


def parse_target(spec: str) -> TargetSpec:
    spec = spec.strip()
    if not spec:
        raise ProviderError("empty target spec")
    variant = "default"
    if "@" in spec:
        spec, variant = spec.rsplit("@", 1)
    provider, _, model = spec.partition(":")
    defaults = {"mock": "good", "anthropic": "claude-opus-5-5"}
    model = model or defaults.get(provider, "")
    if provider not in {"mock", "replay", *REAL_PROVIDERS}:
        raise ProviderError(
            f"unknown provider {provider!r} (expected mock, replay, anthropic, openai)"
        )
    if provider in {"replay", "openai"} and not model:
        raise ProviderError(f"{provider} target needs a name, e.g. {provider}:<name>")
    return TargetSpec(provider, model, variant or "default")


def build_provider(
    target: TargetSpec,
    *,
    fixtures_dir: str | Path = "fixtures",
) -> Provider:
    base = Path(fixtures_dir)
    if target.provider == "mock":
        return MockProvider(target.model, base / "mock")
    if target.provider == "replay":
        return ReplayProvider(target.model, base / "replay")
    if target.provider == "anthropic":
        from .anthropic_provider import AnthropicProvider

        return AnthropicProvider(target.model)
    if target.provider == "openai":
        from .openai_compat import OpenAICompatProvider

        return OpenAICompatProvider(target.model)
    raise ProviderError(f"unknown provider {target.provider!r}")


__all__ = [
    "REAL_PROVIDERS",
    "Completion",
    "CompletionRequest",
    "MockProvider",
    "Provider",
    "ProviderError",
    "RecordingProvider",
    "ReplayProvider",
    "TargetSpec",
    "build_provider",
    "parse_target",
]
