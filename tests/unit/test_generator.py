"""Baseline generation path, without the network: prompt shape and the loud
failure when no key is configured."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from api import config
from api.config import ConfigError, generation
from api.generate.generator import GenerationError, build_prompt, generate, generate_structured
from api.query.retrieve import Retrieved

CHUNKS = [
    Retrieved(
        "0000320193-25-000079:456.0:456.0", 0.197, "[Apple Inc. (AAPL) | 10-K | FY2025]\nrow"
    ),
    Retrieved(
        "0000320193-25-000079:305.0:318.0", 0.193, "[Apple Inc. (AAPL) | 10-K | FY2025]\ntext"
    ),
]


def test_prompt_carries_question_and_every_chunk_with_its_id():
    prompt = build_prompt("What were total net sales?", CHUNKS)
    assert prompt.startswith("Question: What were total net sales?")
    for c in CHUNKS:
        assert f"[chunk {c.chunk_id}]\n{c.text}" in prompt


def test_missing_key_fails_at_the_call_site(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / "absent.env")
    monkeypatch.setattr(config, "_loaded", False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY is not set"):
        generate("q", CHUNKS, {**generation(), "backend": "anthropic_api"}, "tier_small")


def test_generation_config_has_what_the_call_reads():
    cfg = generation()
    assert cfg["tier_small"] and cfg["tier_large"]
    assert cfg["max_tokens"] > 0
    assert "temperature" not in cfg  # not sendable at the pinned SDK (F-60)


def test_unknown_backend_is_refused():
    with pytest.raises(ConfigError, match="not in"):
        generate("q", CHUNKS, {**generation(), "backend": "other"}, "tier_small")


def test_default_backend_is_the_dev_cli():
    cfg = generation()
    assert cfg["backend"] == "claude_cli" and cfg["cli_system_prompt"]


@pytest.mark.parametrize("stop, tools, message", [
    ("max_tokens", [{"answer_claims": []}], "max_tokens"),
    ("tool_use", [], "exactly one"),
    ("tool_use", [{"answer_claims": [], "sufficient_evidence": "false"}], "claims schema"),
])  # fmt: skip
def test_incomplete_structured_backend_output_is_resumable(
    monkeypatch, tmp_path, stop, tools, message
):
    import anthropic

    from scripts.eval_run import read_jsonl, run_items

    monkeypatch.setenv("ANTHROPIC_API_KEY", "synthetic-key")
    content = [SimpleNamespace(type="tool_use", name="answer", input=doc) for doc in tools]
    fake = SimpleNamespace(messages=SimpleNamespace(
        create=lambda **kw: SimpleNamespace(stop_reason=stop, content=content),
    ))  # fmt: skip
    monkeypatch.setattr(anthropic, "Anthropic", lambda: fake)

    def answer(item_id):
        return generate_structured("question", CHUNKS, {
            "backend": "anthropic_api", "tier_small": "test", "max_tokens": 10,
        }, "tier_small")  # fmt: skip

    with pytest.raises(GenerationError, match=message):
        answer("x")
    results, errors = tmp_path / "results.jsonl", tmp_path / "errors.jsonl"
    assert run_items(["x"], answer, results, errors) == 1
    assert not results.exists()
    (err,) = read_jsonl(errors)
    assert err["item_id"] == "x" and message in err["error"]
