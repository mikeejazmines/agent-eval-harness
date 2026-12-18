"""Run eval cases against a provider and score them."""

from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from . import __version__
from .checks import run_checks
from .config import HarnessConfig
from .judge import Judge
from .models import CaseResult, EvalCase, RunResult
from .providers import CompletionRequest, Provider, ProviderError
from .scoring import aggregate, by_category, mean_component, score_case


def load_prompt_variant(name: str, prompts_dir: str | Path = "prompts") -> str:
    """System-prompt variants live in ``prompts/<name>.md``. Missing ``default`` -> empty."""
    path = Path(prompts_dir) / f"{name}.md"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    if name == "default":
        return ""
    raise ProviderError(f"prompt variant not found: {path}")


def build_request(case: EvalCase, prompt_variant: str, variant_text: str) -> CompletionRequest:
    system = "\n\n".join(p for p in (variant_text, case.system) if p)
    user = case.input
    if case.context:
        docs = "\n".join(
            f"[{d.id}]{' (' + d.title + ')' if d.title else ''} {d.text}" for d in case.context
        )
        user = f"Reference documents:\n{docs}\n\nRequest:\n{case.input}"
    return CompletionRequest(
        case_id=case.id,
        system=system,
        messages=({"role": "user", "content": user},),
        prompt_variant=prompt_variant,
    )


def run_case(
    case: EvalCase,
    provider: Provider,
    judge: Judge,
    cfg: HarnessConfig,
    *,
    prompt_variant: str = "default",
    variant_text: str = "",
) -> CaseResult:
    result = CaseResult(
        case_id=case.id,
        category=case.category,
        weight=case.weight,
        output="",
        tags=list(case.tags),
    )
    request = build_request(case, prompt_variant, variant_text)
    start = time.perf_counter()
    try:
        completion = provider.complete(request)
        result.output = completion.text
        result.latency_ms = round(completion.latency_ms or (time.perf_counter() - start) * 1000, 2)
    except ProviderError as exc:
        result.error = str(exc)
        return score_case(result, [], None, cfg.scoring)
    checks = run_checks(result.output, case)
    verdict = judge.grade(case, result.output) if case.judge else None
    return score_case(result, checks, verdict, cfg.scoring)


def run_suite(
    cases: Sequence[EvalCase],
    provider: Provider,
    judge: Judge,
    cfg: HarnessConfig,
    *,
    label: str | None = None,
    prompt_variant: str = "default",
    deterministic: bool = False,
) -> RunResult:
    variant_text = load_prompt_variant(prompt_variant, cfg.prompts_dir)
    results = [
        run_case(c, provider, judge, cfg, prompt_variant=prompt_variant, variant_text=variant_text)
        for c in cases
    ]
    if deterministic:
        for r in results:
            r.latency_ms = 0.0
    passed = sum(1 for r in results if r.passed)
    total = len(results)
    return RunResult(
        target=label or provider.name,
        judge=judge.name,
        cases=results,
        aggregate=aggregate(results),
        pass_rate=round(passed / total, 4) if total else 0.0,
        passed=passed,
        total=total,
        by_category=by_category(results),
        rule_score=mean_component(results, "rule_score"),
        judge_score=mean_component(results, "judge_score"),
        config={"scoring": cfg.to_dict()["scoring"], "prompt_variant": prompt_variant},
        generated_at="" if deterministic else datetime.now(UTC).replace(microsecond=0).isoformat(),
        harness_version=__version__,
    )
