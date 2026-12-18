"""Load and validate eval cases stored as YAML under ``evals/``."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from .checks import CHECKS
from .models import ContextDoc, EvalCase, JudgeSpec


class CaseError(ValueError):
    """Raised when an eval case file is malformed."""


REQUIRED = ("id", "category", "input", "expected")


def _parse_context(raw: Any, case_id: str) -> tuple[ContextDoc, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (ContextDoc(id="doc-1", text=raw),)
    if not isinstance(raw, list):
        raise CaseError(f"{case_id}: context must be a string or a list of docs")
    docs: list[ContextDoc] = []
    for i, item in enumerate(raw, start=1):
        if isinstance(item, str):
            docs.append(ContextDoc(id=f"doc-{i}", text=item))
        elif isinstance(item, dict) and "text" in item:
            docs.append(
                ContextDoc(
                    id=str(item.get("id", f"doc-{i}")),
                    text=str(item["text"]),
                    title=str(item.get("title", "")),
                )
            )
        else:
            raise CaseError(f"{case_id}: context item {i} must be a string or have 'text'")
    return tuple(docs)


def parse_case(raw: dict[str, Any], source: str = "") -> EvalCase:
    if not isinstance(raw, dict):
        raise CaseError(f"{source}: each case must be a mapping")
    missing = [k for k in REQUIRED if not raw.get(k)]
    if missing:
        raise CaseError(f"{source}: case {raw.get('id', '?')} missing fields: {missing}")
    case_id = str(raw["id"])
    checks = raw.get("checks") or []
    if not isinstance(checks, list):
        raise CaseError(f"{case_id}: checks must be a list")
    for chk in checks:
        if not isinstance(chk, dict) or "type" not in chk:
            raise CaseError(f"{case_id}: every check needs a 'type'")
        if chk["type"] not in CHECKS:
            raise CaseError(f"{case_id}: unknown check type {chk['type']!r}")
    judge_raw = raw.get("judge")
    judge = None
    if judge_raw:
        if not isinstance(judge_raw, dict) or not judge_raw.get("rubric"):
            raise CaseError(f"{case_id}: judge needs a 'rubric'")
        judge = JudgeSpec(
            rubric=str(judge_raw["rubric"]).strip(),
            key_points=tuple(str(k) for k in judge_raw.get("key_points", []) or []),
            red_flags=tuple(str(k) for k in judge_raw.get("red_flags", []) or []),
        )
    if not checks and judge is None:
        raise CaseError(f"{case_id}: needs at least one check or a judge rubric")
    weight = float(raw.get("weight", 1.0))
    if weight <= 0:
        raise CaseError(f"{case_id}: weight must be > 0")
    return EvalCase(
        id=case_id,
        category=str(raw["category"]),
        input=str(raw["input"]).strip(),
        expected=str(raw["expected"]).strip(),
        tags=tuple(str(t) for t in raw.get("tags", []) or []),
        system=str(raw.get("system", "") or "").strip(),
        context=_parse_context(raw.get("context"), case_id),
        checks=tuple(dict(c) for c in checks),
        judge=judge,
        weight=weight,
        source_file=source,
    )


def _iter_files(path: Path) -> Iterable[Path]:
    if path.is_file():
        yield path
        return
    yield from sorted(p for p in path.rglob("*") if p.suffix in {".yaml", ".yml"})


def load_cases(
    path: str | Path,
    *,
    categories: Iterable[str] | None = None,
    tags: Iterable[str] | None = None,
    ids: Iterable[str] | None = None,
) -> list[EvalCase]:
    root = Path(path)
    if not root.exists():
        raise CaseError(f"cases path not found: {root}")
    cases: list[EvalCase] = []
    seen: set[str] = set()
    for file in _iter_files(root):
        data = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
        items = data.get("cases", []) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise CaseError(f"{file}: expected a list of cases or a mapping with 'cases'")
        for raw in items:
            case = parse_case(raw, source=str(file))
            if case.id in seen:
                raise CaseError(f"duplicate case id {case.id!r} in {file}")
            seen.add(case.id)
            cases.append(case)
    cat_f = set(categories or [])
    tag_f = set(tags or [])
    id_f = set(ids or [])
    if cat_f:
        cases = [c for c in cases if c.category in cat_f]
    if tag_f:
        cases = [c for c in cases if tag_f & set(c.tags)]
    if id_f:
        cases = [c for c in cases if c.id in id_f]
    return cases
