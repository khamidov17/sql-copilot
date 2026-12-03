"""API tests: scripted FakeChatModel, in-memory checkpointer, stub database (no Postgres needed)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import MemorySaver

from sql_copilot.api import create_app
from sql_copilot.config import Settings
from sql_copilot.db.catalog import Catalog, Column, Table
from sql_copilot.db.executor import Plan, QueryResult
from sql_copilot.graph import build_graph
from sql_copilot.llm import FakeChatModel

SQL = "SELECT plan_id, COUNT(*) AS n FROM app.subscriptions GROUP BY plan_id"


class StubDB:
    def __init__(self, cost: float = 10.0) -> None:
        self.cost = cost
        self.executed: list[str] = []
        self.catalog = Catalog(
            {
                "subscriptions": Table(
                    "subscriptions",
                    "Plan subscriptions",
                    [Column("plan_id", "integer", "Plan"), Column("status", "text", "Status")],
                )
            }
        )

    def explain(self, sql: str) -> Plan:
        return Plan(self.cost, 1234)

    def execute(self, sql: str) -> QueryResult:
        self.executed.append(sql)
        return QueryResult(["plan_id", "n"], [[1, 10], [2, 7]], 2, False)


def handler(route: str = "answerable"):
    def h(messages):
        text = "\n".join(str(m.content) for m in messages)
        if "RouteOut" in text:
            return {"route": route, "reply": "Which metric do you mean?"}
        if "SchemaOut" in text:
            return {"tables": ["subscriptions"]}
        if "SqlOut" in text:
            return {"sql": SQL, "explanation": "Counts subscriptions per plan."}
        if "AnswerOut" in text:
            return {
                "answer_text": "Plan 1 has 10 subscriptions and plan 2 has 7.",
                "chart": {"type": "bar", "x": "plan_id", "y": "n", "series": None},
            }
        raise AssertionError("unexpected prompt")

    return h


def make_client(cost: float = 10.0, route: str = "answerable", **kw):
    db = StubDB(cost)
    settings = Settings(llm_provider="fake", approval_cost=1000.0, cost_cap_usd=1.0)
    graph = build_graph(
        MemorySaver(),
        settings=settings,
        model=FakeChatModel(handler=handler(route)),
        db=db,  # type: ignore[arg-type]
    )
    app = create_app(graph, settings=settings, db=db, web_dist=kw.pop("web_dist", None), **kw)
    return TestClient(app), db, app


def parse_sse(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        ev, data = None, []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].strip())
        if ev:
            out.append((ev, json.loads("\n".join(data))))
    return out


def names(events: list[tuple[str, dict]]) -> list[str]:
    return [e for e, _ in events]


def new_thread(c: TestClient) -> str:
    r = c.post("/api/threads")
    assert r.status_code == 200
    return r.json()["thread_id"]


def test_healthz():
    c, _, _ = make_client()
    assert c.get("/healthz").json() == {"status": "ok"}


def test_schema():
    c, _, _ = make_client()
    tables = c.get("/api/schema").json()["tables"]
    assert tables[0]["name"] == "subscriptions"
    assert [col["name"] for col in tables[0]["columns"]] == ["plan_id", "status"]


def test_answer_stream_events_in_order():
    c, db, _ = make_client()
    tid = new_thread(c)
    r = c.post(f"/api/threads/{tid}/messages", json={"question": "subs per plan?"})
    assert r.status_code == 200
    ev = parse_sse(r.text)
    n = names(ev)
    assert n.index("sql") < n.index("result") < n.index("answer") < n.index("done")
    node_names = [d["node"] for e, d in ev if e == "node"]
    assert node_names == [
        "route", "select_schema", "generate_sql", "validate", "cost_check", "execute", "answer",
    ]  # fmt: skip
    result = next(d for e, d in ev if e == "result")
    assert result["columns"] == ["plan_id", "n"] and result["row_count"] == 2
    answer = next(d for e, d in ev if e == "answer")
    assert answer["chart"]["type"] == "bar" and "10" in answer["text"]
    done = ev[-1][1]
    assert ev[-1][0] == "done" and done["tokens"] > 0 and "cost_usd" in done and done["ms"] >= 0
    assert "LIMIT" in db.executed[0].upper()


def test_clarify_route_ends_with_answer():
    c, db, _ = make_client(route="needs_clarification")
    tid = new_thread(c)
    ev = parse_sse(c.post(f"/api/threads/{tid}/messages", json={"question": "revenue?"}).text)
    assert "result" not in names(ev) and db.executed == []
    assert next(d for e, d in ev if e == "answer")["text"] == "Which metric do you mean?"
    assert names(ev)[-1] == "done"


def test_approval_flow_approve():
    c, db, _ = make_client(cost=99999.0)
    tid = new_thread(c)
    ev = parse_sse(c.post(f"/api/threads/{tid}/messages", json={"question": "all subs"}).text)
    assert names(ev)[-1] == "approval_required"
    assert "done" not in names(ev) and db.executed == []
    appr = ev[-1][1]
    assert (
        appr["estimated_cost"] == 99999.0
        and appr["estimated_rows"] == 1234
        and "SELECT" in appr["sql"]
    )

    # a new question while approval is pending is refused
    blocked = c.post(f"/api/threads/{tid}/messages", json={"question": "again"})
    assert blocked.status_code == 409

    # history shows the pending turn
    hist = c.get(f"/api/threads/{tid}").json()
    assert hist["turns"][-1]["pending_approval"] is True

    ev2 = parse_sse(c.post(f"/api/threads/{tid}/approve", json={"decision": "approve"}).text)
    assert names(ev2)[-3:] == ["result", "node", "answer"] or "result" in names(ev2)
    assert names(ev2)[-1] == "done" and len(db.executed) == 1

    hist = c.get(f"/api/threads/{tid}").json()
    assert len(hist["turns"]) == 1
    turn = hist["turns"][0]
    assert turn["question"] == "all subs" and turn["result"]["row_count"] == 2
    assert turn["answer"]["chart"]["x"] == "plan_id" and not turn.get("pending_approval")


def test_approval_flow_reject():
    c, db, _ = make_client(cost=99999.0)
    tid = new_thread(c)
    c.post(f"/api/threads/{tid}/messages", json={"question": "all subs"})
    ev = parse_sse(c.post(f"/api/threads/{tid}/approve", json={"decision": "reject"}).text)
    assert "result" not in names(ev) and db.executed == []
    assert "did not run" in next(d for e, d in ev if e == "answer")["text"]
    assert names(ev)[-1] == "done"


def test_approve_without_pending_is_409():
    c, _, _ = make_client()
    tid = new_thread(c)
    assert c.post(f"/api/threads/{tid}/approve", json={"decision": "approve"}).status_code == 409


def test_invalid_decision_and_empty_question():
    c, _, _ = make_client()
    tid = new_thread(c)
    assert c.post(f"/api/threads/{tid}/approve", json={"decision": "maybe"}).status_code == 422
    assert c.post(f"/api/threads/{tid}/messages", json={"question": ""}).status_code == 422


def test_history_multi_turn_and_unknown_thread():
    c, _, _ = make_client()
    assert c.get("/api/threads/nope").status_code == 404
    tid = new_thread(c)
    for q in ("first?", "second?"):
        c.post(f"/api/threads/{tid}/messages", json={"question": q})
    turns = c.get(f"/api/threads/{tid}").json()["turns"]
    assert [t["question"] for t in turns] == ["first?", "second?"]
    assert all(t["sql"] and t["usage"]["tokens"] > 0 for t in turns)


def test_rate_limit():
    c, _, _ = make_client(rate_per_min=3)
    codes = [c.get("/api/schema").status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3:] == [429, 429]
    assert c.get("/healthz").status_code == 200  # health checks are never limited


def test_cost_cap_blocks_messages():
    c, _, app = make_client()
    tid = new_thread(c)
    app.state.ledger.add(tid, 1.5)
    r = c.post(f"/api/threads/{tid}/messages", json={"question": "hi"})
    assert r.status_code == 429 and "cost cap" in r.json()["detail"]
    other = new_thread(c)
    assert c.post(f"/api/threads/{other}/messages", json={"question": "hi"}).status_code == 200


def test_graph_failure_becomes_error_event():
    db = StubDB()
    settings = Settings(llm_provider="fake")

    def boom(_):
        raise RuntimeError("llm down")

    graph = build_graph(
        MemorySaver(),
        settings=settings,
        model=FakeChatModel(handler=boom),
        db=db,  # type: ignore[arg-type]
    )
    c = TestClient(create_app(graph, settings=settings, db=db))
    tid = new_thread(c)
    ev = parse_sse(c.post(f"/api/threads/{tid}/messages", json={"question": "x"}).text)
    assert names(ev)[-1] == "error" and "llm down" in ev[-1][1]["message"]


def test_serves_web_build(tmp_path: Path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>copilot ui</html>")
    (tmp_path / "assets" / "a.js").write_text("console.log(1)")
    c, _, _ = make_client(web_dist=tmp_path)
    assert "copilot ui" in c.get("/").text
    assert "copilot ui" in c.get("/some/client/route").text
    assert c.get("/assets/a.js").status_code == 200
    assert c.get("/api/unknown").status_code == 404
    assert c.get("/healthz").json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/../etc/passwd", "/%2e%2e/%2e%2e/etc/passwd"])
def test_static_no_path_traversal(tmp_path: Path, path: str):
    (tmp_path / "index.html").write_text("<html>ui</html>")
    c, _, _ = make_client(web_dist=tmp_path)
    assert "root:" not in c.get(path).text
