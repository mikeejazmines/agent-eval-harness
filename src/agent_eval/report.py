"""JSON + Markdown reports, including the model/prompt comparison table."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .models import RunResult


def write_json(run: RunResult, path: str | Path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(run.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return p


def load_run(path: str | Path) -> RunResult:
    return RunResult.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def _fmt(v: float | None) -> str:
    return "–" if v is None else f"{v:.2f}"


def _pct(v: float) -> str:
    return f"{v * 100:.0f}%"


def _esc(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _table(header: Sequence[str], rows: Sequence[Sequence[str]], align: str = "l") -> list[str]:
    seps = [":---" if i == 0 else "---:" for i in range(len(header))]
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join(seps) + " |"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return out


def summary_rows(runs: Sequence[RunResult]) -> list[list[str]]:
    return [
        [
            f"`{r.target}`",
            f"**{r.aggregate:.3f}**",
            f"{r.passed}/{r.total} ({_pct(r.pass_rate)})",
            _fmt(r.rule_score),
            _fmt(r.judge_score),
            r.judge,
        ]
        for r in runs
    ]


def category_table(runs: Sequence[RunResult]) -> list[str]:
    cats = sorted({c for r in runs for c in r.by_category})
    best = {cat: max(r.by_category.get(cat, 0.0) for r in runs) for cat in cats}
    rows: list[list[str]] = []
    for cat in cats:
        cells = [cat]
        for r in runs:
            v = r.by_category.get(cat)
            txt = _fmt(v)
            if v is not None and len(runs) > 1 and v == best[cat]:
                txt = f"**{txt}**"
            cells.append(txt)
        rows.append(cells)
    rows.append(["**aggregate (weighted)**", *[f"**{r.aggregate:.3f}**" for r in runs]])
    rows.append(["pass rate", *[_pct(r.pass_rate) for r in runs]])
    return _table(["category", *[f"`{r.target}`" for r in runs]], rows)


def case_table(runs: Sequence[RunResult]) -> list[str]:
    order: list[str] = []
    cat_of: dict[str, str] = {}
    for r in runs:
        for c in r.cases:
            if c.case_id not in cat_of:
                order.append(c.case_id)
                cat_of[c.case_id] = c.category
    index = [{c.case_id: c for c in r.cases} for r in runs]
    rows: list[list[str]] = []
    for cid in order:
        cells = [f"`{cid}`", cat_of[cid]]
        for idx in index:
            hit = idx.get(cid)
            if hit is None:
                cells.append("n/a")
            elif hit.error:
                cells.append("ERR ❌")
            else:
                cells.append(f"{hit.score:.2f} {'✅' if hit.passed else '❌'}")
        rows.append(cells)
    return _table(["case", "category", *[f"`{r.target}`" for r in runs]], rows)


def failure_details(run: RunResult, limit: int = 50) -> list[str]:
    failed = [c for c in run.cases if not c.passed]
    if not failed:
        return [f"All {run.total} cases passed for `{run.target}`."]
    lines: list[str] = []
    for c in failed[:limit]:
        lines.append(f"- **`{c.case_id}`** ({c.category}) score {c.score:.2f}")
        if c.error:
            lines.append(f"  - error: {_esc(c.error)}")
        for chk in c.checks:
            if not chk.passed:
                crit = " (critical)" if chk.critical else ""
                lines.append(f"  - ✗ `{_esc(chk.name)}`{crit}: {_esc(chk.reason)}")
        if c.judge and c.judge.score is not None:
            lines.append(f"  - judge {c.judge.score:g}/5: {_esc(c.judge.rationale)}")
    if len(failed) > limit:
        lines.append(f"- … and {len(failed) - limit} more")
    return lines


def render_markdown(
    runs: Sequence[RunResult], *, title: str = "Agent eval report", note: str | None = None
) -> str:
    if not runs:
        raise ValueError("no runs to report")
    lines = [f"# {title}", ""]
    if note:
        lines += [f"> {note}", ""]
    cases = {c.case_id for r in runs for c in r.cases}
    stamp = next((r.generated_at for r in runs if r.generated_at), "")
    lines += [
        f"- Targets compared: {len(runs)}",
        f"- Eval cases: {len(cases)}",
        f"- Judge: {', '.join(sorted({r.judge for r in runs}))}",
    ]
    if stamp:
        lines.append(f"- Generated: {stamp}")
    lines += ["", "## Summary", ""]
    lines += _table(
        ["target", "aggregate", "passed", "rule score", "judge score", "judge"], summary_rows(runs)
    )
    lines += [
        "",
        "## Comparison by category",
        "",
        "Rows = category, columns = model / prompt variant, cells = weighted mean score"
        " (0-1). Best per row in bold.",
        "",
    ]
    lines += category_table(runs)
    lines += ["", "## Per-case comparison", "", "✅ = case passed, ❌ = failed.", ""]
    lines += case_table(runs)
    lines += ["", "## Failures", ""]
    for r in runs:
        lines += [f"### `{r.target}`", ""]
        lines += failure_details(r)
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def summary_json(runs: Sequence[RunResult]) -> dict[str, Any]:
    return {
        "targets": [
            {
                "target": r.target,
                "aggregate": r.aggregate,
                "pass_rate": r.pass_rate,
                "passed": r.passed,
                "total": r.total,
                "by_category": r.by_category,
                "rule_score": r.rule_score,
                "judge_score": r.judge_score,
                "judge": r.judge,
            }
            for r in runs
        ]
    }
