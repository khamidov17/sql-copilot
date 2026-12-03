"""Dev provider: a chat model that shells out to the local `claude` CLI (no API key needed).

Stripped down: default system prompt replaced, no tools, no MCP, no settings, temp cwd.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult

_CWD = tempfile.mkdtemp(prefix="sql_copilot_cli_")


def split_messages(messages: list[BaseMessage]) -> tuple[str, str]:
    system = "\n\n".join(str(m.content) for m in messages if isinstance(m, SystemMessage))
    rest = [m for m in messages if not isinstance(m, SystemMessage)]
    if len(rest) == 1:
        return system, str(rest[0].content)
    return system, "\n\n".join(f"[{m.type}]\n{m.content}" for m in rest)


class ClaudeCLIChatModel(BaseChatModel):
    model_name: str = "haiku"
    binary: str = "claude"
    timeout: float = 120.0
    native_structured: bool = False

    @property
    def _llm_type(self) -> str:
        return "claude_cli"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        system, prompt = split_messages(messages)
        cmd = [
            self.binary, "-p", "--model", self.model_name, "--output-format", "json",
            "--tools", "", "--no-session-persistence", "--disable-slash-commands",
            "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--setting-sources", "",
            "--system-prompt", system or "You are a helpful assistant.",
        ]  # fmt: skip
        for attempt in range(3):  # the CLI occasionally hangs or fails transiently
            try:
                p = subprocess.run(
                    cmd,
                    input=prompt,
                    capture_output=True,
                    text=True,
                    timeout=self.timeout,
                    cwd=_CWD,
                )
            except subprocess.TimeoutExpired:
                if attempt == 2:
                    raise
                continue
            if p.returncode == 0 or attempt == 2:
                break
        if p.returncode != 0:
            raise RuntimeError(f"claude CLI failed ({p.returncode}): {p.stderr.strip()[:500]}")
        data = json.loads(p.stdout)
        if data.get("is_error"):
            raise RuntimeError(f"claude CLI error: {data.get('result')}")
        u = data.get("usage", {})
        tin = (
            u.get("input_tokens", 0)
            + u.get("cache_creation_input_tokens", 0)
            + u.get("cache_read_input_tokens", 0)
        )
        tout = u.get("output_tokens", 0)
        msg = AIMessage(
            content=data.get("result", ""),
            usage_metadata={"input_tokens": tin, "output_tokens": tout, "total_tokens": tin + tout},
            response_metadata={"cost_usd": float(data.get("total_cost_usd") or 0.0)},
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])
