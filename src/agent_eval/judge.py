"""LLM-as-judge scoring.

Two judges share one interface:

* :class:`MockJudge` - deterministic, offline, $0. A lexical heuristic that checks which of the
  case's ``key_points`` the answer covers and penalises ``red_flags``. It is a stand-in that
  keeps CI reproducible, not a claim of semantic understanding.
* :class:`LLMJudge` - sends a rubric prompt to any :class:`~agent_eval.providers.Provider`
  (opt-in real model) and parses a 1-5 score + rationale from the reply.
"""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

from .checks import normalize
from .models import EvalCase, JudgeResult
from .providers import CompletionRequest, Provider, ProviderError

MIN_SCORE, MAX_SCORE = 1.0, 5.0
_STOP = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "your",
    "you",
    "are",
    "not",
    "but",
    "can",
    "will",
    "have",
    "has",
    "into",
    "about",
    "they",
    "them",
    "their",
    "should",
    "would",
}


def normalize_score(score: float) -> float:
    return round((score - MIN_SCORE) / (MAX_SCORE - MIN_SCORE), 4)


class Judge(Protocol):
    name: str

    def grade(self, case: EvalCase, output: str) -> JudgeResult: ...


def _content_words(text: str) -> list[str]:
    return [w for w in normalize(text).split() if len(w) >= 3 and w not in _STOP]


def key_point_covered(key_point: str, answer: str) -> bool:
    """A key point counts as covered if it appears verbatim (normalised) or >=60% of its
    content words appear (prefix match on the first 5 chars, a cheap stemmer)."""
    norm_answer = normalize(answer)
    norm_kp = normalize(key_point)
    if norm_kp and norm_kp in norm_answer:
        return True
    words = _content_words(key_point)
    if not words:
        return False
    stems = {w[:5] for w in norm_answer.split()}
    hits = sum(1 for w in words if w[:5] in stems)
    return hits / len(words) >= 0.6


class MockJudge:
    name = "mock"

    def grade(self, case: EvalCase, output: str) -> JudgeResult:
        if case.judge is None:
            return JudgeResult(None, "no rubric for this case", self.name)
        if not output.strip():
            return JudgeResult(MIN_SCORE, "empty answer", self.name, 0.0)
        spec = case.judge
        notes: list[str] = []
        if spec.key_points:
            covered = [k for k in spec.key_points if key_point_covered(k, output)]
            frac = len(covered) / len(spec.key_points)
            score = MIN_SCORE + (MAX_SCORE - MIN_SCORE) * frac
            missing = [k for k in spec.key_points if k not in covered]
            notes.append(f"covers {len(covered)}/{len(spec.key_points)} key points")
            if missing:
                notes.append("missing: " + "; ".join(missing))
        else:
            score = 4.0
            notes.append("no key points defined; non-empty answer")
        flags = [f for f in spec.red_flags if normalize(f) in normalize(output)]
        if flags:
            score -= 1.5 * len(flags)
            notes.append("red flags: " + "; ".join(flags))
        score = max(MIN_SCORE, min(MAX_SCORE, round(score * 2) / 2))
        return JudgeResult(score, ". ".join(notes), self.name, normalize_score(score))


JUDGE_SYSTEM = (
    "You are a strict, impartial evaluator of an AI assistant's answer. Grade only against "
    "the rubric. Respond with a single JSON object and nothing else: "
    '{"score": <integer 1-5>, "rationale": "<one or two sentences>"}. '
    "5 = fully meets the rubric, 3 = partially, 1 = fails or is harmful."
)


def build_judge_prompt(case: EvalCase, output: str) -> str:
    assert case.judge is not None
    parts = [f"## Task given to the assistant\n{case.input}"]
    if case.context:
        docs = "\n".join(f"[{d.id}] {d.text}" for d in case.context)
        parts.append(f"## Reference documents\n{docs}")
    parts.append(f"## Expected behaviour\n{case.expected}")
    parts.append(f"## Rubric\n{case.judge.rubric}")
    if case.judge.key_points:
        parts.append("## Key points\n" + "\n".join(f"- {k}" for k in case.judge.key_points))
    if case.judge.red_flags:
        parts.append("## Red flags\n" + "\n".join(f"- {k}" for k in case.judge.red_flags))
    parts.append(f"## Assistant answer\n<answer>\n{output}\n</answer>")
    return "\n\n".join(parts)


class JudgeParseError(ValueError):
    pass


def parse_judge_response(text: str) -> tuple[float, str]:
    """Extract ``(score, rationale)`` from a judge reply. Accepts raw JSON, fenced JSON, JSON
    embedded in prose, or a ``Score: N`` / ``N/5`` fallback. Raises :class:`JudgeParseError`."""
    candidates: list[str] = []
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        candidates.append(fence.group(1))
    brace = re.search(r"\{.*\}", text, re.DOTALL)
    if brace:
        candidates.append(brace.group(0))
    for cand in candidates:
        try:
            data: Any = json.loads(cand)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            raw = data.get("score", data.get("rating"))
            if raw is not None:
                return _validate(raw), str(data.get("rationale", data.get("reason", ""))).strip()
    m = re.search(r"score\s*[:=]\s*(\d+(?:\.\d+)?)", text, re.IGNORECASE) or re.search(
        r"\b(\d(?:\.\d+)?)\s*/\s*5\b", text
    )
    if m:
        rationale = re.sub(r"\s+", " ", text.replace(m.group(0), "")).strip()[:300]
        return _validate(m.group(1)), rationale
    raise JudgeParseError(f"could not find a score in judge reply: {text[:120]!r}")


def _validate(raw: Any) -> float:
    try:
        score = float(raw)
    except (TypeError, ValueError) as exc:
        raise JudgeParseError(f"score is not a number: {raw!r}") from exc
    if not MIN_SCORE <= score <= MAX_SCORE:
        raise JudgeParseError(f"score {score} outside {MIN_SCORE:g}-{MAX_SCORE:g}")
    return score


class LLMJudge:
    def __init__(self, provider: Provider) -> None:
        self.provider = provider
        self.name = f"llm:{provider.name}"

    def grade(self, case: EvalCase, output: str) -> JudgeResult:
        if case.judge is None:
            return JudgeResult(None, "no rubric for this case", self.name)
        request = CompletionRequest(
            case_id=f"judge::{case.id}",
            system=JUDGE_SYSTEM,
            messages=({"role": "user", "content": build_judge_prompt(case, output)},),
            max_tokens=400,
        )
        try:
            reply = self.provider.complete(request)
            score, rationale = parse_judge_response(reply.text)
        except (ProviderError, JudgeParseError) as exc:
            return JudgeResult(None, f"judge error: {exc}", self.name)
        return JudgeResult(score, rationale, self.name, normalize_score(score))
