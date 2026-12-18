"""Adapter for any OpenAI-compatible ``/chat/completions`` endpoint.

Only constructed when explicitly selected (``--target openai:<model>``) *and* the API key
env var is present. Keys are read from the environment and never logged.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from typing import Any

from .base import Completion, CompletionRequest, ProviderError

DEFAULT_BASE_URL = "https://api.openai.com/v1"


class OpenAICompatProvider:
    def __init__(
        self,
        model: str,
        *,
        api_key_env: str = "OPENAI_API_KEY",
        base_url: str | None = None,
        timeout: float = 60.0,
    ) -> None:
        key = os.environ.get(api_key_env)
        if not key:
            raise ProviderError(
                f"{api_key_env} is not set; the openai provider is opt-in and needs a key"
            )
        self._api_key = key
        self.model = model
        self.base_url = (base_url or os.environ.get("OPENAI_BASE_URL") or DEFAULT_BASE_URL).rstrip(
            "/"
        )
        self.timeout = timeout
        self.name = f"openai:{model}"

    def __repr__(self) -> str:  # never leak the key
        return f"OpenAICompatProvider(model={self.model!r}, base_url={self.base_url!r})"

    def build_payload(self, request: CompletionRequest) -> dict[str, Any]:
        messages: list[dict[str, str]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        messages.extend(request.messages)
        return {"model": self.model, "messages": messages, "max_tokens": request.max_tokens}

    def complete(self, request: CompletionRequest) -> Completion:
        body = json.dumps(self.build_payload(request)).encode()
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
            method="POST",
        )
        start = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            raise ProviderError(f"{self.name}: HTTP {exc.code}") from None
        except urllib.error.URLError as exc:
            raise ProviderError(f"{self.name}: connection error ({exc.reason})") from None
        latency = (time.perf_counter() - start) * 1000
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.name}: unexpected response shape") from exc
        return Completion(
            text=text,
            model=str(data.get("model", self.model)),
            latency_ms=latency,
            meta={"usage": data.get("usage", {})},
        )
