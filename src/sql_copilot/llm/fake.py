"""Scripted chat model for tests."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import PrivateAttr


class FakeChatModel(BaseChatModel):
    """Returns scripted responses in order, or calls `handler(messages)` if given.

    Responses may be strings (raw model text) or dicts (dumped as JSON).
    """

    responses: list[Any] = []
    handler: Callable[[list[BaseMessage]], Any] | None = None
    native_structured: bool = False
    model_name: str = "fake"
    _i: int = PrivateAttr(default=0)
    _lock: Any = PrivateAttr(default_factory=threading.Lock)
    calls: list[list[BaseMessage]] = []

    @property
    def _llm_type(self) -> str:
        return "fake"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        import json

        with self._lock:
            self.calls.append(messages)
            if self.handler is not None:
                out = self.handler(messages)
            else:
                if self._i >= len(self.responses):
                    raise RuntimeError("FakeChatModel: script exhausted")
                out = self.responses[self._i]
                self._i += 1
        text = out if isinstance(out, str) else json.dumps(out)
        n_in = sum(len(str(m.content)) for m in messages) // 4
        n_out = max(1, len(text) // 4)
        msg = AIMessage(
            content=text,
            usage_metadata={
                "input_tokens": n_in,
                "output_tokens": n_out,
                "total_tokens": n_in + n_out,
            },
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])
