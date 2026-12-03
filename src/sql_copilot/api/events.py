"""Translate LangGraph updates and checkpoint state into the API's event / history shapes."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any


def node_event(update: dict[str, Any]) -> dict[str, Any] | None:
    trace = update.get("trace") or []
    if not trace:
        return None
    ev = trace[-1]
    return {
        "node": ev.get("node"),
        "ms": ev.get("ms", 0),
        "tokens": ev.get("tokens", 0),
        "cost_usd": ev.get("cost_usd", 0.0),
        "detail": ev.get("detail", {}),
    }


def update_events(node: str, update: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Events for one node's state update, in emission order."""
    ev = node_event(update)
    if ev is not None:
        yield "node", ev
    if node == "generate_sql" and update.get("sql"):
        yield "sql", {"sql": update["sql"], "explanation": update.get("explanation", "")}
    elif node == "validate" and update.get("sql") and not update.get("sql_error"):
        # validation may append a LIMIT; show the SQL that will actually run
        yield "sql", {"sql": update["sql"], "explanation": ""}
    if node == "execute" and update.get("executed"):
        yield (
            "result",
            {
                "columns": update.get("columns", []),
                "rows": update.get("rows", []),
                "row_count": update.get("row_count", 0),
                "truncated": bool(update.get("truncated")),
            },
        )
    answer = update.get("answer")
    if isinstance(answer, dict) and answer.get("text"):
        yield "answer", {"text": answer["text"], "chart": answer.get("chart")}


def usage_of(values: dict[str, Any]) -> dict[str, float]:
    u = values.get("usage") or {}
    tokens = int(u.get("input_tokens", 0) + u.get("output_tokens", 0))
    return {"tokens": tokens, "cost_usd": round(float(u.get("cost_usd", 0.0)), 6)}


def turn_from_values(
    values: dict[str, Any], pending: dict[str, Any] | None = None
) -> dict[str, Any]:
    """One history turn (sql/result/answer) from a final (or interrupted) checkpoint state."""
    trace = values.get("trace") or []
    nodes = [
        {"node": t["node"], "ms": t.get("ms", 0), "detail": t.get("detail", {})} for t in trace
    ]
    turn: dict[str, Any] = {
        "question": values.get("question", ""),
        "nodes": nodes,
        "sql": values.get("sql") or None,
        "explanation": values.get("explanation") or None,
    }
    if values.get("executed"):
        turn["result"] = {
            "columns": values.get("columns", []),
            "rows": values.get("rows", []),
            "row_count": values.get("row_count", 0),
            "truncated": bool(values.get("truncated")),
        }
    answer = values.get("answer")
    if isinstance(answer, dict) and answer.get("text"):
        turn["answer"] = {"text": answer["text"], "chart": answer.get("chart")}
    if values.get("error"):
        turn["error"] = values["error"]
    if pending is not None:
        turn["approval"] = pending
        turn["pending_approval"] = True
    else:
        turn["usage"] = {
            **usage_of(values),
            "ms": int(sum(t.get("ms", 0) for t in trace)),
        }
    return turn
