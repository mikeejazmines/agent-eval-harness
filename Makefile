PY ?= python
TARGETS = -t mock:good -t mock:good@concise -t replay:sample-recording -t mock:degraded

.PHONY: install lint typecheck test evals gate gate-degraded baseline example all

install:
	$(PY) -m pip install -e ".[dev]"

lint:
	ruff check .
	ruff format --check .

typecheck:
	mypy

test:
	pytest

evals:
	agent-eval run $(TARGETS) -o reports/latest --demo-note

gate: evals
	agent-eval gate -r reports/latest/results/mock-good.json -b baselines/mock-good.json

gate-degraded: evals
	agent-eval gate -r reports/latest/results/mock-degraded.json -b baselines/mock-good.json

baseline:
	agent-eval run -t mock:good -o reports/latest --deterministic
	agent-eval baseline -r reports/latest/results/mock-good.json -o baselines/mock-good.json

example:
	agent-eval run $(TARGETS) -o reports/example --deterministic --demo-note \
		--title "Agent eval report (example, mock data)"

all: lint typecheck test gate
