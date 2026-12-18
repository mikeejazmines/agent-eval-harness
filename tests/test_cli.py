from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_eval.cli import main


def test_list(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["list"]) == 0
    assert "40 cases" in capsys.readouterr().out


def test_run_compare_gate_baseline(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    assert (
        main(
            [
                "run",
                "-t",
                "mock:good",
                "-t",
                "mock:degraded",
                "-o",
                str(out),
                "--deterministic",
                "--demo-note",
            ]
        )
        == 0
    )
    good, bad = out / "results" / "mock-good.json", out / "results" / "mock-degraded.json"
    report = (out / "report.md").read_text()
    assert "demo data" in report and "`mock:degraded`" in report
    assert json.loads((out / "summary.json").read_text())["targets"][0]["target"] == "mock:good"

    base = tmp_path / "baseline.json"
    assert main(["baseline", "-r", str(good), "-o", str(base)]) == 0

    summary = tmp_path / "step_summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert main(["gate", "-r", str(good), "-b", str(base)]) == 0
    md = tmp_path / "gate.md"
    assert main(["gate", "-r", str(bad), "-b", str(base), "--markdown", str(md)]) == 1
    assert "FAILED" in capsys.readouterr().out
    assert "Regressions" in md.read_text() and "Regressions" in summary.read_text()
    # loosened tolerances let the same run through
    assert (
        main(
            [
                "gate",
                "-r",
                str(bad),
                "-b",
                str(base),
                "--max-drop",
                "1",
                "--max-category-drop",
                "-1",
                "--allow-new-failures",
            ]
        )
        == 0
    )

    cmp_md = tmp_path / "cmp.md"
    assert main(["compare", str(good), str(bad), "-o", str(cmp_md)]) == 0
    assert "Comparison by category" in cmp_md.read_text()
    assert main(["compare", str(good)]) == 0


def test_run_fail_under_and_filters(tmp_path: Path) -> None:
    args = ["run", "-t", "mock:degraded", "-o", str(tmp_path), "--category", "safety"]
    assert main([*args, "--fail-under", "0.99"]) == 1
    assert main(["run", "-o", str(tmp_path), "--id", "nope"]) == 2


def test_record_flag(tmp_path: Path) -> None:
    rec = tmp_path / "rec.jsonl"
    assert (
        main(
            [
                "run",
                "-t",
                "mock:good",
                "-o",
                str(tmp_path),
                "--category",
                "safety",
                "--record",
                str(rec),
            ]
        )
        == 0
    )
    assert len(rec.read_text().splitlines()) == 6


def test_errors_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["run", "-t", "bogus:x", "-o", str(tmp_path)]) == 2
    assert main(["run", "-t", "anthropic:claude-opus-5-5", "-o", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert "ANTHROPIC_API_KEY" in err and "real, billed" in err
    assert main(["run", "-t", "mock:good@no-such-prompt", "-o", str(tmp_path)]) == 2
    assert main(["gate", "-r", "missing.json", "-b", "missing.json"]) == 2
