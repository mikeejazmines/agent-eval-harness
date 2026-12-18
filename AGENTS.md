# AGENTS.md

Guide for AI coding agents (and humans) working on **agent-eval-harness**.

## What this repo is

A small, readable, regression-gated eval harness for LLM agents:
- 40 YAML eval cases across 7 categories (`evals/`).
- Deterministic rule checks (`checks.py`) + 1-5 rubric judge (`judge.py`).
- Side-by-side comparison reports in Markdown and JSON (`report.py`).
- A CI regression gate (`gate.py`) that exits non-zero when scores drop against a committed baseline (`baselines/mock-good.json`).

## Core invariants (do not break)

1. **Offline, deterministic, $0 by default.** Unit tests, CI, and the default CLI path must never make network calls or require API keys. `tests/conftest.py` blocks outbound sockets globally.
2. **Real-model providers are opt-in only.** `anthropic` and `openai` are only constructed when explicitly requested via `--target` or `--judge`, read keys from environment variables only, and must never log or leak keys in `repr()` or error messages.
3. **No silent model fallbacks.** An eval must measure the exact model it names; refusals and errors must be recorded as-is.
4. **Baseline stays in sync.** `tests/test_eval_suite.py` asserts that `baselines/mock-good.json` matches the current `mock:good` run. Whenever you add/edit cases, fixtures, or scoring, update the baseline with `make baseline` and commit it in the same change.
5. **Keep dependencies minimal.** Core runtime dependencies are only `PyYAML` and `jsonschema`. Prefer the Python 3.11+ standard library over adding packages.
6. **Label mock data honestly.** Demo/mock reports use `--demo-note` so mock scores are never mistaken for real model benchmarks.

## Repository map

| Path | Role |
| --- | --- |
| `src/agent_eval/models.py` | Dataclasses for cases, check/judge results, and run results |
| `src/agent_eval/config.py` | Load `eval_config.yaml` (scoring weights, pass threshold, gate tolerances) |
| `src/agent_eval/cases.py` | Load and validate YAML cases from `evals/` |
| `src/agent_eval/checks.py` | Rule-based check registry (`@register(...)`) |
| `src/agent_eval/judge.py` | `MockJudge` (lexical heuristic) and `LLMJudge` (rubric prompt + reply parser) |
| `src/agent_eval/scoring.py` | Rule/judge weighting, critical checks, weighted aggregates |
| `src/agent_eval/runner.py` | Prompt assembly (`prompts/<variant>.md` + context docs) and suite execution |
| `src/agent_eval/report.py` | JSON writer/loader and Markdown comparison tables |
| `src/agent_eval/gate.py` | Baseline snapshots and regression gate evaluation |
| `src/agent_eval/cli.py` | `agent-eval` CLI (`list`, `run`, `compare`, `gate`, `baseline`) |
| `src/agent_eval/providers/` | `base.py` (`Provider` protocol), `mock.py`, `replay.py`, `anthropic_provider.py`, `openai_compat.py` |
| `evals/*.yaml` | 40 eval cases grouped by category |
| `prompts/*.md` | System prompt variants (`default.md`, `concise.md`) |
| `fixtures/mock/*.yaml` | Deterministic fixture answers (`good`, `degraded`, `good@concise`, `alt-model`) |
| `fixtures/replay/*.jsonl` | Recorded outputs for $0 replay |
| `baselines/mock-good.json` | Committed regression-gate baseline |
| `reports/example/` | Committed example report and gate verdicts (mock data) |
| `tests/` | Offline pytest suite (strictly no network) |
| `.github/workflows/ci.yml` | Lint, mypy strict, pytest (Py 3.11-3.13), eval gate + degraded self-check |

## Common tasks

### Add an eval case
1. Add the case under `evals/` with a unique `id`, `category`, `input`, `expected`, and at least one `check` or `judge` rubric.
2. Add the expected answer in `fixtures/mock/good.yaml` (and optionally a failing answer in `fixtures/mock/degraded.yaml`).
3. Run `pytest` to verify the new case passes on `mock:good`.
4. Refresh the baseline and example artifacts: `make baseline && make example`.
5. Commit the case, fixture, and updated baseline together.

### Add a rule check
1. Implement `check_<name>(output: str, spec: dict[str, Any], case: EvalCase | None) -> tuple[bool, str]` in `src/agent_eval/checks.py` and decorate it with `@register("<name>")`.
2. Add pass/fail unit tests in `tests/test_checks.py`.
3. Document the check in `README.md` under **Rule checks**.

### Add a provider
1. Implement the `Provider` protocol (`name: str` and `complete(request: CompletionRequest) -> Completion`) in `src/agent_eval/providers/`.
2. Register it in `src/agent_eval/providers/__init__.py` (`parse_target`, `build_provider`, and `REAL_PROVIDERS` if it calls a billed API).
3. Ensure `__repr__` and error messages never expose API keys.
4. Add offline unit tests in `tests/test_providers.py` (never hit the network).

### Add a prompt variant
1. Create `prompts/<variant>.md`.
2. Optionally create `fixtures/mock/good@<variant>.yaml` (with `inherits: good`) to model how the mock provider responds under that prompt.
3. Run `agent-eval run -t mock:good -t mock:good@<variant> -o reports/latest`.

## Code style & verification

- Python 3.11+, `from __future__ import annotations`, strict typing (`mypy --strict`).
- Formatting and linting: Ruff (`line-length = 100`, rules `E, F, W, I, B, UP, SIM, RUF`).
- Keep functions small, direct, and easy to read. Avoid speculative abstractions.

Run all checks before finishing any change:

```bash
ruff check .
ruff format --check .
mypy
pytest --cov=agent_eval --cov-report=term-missing
make gate
```

Confirm the gate still catches regressions (should exit `1`):

```bash
make gate-degraded
```
