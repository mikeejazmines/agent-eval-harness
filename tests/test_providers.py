from __future__ import annotations

import json
from pathlib import Path

import pytest

from agent_eval.providers import (
    CompletionRequest,
    MockProvider,
    Provider,
    ProviderError,
    RecordingProvider,
    ReplayProvider,
    build_provider,
    parse_target,
)
from agent_eval.providers.openai_compat import OpenAICompatProvider


def req(case_id: str = "instr-exact-ok", variant: str = "default") -> CompletionRequest:
    return CompletionRequest(case_id, "sys", ({"role": "user", "content": "hi"},), variant)


@pytest.mark.parametrize(
    ("spec", "provider", "model", "variant", "label", "slug"),
    [
        ("mock", "mock", "good", "default", "mock:good", "mock-good"),
        ("mock:degraded", "mock", "degraded", "default", "mock:degraded", "mock-degraded"),
        ("mock:good@concise", "mock", "good", "concise", "mock:good@concise", "mock-good-concise"),
        (
            "anthropic",
            "anthropic",
            "claude-opus-5-5",
            "default",
            "anthropic:claude-opus-5-5",
            "anthropic-claude-opus-5-5",
        ),
        ("replay:rec@v2", "replay", "rec", "v2", "replay:rec@v2", "replay-rec-v2"),
    ],
)
def test_parse_target(
    spec: str, provider: str, model: str, variant: str, label: str, slug: str
) -> None:
    t = parse_target(spec)
    assert (t.provider, t.model, t.prompt_variant, t.label, t.slug) == (
        provider,
        model,
        variant,
        label,
        slug,
    )


@pytest.mark.parametrize("spec", ["", "bogus:x", "replay", "openai"])
def test_parse_target_errors(spec: str) -> None:
    with pytest.raises(ProviderError):
        parse_target(spec)


def test_mock_provider_variants() -> None:
    good = MockProvider("good")
    bad = MockProvider("degraded")
    assert isinstance(good, Provider)
    assert good.complete(req()).text == "OK"
    assert bad.complete(req()).text != "OK"
    # degraded inherits untouched answers from good
    assert bad.complete(req("instr-lowercase")).text == good.complete(req("instr-lowercase")).text
    # prompt-variant overlay
    concise = good.complete(req("ground-calculation", "concise")).text
    assert concise != good.complete(req("ground-calculation")).text
    # unknown overlay falls back to the base fixture
    assert good.complete(req("instr-exact-ok", "nonexistent")).text == "OK"
    with pytest.raises(ProviderError, match="no answer"):
        good.complete(req("does-not-exist"))


def test_mock_provider_errors(tmp_path: Path) -> None:
    with pytest.raises(ProviderError, match="not found"):
        MockProvider("nope")
    (tmp_path / "a.yaml").write_text("inherits: b\n")
    (tmp_path / "b.yaml").write_text("inherits: a\n")
    with pytest.raises(ProviderError, match="cycle"):
        MockProvider("a", tmp_path)


def test_record_then_replay(tmp_path: Path) -> None:
    rec_path = tmp_path / "rec.jsonl"
    recorder = RecordingProvider(MockProvider("good"), rec_path)
    assert recorder.name == "mock:good"
    out = recorder.complete(req())
    line = json.loads(rec_path.read_text().splitlines()[0])
    assert line["case_id"] == "instr-exact-ok" and line["prompt_sha"] == req().fingerprint()

    replay = ReplayProvider(str(rec_path))
    assert replay.name == "replay:rec"
    assert replay.complete(req()).text == out.text
    with pytest.raises(ProviderError, match="no recording"):
        replay.complete(req("other"))
    with pytest.raises(ProviderError, match="no recording"):
        replay.complete(req(variant="concise"))

    drifted = CompletionRequest("instr-exact-ok", "changed system prompt", req().messages)
    assert replay.complete(drifted).meta["prompt_drift"] is True
    with pytest.raises(ProviderError, match="prompt changed"):
        ReplayProvider(str(rec_path), strict_prompt=True).complete(drifted)


def test_replay_errors(tmp_path: Path) -> None:
    with pytest.raises(ProviderError, match="not found"):
        ReplayProvider("missing", tmp_path)
    bad = tmp_path / "bad.jsonl"
    bad.write_text("{not json\n")
    with pytest.raises(ProviderError, match="bad JSON"):
        ReplayProvider(str(bad))


def test_committed_replay_fixture_loads() -> None:
    p = build_provider(parse_target("replay:sample-recording"))
    assert p.complete(req()).text == "OK"


def test_real_providers_require_keys() -> None:
    with pytest.raises(ProviderError, match="ANTHROPIC_API_KEY"):
        build_provider(parse_target("anthropic:claude-opus-5-5"))
    with pytest.raises(ProviderError, match="OPENAI_API_KEY"):
        build_provider(parse_target("openai:some-model"))


def test_openai_payload_and_no_key_leak(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-not-a-real-key")
    p = OpenAICompatProvider("m", base_url="http://localhost:9/v1/")
    payload = p.build_payload(req())
    assert payload["messages"][0] == {"role": "system", "content": "sys"}
    assert payload["model"] == "m"
    assert "sk-test" not in repr(p)
    assert p.base_url == "http://localhost:9/v1"
    # network is blocked in tests: the call must surface as a ProviderError, not hang or leak
    with pytest.raises((ProviderError, RuntimeError)) as exc:
        p.complete(req())
    assert "sk-test" not in str(exc.value)


def test_fingerprint_is_stable() -> None:
    assert req().fingerprint() == req().fingerprint()
    assert req().fingerprint() != CompletionRequest("x", "other", ()).fingerprint()
