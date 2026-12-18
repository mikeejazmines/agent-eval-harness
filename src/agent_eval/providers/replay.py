"""Record real-model outputs once, replay them forever at $0.

Recordings are JSONL files (``fixtures/replay/<name>.jsonl``); one line per case::

    {"case_id": "...", "prompt_variant": "default", "prompt_sha": "...", "model": "...",
     "output": "...", "recorded_at": "..."}
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from .base import Completion, CompletionRequest, Provider, ProviderError

DEFAULT_REPLAY_DIR = Path("fixtures/replay")


class ReplayProvider:
    def __init__(
        self,
        recording: str,
        replay_dir: str | Path | None = None,
        *,
        strict_prompt: bool = False,
    ) -> None:
        base = Path(replay_dir) if replay_dir else DEFAULT_REPLAY_DIR
        path = Path(recording)
        if not path.suffix:
            path = base / f"{recording}.jsonl"
        if not path.exists():
            raise ProviderError(f"replay recording not found: {path}")
        self.path = path
        self.strict_prompt = strict_prompt
        self.name = f"replay:{path.stem}"
        self.records: dict[tuple[str, str], dict[str, str]] = {}
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ProviderError(f"{path}:{lineno}: bad JSON ({exc.msg})") from exc
            key = (str(rec["case_id"]), str(rec.get("prompt_variant", "default")))
            self.records[key] = rec

    def complete(self, request: CompletionRequest) -> Completion:
        rec = self.records.get((request.case_id, request.prompt_variant))
        if rec is None:
            raise ProviderError(
                f"no recording for {request.case_id} (prompt variant {request.prompt_variant!r})"
                f" in {self.path}"
            )
        drift = rec.get("prompt_sha") not in (None, "", request.fingerprint())
        if drift and self.strict_prompt:
            raise ProviderError(f"prompt changed since {request.case_id} was recorded")
        return Completion(
            text=str(rec["output"]),
            model=str(rec.get("model", self.name)),
            meta={"recording": str(self.path), "prompt_drift": drift},
        )


class RecordingProvider:
    """Wraps another provider and appends every completion to a replay JSONL file."""

    def __init__(self, inner: Provider, path: str | Path) -> None:
        self.inner = inner
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.name = inner.name

    def complete(self, request: CompletionRequest) -> Completion:
        result = self.inner.complete(request)
        rec = {
            "case_id": request.case_id,
            "prompt_variant": request.prompt_variant,
            "prompt_sha": request.fingerprint(),
            "model": result.model,
            "output": result.text,
            "recorded_at": datetime.now(UTC).replace(microsecond=0).isoformat(),
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return result
