"""Adapter for the Anthropic Messages API via the official ``anthropic`` SDK.

Install with ``pip install -e ".[anthropic]"``. Only constructed when explicitly selected
(``--target anthropic:<model>``) and ``ANTHROPIC_API_KEY`` is set.

Note: server-side model fallbacks are deliberately *not* enabled - an eval must measure the
model it names, so a refusal is recorded as a refusal rather than silently re-routed.
"""

from __future__ import annotations

import os
import time
from typing import Any

from .base import Completion, CompletionRequest, ProviderError

DEFAULT_MODEL = "claude-opus-5-5"


class AnthropicProvider:
    def __init__(
        self, model: str = DEFAULT_MODEL, *, api_key_env: str = "ANTHROPIC_API_KEY"
    ) -> None:
        if not os.environ.get(api_key_env):
            raise ProviderError(
                f"{api_key_env} is not set; the anthropic provider is opt-in and needs a key"
            )
        try:
            import anthropic
        except ImportError as exc:  # pragma: no cover - depends on optional extra
            raise ProviderError(
                'install the optional extra: pip install -e ".[anthropic]"'
            ) from exc
        self._anthropic: Any = anthropic
        self._client: Any = anthropic.Anthropic(api_key=os.environ[api_key_env])
        self.model = model or DEFAULT_MODEL
        self.name = f"anthropic:{self.model}"

    def __repr__(self) -> str:
        return f"AnthropicProvider(model={self.model!r})"

    def complete(self, request: CompletionRequest) -> Completion:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max(request.max_tokens, 4096),
            "messages": list(request.messages),
        }
        if request.system:
            kwargs["system"] = request.system
        start = time.perf_counter()
        try:
            msg = self._client.messages.create(**kwargs)
        except self._anthropic.RateLimitError:
            raise ProviderError(f"{self.name}: rate limited") from None
        except self._anthropic.APIStatusError as exc:
            raise ProviderError(f"{self.name}: HTTP {exc.status_code}") from None
        except self._anthropic.APIConnectionError:
            raise ProviderError(f"{self.name}: connection error") from None
        latency = (time.perf_counter() - start) * 1000
        text = "".join(getattr(b, "text", "") for b in msg.content if b.type == "text")
        meta: dict[str, Any] = {"stop_reason": msg.stop_reason}
        if msg.stop_reason == "refusal":
            meta["refusal"] = True
        usage = getattr(msg, "usage", None)
        if usage is not None:
            meta["usage"] = {
                "input_tokens": getattr(usage, "input_tokens", None),
                "output_tokens": getattr(usage, "output_tokens", None),
            }
        return Completion(text=text, model=self.model, latency_ms=latency, meta=meta)
