"""LangGraph agent. Public entry point: build_graph(checkpointer)."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from sql_copilot.config import Settings
from sql_copilot.db import Database
from sql_copilot.graph.builder import make_graph
from sql_copilot.graph.checkpoint import postgres_checkpointer
from sql_copilot.graph.state import State


def build_graph(
    checkpointer: Any = None,
    *,
    settings: Settings | None = None,
    model: BaseChatModel | None = None,
    db: Database | None = None,
    schema_selection: bool = True,
    repair: bool = True,
) -> Any:
    """Compile the agent graph.

    Invoke with {"question": "..."} and config={"configurable": {"thread_id": id}}.
    Resume an approval interrupt with Command(resume="approve" | "reject").
    schema_selection / repair are ablation switches for the evals.
    """
    return make_graph(
        checkpointer,
        settings=settings,
        model=model,
        db=db,
        schema_selection=schema_selection,
        repair=repair,
    )


__all__ = ["State", "build_graph", "postgres_checkpointer"]
