from __future__ import annotations

import importlib

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from sql_copilot.config import Settings
from sql_copilot.graph.state import SqlOut
from sql_copilot.llm import FakeChatModel, structured
from sql_copilot.llm.cache import CacheMiss

cache_mod = importlib.import_module("sql_copilot.llm.cache")

S = Settings(llm_provider="fake", _env_file=None)  # type: ignore[call-arg]
MSGS = [SystemMessage(content="sys"), HumanMessage(content="q")]


def test_structured_parses_plain_json() -> None:
    m = FakeChatModel(responses=['{"sql": "SELECT 1", "explanation": "x"}'])
    out, usage = structured(m, SqlOut, MSGS, settings=S)
    assert out.sql == "SELECT 1" and usage.input_tokens > 0


def test_structured_strips_fences_and_prose() -> None:
    m = FakeChatModel(responses=['Sure!\n```json\n{"sql": "SELECT 2", "explanation": "x"}\n```'])
    out, _ = structured(m, SqlOut, MSGS, settings=S)
    assert out.sql == "SELECT 2"


def test_structured_schema_is_in_prompt() -> None:
    m = FakeChatModel(responses=[{"sql": "SELECT 1", "explanation": "x"}])
    structured(m, SqlOut, MSGS, settings=S)
    assert "JSON schema" in str(m.calls[-1][0].content) and "explanation" in str(
        m.calls[-1][0].content
    )


def test_structured_one_repair_retry() -> None:
    m = FakeChatModel(responses=["not json", {"sql": "SELECT 3", "explanation": "x"}])
    out, usage = structured(m, SqlOut, MSGS, settings=S)
    assert out.sql == "SELECT 3" and len(m.calls) == 2
    assert usage.input_tokens > 0


def test_structured_gives_up_after_retry() -> None:
    m = FakeChatModel(responses=["bad", "still bad"])
    with pytest.raises(ValueError):
        structured(m, SqlOut, MSGS, settings=S)


def test_disk_cache_roundtrip(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cache_mod, "CACHE_DIR", tmp_path)
    s = Settings(llm_provider="fake", llm_cache=True, _env_file=None)  # type: ignore[call-arg]
    m = FakeChatModel(responses=[{"sql": "SELECT 9", "explanation": "x"}])
    a, _ = structured(m, SqlOut, MSGS, settings=s)
    b, _ = structured(m, SqlOut, MSGS, settings=s)  # served from cache: script has no 2nd item
    assert a == b and len(m.calls) == 1


def test_replay_miss_raises(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cache_mod, "REPLAY_DIR", tmp_path)
    with pytest.raises(CacheMiss):
        cache_mod.LLMCache().get("abc", replay_only=True)


def test_replay_roundtrip(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cache_mod, "REPLAY_DIR", tmp_path)
    c = cache_mod.LLMCache()
    c.used["k1"] = {"data": {"a": 1}, "usage": {}}
    c.dump_used(tmp_path / "x.jsonl.gz")
    assert cache_mod.LLMCache().get("k1", replay_only=True)["data"] == {"a": 1}
