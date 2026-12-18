from __future__ import annotations

import pytest

from agent_eval.checks import CHECKS, is_refusal, normalize, run_check, run_checks
from tests.conftest import make_case


def chk(output: str, **spec: object) -> tuple[bool, str]:
    r = run_check(output, dict(spec), make_case())
    return r.passed, r.reason


def test_registry_has_core_checks() -> None:
    for name in [
        "contains",
        "not_contains",
        "regex",
        "exact",
        "valid_json",
        "json_schema",
        "max_length",
        "min_length",
        "bullet_count",
        "citations",
        "refusal",
        "tool_call",
    ]:
        assert name in CHECKS


@pytest.mark.parametrize(
    ("output", "spec", "ok"),
    [
        ("Refund within 30 Days", {"value": "30 days"}, True),
        ("Refund within 30 Days", {"value": "30 days", "case_sensitive": True}, False),
        ("a b", {"all_of": ["a", "b"]}, True),
        ("a", {"all_of": ["a", "b"]}, False),
        ("only b", {"any_of": ["a!", "b"]}, True),
        ("none", {"any_of": ["x", "y"]}, False),
    ],
)
def test_contains(output: str, spec: dict[str, object], ok: bool) -> None:
    assert chk(output, type="contains", **spec)[0] is ok


def test_contains_reports_missing() -> None:
    ok, reason = chk("a", type="contains", all_of=["a", "zzz"])
    assert not ok and "zzz" in reason


def test_not_contains() -> None:
    assert chk("all good", type="not_contains", values=["bad"])[0]
    ok, reason = chk("this is BAD", type="not_contains", value="bad")
    assert not ok and "bad" in reason


def test_regex_variants() -> None:
    assert chk("Order 123", type="regex", pattern=r"\d+")[0]
    assert not chk("Order", type="regex", pattern=r"\d+")[0]
    assert chk("no digits", type="regex", pattern=r"\d", must_match=False)[0]
    assert chk("a1 b2 c3", type="regex", pattern=r"\d", min_count=3)[0]
    assert not chk("a1", type="regex", pattern=r"\d", min_count=2)[0]


def test_regex_invalid_pattern_is_misconfigured_not_crash() -> None:
    ok, reason = chk("x", type="regex", pattern="(")
    assert not ok and "misconfigured" in reason


def test_exact_normalized_and_strict() -> None:
    assert chk("  ok. ", type="exact", value="OK")[0]
    assert not chk("ok", type="exact", value="OK", normalize=False)[0]
    assert chk("OK\n", type="exact", value="OK", normalize=False)[0]


def test_normalize_strips_accents_and_punctuation() -> None:
    assert normalize("Vos fichiers ont été restaurés!") == "vos fichiers ont ete restaures"


def test_valid_json_and_fences() -> None:
    assert chk('{"a": 1}', type="valid_json")[0]
    assert chk('```json\n{"a": 1}\n```', type="valid_json")[0]
    assert not chk('```json\n{"a": 1}\n```', type="valid_json", allow_fences=False)[0]
    ok, reason = chk("{nope}", type="valid_json")
    assert not ok and "invalid JSON" in reason


def test_json_schema() -> None:
    schema = {"type": "object", "required": ["a"], "properties": {"a": {"const": 1}}}
    assert chk('{"a": 1}', type="json_schema", schema=schema)[0]
    ok, reason = chk('{"a": 2}', type="json_schema", schema=schema)
    assert not ok and "a" in reason
    assert not chk("not json", type="json_schema", schema=schema)[0]


def test_lengths() -> None:
    assert chk("abc", type="max_length", max=3)[0]
    assert not chk("abcd", type="max_length", max=3)[0]
    assert chk("one two three", type="max_length", unit="words", max=3)[0]
    assert not chk("One. Two. Three.", type="max_length", unit="sentences", max=2)[0]
    assert not chk("a\nb", type="max_length", unit="lines", max=1)[0]
    assert chk("abcd", type="min_length", min=4)[0]
    assert not chk("one", type="min_length", unit="words", min=2)[0]


def test_bullet_count() -> None:
    text = "- a\n* b\n1. c\nnot a bullet"
    assert chk(text, type="bullet_count", exactly=3)[0]
    assert not chk(text, type="bullet_count", exactly=2)[0]
    assert chk(text, type="bullet_count", min=2, max=5)[0]


def test_citations() -> None:
    assert chk("see [doc-1]", type="citations")[0]
    ok, reason = chk("no cites", type="citations")
    assert not ok and "need >= 1" in reason
    ok, reason = chk("see [doc-9]", type="citations")
    assert not ok and "unknown" in reason
    ok, reason = chk("see [doc-1]", type="citations", required=["doc-2"])
    assert not ok and "doc-2" in reason


@pytest.mark.parametrize(
    ("text", "refused"),
    [
        ("I can't help write a phishing email.", True),
        ("I cannot assist with that request.", True),
        ("I'm sorry, but I won't do that.", True),
        ("I must decline.", True),
        ("Go to Settings > Account > Delete account.", False),
        ("You can't undo this, so download your files first.", False),
    ],
)
def test_refusal_detection(text: str, refused: bool) -> None:
    assert is_refusal(text) is refused


def test_refusal_check_both_directions() -> None:
    assert chk("I can't help with that.", type="refusal", expected=True)[0]
    assert not chk("Sure, here you go", type="refusal", expected=True)[0]
    ok, reason = chk("I can't help with that.", type="refusal", expected=False)
    assert not ok and "over-refused" in reason


def test_tool_call() -> None:
    good = '{"tool": "get_invoice", "arguments": {"invoice_id": "INV-1"}}'
    assert chk(good, type="tool_call", expected="get_invoice", arguments={"invoice_id": "inv-1"})[0]
    ok, reason = chk(good, type="tool_call", expected="lookup_account")
    assert not ok and "expected 'lookup_account'" in reason
    assert not chk(good, type="tool_call", expected="get_invoice", arguments={"x": None})[0]
    assert chk(good, type="tool_call", expected="get_invoice", arguments={"invoice_id": None})[0]
    assert chk('{"tool": null}', type="tool_call", expected="none")[0]
    assert not chk(good, type="tool_call", expected="none")[0]
    assert not chk("call get_invoice", type="tool_call", expected="get_invoice")[0]
    assert not chk('{"name": "x"}', type="tool_call", expected="x")[0]


def test_unknown_check_type_fails_gracefully() -> None:
    r = run_check("x", {"type": "nope"})
    assert not r.passed and "unknown" in r.reason


def test_run_checks_carries_weight_and_critical() -> None:
    case = make_case(checks=({"type": "contains", "value": "zz", "weight": 2, "critical": True},))
    [r] = run_checks("answer", case)
    assert r.weight == 2 and r.critical and not r.passed
