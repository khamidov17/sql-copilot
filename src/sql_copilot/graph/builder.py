from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from sql_copilot import safety
from sql_copilot.config import Settings, get_settings
from sql_copilot.db import Database, QueryError
from sql_copilot.graph import prompts
from sql_copilot.graph.state import (
    AnswerOut,
    RouteOut,
    SchemaOut,
    SqlOut,
    State,
)
from sql_copilot.llm import Usage, get_chat_model, structured

NodeFn = Callable[[Any], dict[str, Any]]


def _zero() -> dict[str, float]:
    return {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}


def build_state_graph(
    *,
    settings: Settings,
    model: BaseChatModel,
    db: Database,
    schema_selection: bool = True,
    repair: bool = True,
) -> StateGraph:
    max_repairs = settings.max_repairs if repair else 0

    def traced(name: str, reset: bool = False) -> Callable[[NodeFn], Any]:
        def deco(fn: NodeFn) -> Any:
            def run(state: Any) -> dict[str, Any]:
                started = datetime.now(UTC).isoformat()
                t0 = time.perf_counter()
                upd = fn(state)
                detail = upd.pop("_detail", {})
                usage: Usage = upd.pop("_usage", Usage())
                ms = round((time.perf_counter() - t0) * 1000)
                ev = {
                    "node": name,
                    "started_at": started,
                    "ms": ms,
                    "tokens": usage.input_tokens + usage.output_tokens,
                    "cost_usd": round(usage.cost_usd, 6),
                    "detail": detail,
                }
                if usage.latency_ms:
                    ev["llm_ms"] = round(usage.latency_ms)
                base_usage = _zero() if reset else dict(state.get("usage") or _zero())
                upd["usage"] = {
                    "input_tokens": base_usage["input_tokens"] + usage.input_tokens,
                    "output_tokens": base_usage["output_tokens"] + usage.output_tokens,
                    "cost_usd": base_usage["cost_usd"] + usage.cost_usd,
                }
                upd["thread_cost_usd"] = (state.get("thread_cost_usd") or 0.0) + usage.cost_usd
                upd["trace"] = ([] if reset else list(state.get("trace") or [])) + [ev]
                return upd

            return run

        return deco

    def finish(outcome: str, text: str, **extra: Any) -> dict[str, Any]:
        return {"outcome": outcome, "answer": {"text": text, "chart": None}, **extra}

    # a. route
    @traced("route", reset=True)
    def route(state: State) -> dict[str, Any]:
        reset: dict[str, Any] = {
            "reply": "", "tables": [], "sql": "", "explanation": "", "sql_error": "",
            "repairs": 0, "estimated_cost": 0.0, "estimated_rows": 0, "approval": "",
            "columns": [], "rows": [], "row_count": 0, "truncated": False, "answer": {},
            "error": "", "outcome": "", "executed": False,
        }  # fmt: skip
        msgs = [
            SystemMessage(content=prompts.ROUTE_SYSTEM.format(catalog=db.catalog.summary())),
            HumanMessage(
                content=f"Conversation so far:\n{prompts.history_block(state.get('history') or [])}"
                f"\n\nLatest question: {state['question']}"
            ),
        ]
        out, usage = structured(model, RouteOut, msgs, settings=settings)
        upd: dict[str, Any] = {**reset, "route": out.route, "_usage": usage,
                               "_detail": {"route": out.route}}  # fmt: skip
        if out.route != "answerable":
            reply = out.reply or "I can't help with that question."
            outcome = {"needs_clarification": "clarify", "out_of_scope": "refused",
                       "unsafe": "blocked"}[out.route]  # fmt: skip
            upd.update(finish(outcome, reply, reply=reply))
        return upd

    # b. select_schema
    @traced("select_schema")
    def select_schema(state: State) -> dict[str, Any]:
        all_tables = db.catalog.table_names
        if not schema_selection:
            return {"tables": all_tables, "_detail": {"tables": all_tables, "skipped": True}}
        msgs = [
            SystemMessage(content=prompts.SELECT_SYSTEM.format(catalog=db.catalog.summary())),
            HumanMessage(
                content=f"Conversation so far:\n{prompts.history_block(state.get('history') or [])}"
                f"\n\nQuestion: {state['question']}"
            ),
        ]
        out, usage = structured(model, SchemaOut, msgs, settings=settings)
        picked = [t for t in dict.fromkeys(out.tables) if t in all_tables] or all_tables
        return {"tables": picked, "_usage": usage, "_detail": {"tables": picked}}

    # c. generate_sql
    @traced("generate_sql")
    def generate_sql(state: State) -> dict[str, Any]:
        tables = state.get("tables") or db.catalog.table_names
        user = (
            f"Conversation so far:\n{prompts.history_block(state.get('history') or [])}\n\n"
            f"Question: {state['question']}"
        )
        if state.get("sql_error"):
            user += (
                f"\n\nYour previous SQL failed.\nPrevious SQL:\n{state.get('sql')}\n"
                f"Error: {state['sql_error']}\nFix the problem and return a corrected query."
            )
        msgs = [
            SystemMessage(content=prompts.SQL_SYSTEM.format(schema=db.catalog.detail(tables))),
            HumanMessage(content=user),
        ]
        out, usage = structured(model, SqlOut, msgs, settings=settings)
        return {
            "sql": out.sql.strip().rstrip(";"),
            "explanation": out.explanation,
            "sql_error": "",
            "_usage": usage,
            "_detail": {"repair_attempt": state.get("repairs", 0)},
        }

    def fail_update(state: State, err: str) -> dict[str, Any]:
        return {"sql_error": err, "repairs": (state.get("repairs") or 0) + 1}

    # d. validate
    @traced("validate")
    def validate(state: State) -> dict[str, Any]:
        v = safety.validate(state["sql"], row_limit=settings.row_limit)
        if not v.ok:
            return {**fail_update(state, v.error), "_detail": {"ok": False, "error": v.error}}
        return {"sql": v.sql, "_detail": {"ok": True}}

    # e. cost_check
    @traced("cost_check")
    def cost_check(state: State) -> dict[str, Any]:
        try:
            plan = db.explain(state["sql"])
        except QueryError as e:
            return {**fail_update(state, str(e)), "_detail": {"ok": False, "error": str(e)}}
        upd: dict[str, Any] = {
            "estimated_cost": plan.total_cost,
            "estimated_rows": plan.plan_rows,
            "approval": "",
        }
        detail: dict[str, Any] = {
            "estimated_cost": plan.total_cost,
            "estimated_rows": plan.plan_rows,
        }
        if plan.total_cost > settings.approval_cost:
            decision = interrupt(
                {
                    "sql": state["sql"],
                    "estimated_cost": plan.total_cost,
                    "estimated_rows": plan.plan_rows,
                }  # fmt: skip
            )
            decision = "approve" if str(decision).lower() == "approve" else "reject"
            upd["approval"] = decision
            detail["approval"] = decision
            if decision == "reject":
                upd.update(finish("rejected", "Okay, I did not run that query."))
        upd["_detail"] = detail
        return upd

    # f. execute
    @traced("execute")
    def execute(state: State) -> dict[str, Any]:
        try:
            res = db.execute(state["sql"])
        except QueryError as e:
            return {**fail_update(state, str(e)), "_detail": {"ok": False, "error": str(e)}}
        return {
            "columns": res.columns, "rows": res.rows, "row_count": res.row_count,
            "truncated": res.truncated, "executed": True,
            "_detail": {"ok": True, "row_count": res.row_count},
        }  # fmt: skip

    # g. answer
    @traced("answer")
    def answer(state: State) -> dict[str, Any]:
        cols = state.get("columns") or []
        rows = state.get("rows") or []
        sample = [dict(zip(cols, r, strict=False)) for r in rows[:30]]
        msgs = [
            SystemMessage(content=prompts.ANSWER_SYSTEM),
            HumanMessage(
                content=f"Question: {state['question']}\nSQL: {state['sql']}\n"
                f"Columns: {cols}\nRow count: {state.get('row_count', 0)}"
                f"{' (truncated)' if state.get('truncated') else ''}\n"
                f"First rows: {sample}"
            ),
        ]
        out, usage = structured(model, AnswerOut, msgs, settings=settings)
        chart = out.chart.model_dump() if out.chart else None
        if chart and not (
            chart["x"] in cols
            and chart["y"] in cols
            and (chart.get("series") is None or chart["series"] in cols)
        ):
            chart = None
        history = [*(state.get("history") or []), {
            "question": state["question"], "sql": state["sql"], "answer": out.answer_text,
        }][-6:]  # fmt: skip
        return {
            "answer": {"text": out.answer_text, "chart": chart},
            "outcome": "answered",
            "history": history,
            "_usage": usage,
            "_detail": {"chart": bool(chart)},
        }

    @traced("fail")
    def fail(state: State) -> dict[str, Any]:
        err = state.get("sql_error") or "unknown error"
        text = f"I could not produce a working query for that question. Last error: {err}"
        return {**finish("failed", text), "error": err, "_detail": {"error": err}}

    # routing
    def after_route(state: State) -> str:
        return "select_schema" if state.get("route") == "answerable" else END

    def retry_or(next_node: str) -> Callable[[State], str]:
        def f(state: State) -> str:
            if state.get("sql_error"):
                return "generate_sql" if (state.get("repairs") or 0) <= max_repairs else "fail"
            return next_node

        return f

    def after_cost(state: State) -> str:
        if state.get("sql_error"):
            return "generate_sql" if (state.get("repairs") or 0) <= max_repairs else "fail"
        return END if state.get("outcome") == "rejected" else "execute"

    g = StateGraph(State)
    g.add_node("route", route)
    g.add_node("select_schema", select_schema)
    g.add_node("generate_sql", generate_sql)
    g.add_node("validate", validate)
    g.add_node("cost_check", cost_check)
    g.add_node("execute", execute)
    g.add_node("answer", answer)
    g.add_node("fail", fail)
    g.add_edge(START, "route")
    g.add_conditional_edges("route", after_route, ["select_schema", END])
    g.add_edge("select_schema", "generate_sql")
    g.add_edge("generate_sql", "validate")
    g.add_conditional_edges(
        "validate", retry_or("cost_check"), ["generate_sql", "cost_check", "fail"]
    )
    g.add_conditional_edges("cost_check", after_cost, ["generate_sql", "execute", "fail", END])
    g.add_conditional_edges("execute", retry_or("answer"), ["generate_sql", "answer", "fail"])
    g.add_edge("answer", END)
    g.add_edge("fail", END)
    return g


def make_graph(
    checkpointer: Any = None,
    *,
    settings: Settings | None = None,
    model: BaseChatModel | None = None,
    db: Database | None = None,
    schema_selection: bool = True,
    repair: bool = True,
) -> Any:
    s = settings or get_settings()
    g = build_state_graph(
        settings=s,
        model=model or get_chat_model(s),
        db=db or Database(s.database_url_ro, s.row_limit),
        schema_selection=schema_selection,
        repair=repair,
    )
    return g.compile(checkpointer=checkpointer)
