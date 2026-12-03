from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, TypeVar

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from sql_copilot.config import Settings, get_settings
from sql_copilot.llm.cache import CacheMiss, cache, make_key
from sql_copilot.llm.claude_cli import ClaudeCLIChatModel
from sql_copilot.llm.fake import FakeChatModel

__all__ = [
    "CacheMiss",
    "ClaudeCLIChatModel",
    "FakeChatModel",
    "Usage",
    "cache",
    "get_chat_model",
    "structured",
]

T = TypeVar("T", bound=BaseModel)

# USD per million tokens (input, output) for cost accounting of API providers.
PRICES: dict[str, tuple[float, float]] = {
    "claude-haiku-4-5": (1.0, 5.0),
    "claude-sonnet-4-5": (3.0, 15.0),
    "gpt-4o-mini": (0.15, 0.6),
    "gpt-4o": (2.5, 10.0),
    "gemini-2.0-flash": (0.1, 0.4),
}


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    latency_ms: float = 0.0  # wall time of the original LLM call(s); kept in the cache

    def __add__(self, o: Usage) -> Usage:
        return Usage(
            self.input_tokens + o.input_tokens,
            self.output_tokens + o.output_tokens,
            self.cost_usd + o.cost_usd,
            self.latency_ms + o.latency_ms,
        )


def get_chat_model(settings: Settings | None = None) -> BaseChatModel:
    s = settings or get_settings()
    p = s.llm_provider
    if p == "fake":
        return FakeChatModel()
    if p == "claude_cli":
        return ClaudeCLIChatModel(model_name=s.model_name)
    from langchain.chat_models import init_chat_model

    provider = {"anthropic": "anthropic", "openai": "openai", "google": "google_genai"}.get(p)
    if provider is None:
        raise ValueError(f"unknown LLM_PROVIDER {p!r}")
    return init_chat_model(s.model_name, model_provider=provider, temperature=0)


def _model_id(model: BaseChatModel) -> tuple[str, str]:
    name = getattr(model, "model_name", None) or getattr(model, "model", None) or "?"
    return model._llm_type, str(name)


def _usage_of(model: BaseChatModel, msg: Any) -> Usage:
    um = getattr(msg, "usage_metadata", None) or {}
    tin, tout = int(um.get("input_tokens", 0)), int(um.get("output_tokens", 0))
    cost = (getattr(msg, "response_metadata", None) or {}).get("cost_usd")
    if cost is None:
        pin, pout = PRICES.get(_model_id(model)[1], (0.0, 0.0))
        cost = (tin * pin + tout * pout) / 1e6
    return Usage(tin, tout, float(cost))


def _extract_json(text: str) -> str:
    t = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    start = t.find("{")
    end = t.rfind("}")
    if start != -1 and end > start:
        t = t[start : end + 1]
    return t


def structured(
    model: BaseChatModel,
    schema: type[T],
    messages: list[BaseMessage],
    *,
    settings: Settings | None = None,
) -> tuple[T, Usage]:
    """Run one structured LLM call. Returns (parsed, usage).

    Real providers use native with_structured_output; claude_cli/fake put the JSON schema in the
    prompt, parse, and retry once on a parse failure.
    """
    s = settings or get_settings()
    t0 = time.perf_counter()
    schema_json = schema.model_json_schema()
    provider, name = _model_id(model)
    key = None
    if s.llm_cache or s.llm_replay:
        key = make_key(provider, name, [(m.type, str(m.content)) for m in messages], schema_json)
        hit = cache.get(key, replay_only=s.llm_replay)
        if hit is not None:
            return schema.model_validate(hit["data"]), Usage(**hit["usage"])

    if getattr(model, "native_structured", True):
        runnable = model.with_structured_output(schema, include_raw=True)
        out: Any = runnable.invoke(messages)
        parsed = out["parsed"]
        if parsed is None:
            raise ValueError(f"structured output failed: {out.get('parsing_error')}")
        usage = _usage_of(model, out["raw"])
        result = parsed if isinstance(parsed, schema) else schema.model_validate(parsed)
    else:
        instr = (
            "Respond with ONLY a single JSON object (no prose, no markdown fences) that matches "
            f"this JSON schema:\n{json.dumps(schema_json)}"
        )
        sys_msgs = [m for m in messages if isinstance(m, SystemMessage)]
        others = [m for m in messages if not isinstance(m, SystemMessage)]
        base_sys = "\n\n".join(str(m.content) for m in sys_msgs)
        msgs: list[BaseMessage] = [SystemMessage(content=f"{base_sys}\n\n{instr}"), *others]
        usage = Usage()
        result_or_none: T | None = None
        err: Exception | None = None
        for _ in range(2):
            ai = model.invoke(msgs)
            usage = usage + _usage_of(model, ai)
            try:
                result_or_none = schema.model_validate_json(_extract_json(str(ai.content)))
                break
            except (ValidationError, ValueError) as e:
                err = e
                msgs = [
                    *msgs,
                    ai,
                    HumanMessage(
                        content=f"That was not valid. Error: {str(e)[:400]}. "
                        "Reply again with ONLY the JSON object."
                    ),
                ]
        if result_or_none is None:
            raise ValueError(f"could not parse structured output: {err}")
        result = result_or_none

    usage.latency_ms = (time.perf_counter() - t0) * 1000
    if key is not None:
        cache.put(key, {"data": result.model_dump(mode="json"), "usage": usage.__dict__})
    return result, usage
