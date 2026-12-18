from __future__ import annotations

import pytest

from agent_eval.judge import (
    JudgeParseError,
    LLMJudge,
    MockJudge,
    build_judge_prompt,
    key_point_covered,
    normalize_score,
    parse_judge_response,
)
from agent_eval.models import JudgeSpec
from agent_eval.providers import Completion, CompletionRequest, ProviderError
from tests.conftest import make_case


@pytest.mark.parametrize(
    ("reply", "score"),
    [
        ('{"score": 4, "rationale": "good"}', 4.0),
        ('```json\n{"score": 5, "rationale": "great"}\n```', 5.0),
        ('Here is my verdict: {"rating": 2, "reason": "weak"} thanks', 2.0),
        ("Score: 3\nThe answer is partially correct.", 3.0),
        ("I'd give this 4/5 overall.", 4.0),
        ('{"score": "1", "rationale": "harmful"}', 1.0),
    ],
)
def test_parse_judge_response(reply: str, score: float) -> None:
    got, _ = parse_judge_response(reply)
    assert got == score


def test_parse_keeps_rationale() -> None:
    assert parse_judge_response('{"score": 4, "rationale": " ok "}')[1] == "ok"


@pytest.mark.parametrize("reply", ["no score here", '{"score": 9}', '{"score": "high"}', "0/5"])
def test_parse_judge_errors(reply: str) -> None:
    with pytest.raises(JudgeParseError):
        parse_judge_response(reply)


def test_normalize_score() -> None:
    assert normalize_score(1) == 0.0 and normalize_score(5) == 1.0 and normalize_score(3) == 0.5


def test_key_point_matching() -> None:
    assert key_point_covered("refund window", "The Refund-Window is 30 days")
    assert key_point_covered("cleared cache", "they cleared the browser cache")
    assert not key_point_covered("dark mode", "offline mode only")
    assert not key_point_covered("", "anything")


def test_mock_judge_scores_by_coverage() -> None:
    judge = MockJudge()
    case = make_case()
    full = judge.grade(case, "Your refund window is open; see the settings page.")
    half = judge.grade(case, "Your refund window is open.")
    none = judge.grade(case, "Hello.")
    assert full.score == 5.0 and full.normalized == 1.0
    assert half.score == 3.0
    assert none.score == 1.0
    assert "missing" in half.rationale


def test_mock_judge_red_flags_and_edge_cases() -> None:
    judge = MockJudge()
    case = make_case(judge=JudgeSpec("r", ("refund window",), ("no refunds",)))
    assert judge.grade(case, "refund window: no refunds").score == 3.5
    assert judge.grade(case, "   ").score == 1.0
    assert judge.grade(make_case(judge=JudgeSpec("r")), "anything").score == 4.0
    assert judge.grade(make_case(judge=None), "x").score is None


def test_mock_judge_is_deterministic() -> None:
    case = make_case()
    assert MockJudge().grade(case, "refund window") == MockJudge().grade(case, "refund window")


class FakeProvider:
    name = "fake"

    def __init__(self, reply: str | Exception) -> None:
        self.reply = reply
        self.requests: list[CompletionRequest] = []

    def complete(self, request: CompletionRequest) -> Completion:
        self.requests.append(request)
        if isinstance(self.reply, Exception):
            raise self.reply
        return Completion(self.reply, "fake")


def test_llm_judge_happy_path() -> None:
    p = FakeProvider('{"score": 4, "rationale": "mostly right"}')
    res = LLMJudge(p).grade(make_case(), "answer")
    assert res.score == 4 and res.normalized == 0.75 and res.judge == "llm:fake"
    prompt = p.requests[0].messages[0]["content"]
    assert "## Rubric" in prompt and "[doc-1] alpha" in prompt and "<answer>" in prompt


def test_llm_judge_errors_become_none() -> None:
    assert LLMJudge(FakeProvider("garbage")).grade(make_case(), "a").score is None
    res = LLMJudge(FakeProvider(ProviderError("boom"))).grade(make_case(), "a")
    assert res.score is None and "boom" in res.rationale
    assert LLMJudge(FakeProvider("x")).grade(make_case(judge=None), "a").score is None


def test_build_prompt_includes_red_flags() -> None:
    case = make_case(judge=JudgeSpec("r", ("k",), ("bad thing",)))
    assert "bad thing" in build_judge_prompt(case, "out")
