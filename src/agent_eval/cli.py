"""``agent-eval`` command-line interface.

agent-eval list                                   # show eval cases
agent-eval run -t mock:good -t mock:degraded      # run + write JSON/Markdown reports
agent-eval compare a.json b.json -o report.md     # comparison table from saved results
agent-eval gate -r results.json -b baselines/mock-good.json
agent-eval baseline -r results.json -o baselines/mock-good.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .cases import CaseError, load_cases
from .config import load_config
from .gate import evaluate_gate, load_snapshot, write_baseline
from .judge import Judge, LLMJudge, MockJudge
from .models import RunResult
from .providers import (
    REAL_PROVIDERS,
    Provider,
    ProviderError,
    RecordingProvider,
    build_provider,
    parse_target,
)
from .report import load_run, render_markdown, summary_json, write_json
from .runner import run_suite

DEMO_NOTE = (
    "Generated offline by the deterministic mock provider and mock judge (demo data, $0). "
    "Scores illustrate the harness, not any real model's quality."
)


def _build_judge(spec: str, fixtures_dir: str) -> Judge:
    if spec == "mock":
        return MockJudge()
    target = parse_target(spec)
    return LLMJudge(build_provider(target, fixtures_dir=fixtures_dir))


def _warn_real(spec: str) -> None:
    provider = spec.split(":", 1)[0].split("@", 1)[0]
    if provider in REAL_PROVIDERS:
        print(
            f"note: '{spec}' is a real, billed API provider (explicitly selected).",
            file=sys.stderr,
        )


def cmd_list(args: argparse.Namespace) -> int:
    cases = load_cases(args.cases)
    counts = Counter(c.category for c in cases)
    for c in cases:
        print(f"{c.id:28s} {c.category:22s} w={c.weight:<4g} {','.join(c.tags)}")
    print(f"\n{len(cases)} cases: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    cfg = load_config(args.config)
    cases = load_cases(args.cases, categories=args.category, tags=args.tag, ids=args.id)
    if not cases:
        print("no cases selected", file=sys.stderr)
        return 2
    _warn_real(args.judge)
    judge = _build_judge(args.judge, cfg.fixtures_dir)
    out = Path(args.out)
    runs: list[RunResult] = []
    for spec in args.target or ["mock:good"]:
        _warn_real(spec)
        target = parse_target(spec)
        provider: Provider = build_provider(target, fixtures_dir=cfg.fixtures_dir)
        if args.record:
            provider = RecordingProvider(provider, args.record)
        run = run_suite(
            cases,
            provider,
            judge,
            cfg,
            label=target.label,
            prompt_variant=target.prompt_variant,
            deterministic=args.deterministic,
        )
        path = write_json(run, out / "results" / f"{target.slug}.json")
        errors = sum(1 for c in run.cases if c.error)
        print(
            f"[{run.target}] aggregate={run.aggregate:.3f} passed={run.passed}/{run.total} "
            f"errors={errors} -> {path}"
        )
        runs.append(run)
    md = render_markdown(runs, title=args.title, note=DEMO_NOTE if args.demo_note else None)
    (out / "report.md").write_text(md, encoding="utf-8")
    (out / "summary.json").write_text(
        json.dumps(summary_json(runs), indent=2) + "\n", encoding="utf-8"
    )
    print(f"report -> {out / 'report.md'}")
    if args.fail_under is not None and any(r.aggregate < args.fail_under for r in runs):
        print(f"aggregate below --fail-under {args.fail_under}", file=sys.stderr)
        return 1
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    runs = [load_run(p) for p in args.results]
    md = render_markdown(runs, title=args.title, note=DEMO_NOTE if args.demo_note else None)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(md, encoding="utf-8")
        print(f"comparison -> {args.out}")
    else:
        print(md)
    return 0


def cmd_gate(args: argparse.Namespace) -> int:
    cfg = load_config(args.config).gate
    if args.max_drop is not None:
        cfg.max_aggregate_drop = args.max_drop
    if args.max_category_drop is not None:
        cfg.max_category_drop = args.max_category_drop if args.max_category_drop >= 0 else None
    if args.allow_new_failures:
        cfg.fail_on_new_failures = False
    result = evaluate_gate(load_snapshot(args.results), load_snapshot(args.baseline), cfg)
    print(result.render())
    md = result.render(markdown=True)
    if args.markdown:
        Path(args.markdown).parent.mkdir(parents=True, exist_ok=True)
        Path(args.markdown).write_text(md, encoding="utf-8")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(md + "\n")
    return 0 if result.passed else 1


def cmd_baseline(args: argparse.Namespace) -> int:
    run = load_run(args.results)
    path = write_baseline(run, args.out)
    print(f"baseline updated -> {path} (aggregate {run.aggregate:.3f}, {run.passed}/{run.total})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="agent-eval", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--version", action="version", version=f"agent-eval {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--config", default="eval_config.yaml", help="harness config YAML")

    sp = sub.add_parser("list", help="list eval cases")
    sp.add_argument("--cases", default="evals")
    sp.set_defaults(func=cmd_list)

    sp = sub.add_parser("run", help="run the eval suite against one or more targets")
    common(sp)
    sp.add_argument(
        "-t",
        "--target",
        action="append",
        help="provider[:model][@prompt_variant]; repeatable (default mock:good)",
    )
    sp.add_argument("--judge", default="mock", help="'mock' (default) or a target spec")
    sp.add_argument("--cases", default="evals")
    sp.add_argument("--category", action="append")
    sp.add_argument("--tag", action="append")
    sp.add_argument("--id", action="append")
    sp.add_argument("-o", "--out", default="reports/latest")
    sp.add_argument("--record", help="append every output to this replay JSONL file")
    sp.add_argument("--title", default="Agent eval report")
    sp.add_argument("--demo-note", action="store_true", help="label the report as mock/demo data")
    sp.add_argument(
        "--deterministic",
        action="store_true",
        help="omit timestamps/latency so output is byte-for-byte reproducible",
    )
    sp.add_argument("--fail-under", type=float)
    sp.set_defaults(func=cmd_run)

    sp = sub.add_parser("compare", help="render a comparison report from saved results")
    sp.add_argument("results", nargs="+")
    sp.add_argument("-o", "--out")
    sp.add_argument("--title", default="Agent eval comparison")
    sp.add_argument("--demo-note", action="store_true")
    sp.set_defaults(func=cmd_compare)

    sp = sub.add_parser("gate", help="fail (exit 1) if results regressed vs the baseline")
    common(sp)
    sp.add_argument("-r", "--results", required=True)
    sp.add_argument("-b", "--baseline", required=True)
    sp.add_argument("--max-drop", type=float, help="allowed aggregate drop (default from config)")
    sp.add_argument("--max-category-drop", type=float, help="per-category tolerance; <0 disables")
    sp.add_argument(
        "--allow-new-failures",
        action="store_true",
        help="warn instead of fail when a previously passing case fails",
    )
    sp.add_argument("--markdown", help="also write the gate verdict as Markdown")
    sp.set_defaults(func=cmd_gate)

    sp = sub.add_parser("baseline", help="write/update a baseline from a results file")
    sp.add_argument("-r", "--results", required=True)
    sp.add_argument("-o", "--out", required=True)
    sp.set_defaults(func=cmd_baseline)
    return p


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        rc: int = args.func(args)
    except (CaseError, ProviderError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return rc


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
