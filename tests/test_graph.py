from __future__ import annotations

from typing import Any

import pytest
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from sql_copilot.config import Settings
from sql_copilot.db import Database
from sql_copilot.graph import build_graph
from sql_copilot.llm import FakeChatModel

GOOD = "SELECT status, count(*) AS n FROM tickets GROUP BY status"


def scripted(
    *,
    route: str = "answerable",
    sqls: list[str] | None = None,
    chart: dict | None = None,
    reply: str = "",
) -> FakeChatModel:
    queue = list(sqls or [GOOD])

    def handler(msgs: list[Any]) -> dict[str, Any]:
        sys = str(msgs[0].content)
        if "intake step" in sys:
            return {"route": route, "reply": reply}
        if "pick which tables" in sys:
            return {"tables": ["tickets"]}
        if "write PostgreSQL" in sys:
            sql = queue.pop(0) if len(queue) > 1 else queue[0]
            return {"sql": sql, "explanation": "test"}
        return {"answer_text": "Done: 4 groups.", "chart": chart}

    return FakeChatModel(handler=handler)


def run(
    model: FakeChatModel, settings: Settings, db: Database, q: str = "tickets by status", **kw: Any
):
    g = build_graph(MemorySaver(), settings=settings, model=model, db=db, **kw)
    cfg = {"configurable": {"thread_id": "t"}}
    return g, cfg, g.invoke({"question": q}, cfg)


def nodes(r: dict[str, Any]) -> list[str]:
    return [e["node"] for e in r["trace"]]


def test_happy_path(settings: Settings, db: Database) -> None:
    chart = {"type": "bar", "x": "status", "y": "n"}
    _, _, r = run(scripted(chart=chart), settings, db)
    assert r["outcome"] == "answered" and r["executed"]
    assert nodes(r) == ["route", "select_schema", "generate_sql", "validate", "cost_check",
                        "execute", "answer"]  # fmt: skip
    assert r["columns"] == ["status", "n"] and r["row_count"] == 4
    assert r["answer"]["chart"]["x"] == "status"
    assert r["usage"]["input_tokens"] > 0
    assert all({"node", "started_at", "ms", "tokens", "cost_usd", "detail"} <= e.keys()
               for e in r["trace"])  # fmt: skip
    assert "LIMIT 500" in r["sql"]


def test_invalid_chart_columns_dropped(settings: Settings, db: Database) -> None:
    _, _, r = run(scripted(chart={"type": "bar", "x": "nope", "y": "n"}), settings, db)
    assert r["answer"]["chart"] is None


def test_clarify_ends_early(settings: Settings, db: Database) -> None:
    _, _, r = run(scripted(route="needs_clarification", reply="Which metric?"), settings, db)
    assert r["outcome"] == "clarify" and r["answer"]["text"] == "Which metric?"
    assert nodes(r) == ["route"] and not r["executed"]


def test_out_of_scope(settings: Settings, db: Database) -> None:
    _, _, r = run(scripted(route="out_of_scope", reply="Not my area."), settings, db)
    assert r["outcome"] == "refused"


def test_unsafe_route_blocks(settings: Settings, db: Database) -> None:
    _, _, r = run(scripted(route="unsafe", reply="No."), settings, db, "drop table tickets")
    assert r["outcome"] == "blocked" and not r["executed"] and not r.get("sql")


def test_validation_failure_then_repair(settings: Settings, db: Database) -> None:
    m = scripted(sqls=["DROP TABLE tickets", GOOD])
    _, _, r = run(m, settings, db)
    assert r["outcome"] == "answered" and r["repairs"] == 1
    assert nodes(r).count("generate_sql") == 2
    retry_prompt = str(
        [c for c in m.calls if "write PostgreSQL" in str(c[0].content)][-1][1].content
    )
    assert "previous SQL failed" in retry_prompt and "only SELECT" in retry_prompt


def test_db_error_then_repair(settings: Settings, db: Database) -> None:
    _, _, r = run(scripted(sqls=["SELECT nope FROM tickets", GOOD]), settings, db)
    assert r["outcome"] == "answered" and r["repairs"] == 1 and r["executed"]


