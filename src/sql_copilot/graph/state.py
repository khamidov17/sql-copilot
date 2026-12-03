from __future__ import annotations

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field

Route = Literal["answerable", "needs_clarification", "out_of_scope", "unsafe"]


class RouteOut(BaseModel):
    route: Route = Field(description="How to handle the question.")
    reply: str = Field(
        default="",
        description="For non-answerable routes: a short reply (clarifying question or polite refusal).",
    )


class SchemaOut(BaseModel):
    tables: list[str] = Field(description="Names of the tables needed to answer the question.")


class SqlOut(BaseModel):
    sql: str = Field(description="One PostgreSQL SELECT statement.")
    explanation: str = Field(description="One or two sentences on what the query does.")


class ChartSpec(BaseModel):
    type: Literal["bar", "line", "pie"]
    x: str = Field(description="Result column for the x axis (or pie labels).")
    y: str = Field(description="Result column with the numeric values.")
    series: str | None = Field(
        default=None, description="Optional result column to split series by."
    )


class AnswerOut(BaseModel):
    answer_text: str = Field(
        description="Plain-language answer that cites numbers from the result."
    )
    chart: ChartSpec | None = Field(default=None, description="A chart if it helps, else null.")


class State(TypedDict, total=False):
    # input
    question: str
    # per-turn working state (reset by the route node at the start of each turn)
    route: str
    reply: str
    tables: list[str]
    sql: str
    explanation: str
    sql_error: str  # last validation / database error, cleared when a new SQL is generated
    repairs: int
    estimated_cost: float
    estimated_rows: int
    approval: str  # approve | reject | "" (not needed)
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    truncated: bool
    answer: dict[str, Any]  # {"text": str, "chart": dict | None}
    error: str  # set when the turn ended in failure
    outcome: str  # answered | clarify | refused | blocked | rejected | failed
    executed: bool
    trace: list[dict[str, Any]]  # {node, started_at, ms, tokens, cost_usd, detail}
    usage: dict[str, float]  # this turn: input_tokens, output_tokens, cost_usd
    # persists across turns of a thread
    history: list[dict[str, Any]]  # [{question, sql, answer}] (last few turns)
    thread_cost_usd: float