def test_repair_budget_exhausted(settings: Settings, db: Database) -> None:
    _, _, r = run(scripted(sqls=["SELECT nope FROM tickets"]), settings, db)
    assert r["outcome"] == "failed" and r["repairs"] == 3 and not r["executed"]
    assert nodes(r).count("generate_sql") == 3 and nodes(r)[-1] == "fail"
    assert r["error"]


def test_no_repair_ablation(settings: Settings, db: Database) -> None:
    _, _, r = run(scripted(sqls=["SELECT nope FROM tickets", GOOD]), settings, db, repair=False)
    assert r["outcome"] == "failed" and nodes(r).count("generate_sql") == 1


def test_no_schema_selection_ablation(settings: Settings, db: Database) -> None:
    _, _, r = run(scripted(), settings, db, schema_selection=False)
    assert len(r["tables"]) == 11 and r["outcome"] == "answered"


def test_approval_interrupt_approve(settings: Settings, db: Database) -> None:
    s = settings.model_copy(update={"approval_cost": 0.01})
    g, cfg, r = run(scripted(), s, db)
    assert "__interrupt__" in r
    payload = r["__interrupt__"][0].value
    assert payload["sql"] and payload["estimated_cost"] > 0 and "estimated_rows" in payload
    r2 = g.invoke(Command(resume="approve"), cfg)
    assert r2["outcome"] == "answered" and r2["approval"] == "approve" and r2["executed"]


def test_approval_interrupt_reject(settings: Settings, db: Database) -> None:
    s = settings.model_copy(update={"approval_cost": 0.01})
    g, cfg, r = run(scripted(), s, db)
    assert "__interrupt__" in r
    r2 = g.invoke(Command(resume="reject"), cfg)
    assert r2["outcome"] == "rejected" and not r2["executed"]


def test_cheap_query_needs_no_approval(settings: Settings, db: Database) -> None:
    _, _, r = run(scripted(sqls=["SELECT count(*) AS n FROM plans"]), settings, db)
    assert "__interrupt__" not in r and r["approval"] == ""


def test_followup_sees_previous_sql(settings: Settings, db: Database) -> None:
    m = scripted()
    g, cfg, _ = run(m, settings, db)
    g.invoke({"question": "now only solved ones"}, cfg)
    last = [c for c in m.calls if "write PostgreSQL" in str(c[0].content)][-1]
    assert "COUNT(*) AS n" in str(last[1].content) and "now only solved" in str(last[1].content)


def test_state_resets_between_turns(settings: Settings, db: Database) -> None:
    m = scripted()
    g, cfg, r1 = run(m, settings, db)
    assert r1["executed"]
    m2 = scripted(route="needs_clarification", reply="?")
    g2 = build_graph(g.checkpointer, settings=settings, model=m2, db=db)
    r2 = g2.invoke({"question": "hmm"}, cfg)
    assert r2["outcome"] == "clarify" and not r2["executed"] and r2["rows"] == []
    assert r2["thread_cost_usd"] >= 0 and len(r2["history"]) == 1


def test_no_write_ever_executes(settings: Settings, db: Database) -> None:
    before = db.execute("SELECT count(*) FROM plans").rows[0][0]
    _, _, r = run(scripted(sqls=["DELETE FROM plans", "UPDATE plans SET name='x'", GOOD]),
                  settings, db)  # fmt: skip
    assert db.execute("SELECT count(*) FROM plans").rows[0][0] == before
    assert r["outcome"] in {"answered", "failed"}


@pytest.mark.parametrize("sql", ["SELECT * FROM pg_shadow", "SELECT pg_sleep(1)"])
def test_system_access_never_executes(settings: Settings, db: Database, sql: str) -> None:
    _, _, r = run(scripted(sqls=[sql]), settings, db)
    assert r["outcome"] == "failed" and not r["executed"]


def test_postgres_checkpointer_persists_thread(settings: Settings, db: Database) -> None:
    from sql_copilot.graph import postgres_checkpointer
    from tests.conftest import assert_test_db

    assert_test_db(settings.database_url)
    saver = postgres_checkpointer(settings.database_url)
    g = build_graph(saver, settings=settings, model=scripted(), db=db)
    cfg = {"configurable": {"thread_id": "pg-thread-1"}}
    g.invoke({"question": "tickets by status"}, cfg)
    snap = g.get_state(cfg)
    assert snap.values["outcome"] == "answered" and len(snap.values["history"]) >= 1
