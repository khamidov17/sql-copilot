from __future__ import annotations

import json
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from langgraph.types import Command
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse
from starlette.concurrency import iterate_in_threadpool

from sql_copilot.api.events import turn_from_values, update_events, usage_of
from sql_copilot.api.ratelimit import CostLedger, TokenBucket
from sql_copilot.config import ROOT, Settings, get_settings

log = logging.getLogger("sql_copilot.api")


class MessageIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class ApproveIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")


def _sse(event: str, data: dict[str, Any]) -> dict[str, str]:
    return {"event": event, "data": json.dumps(data, default=str)}


def create_app(
    graph: Any = None,
    *,
    settings: Settings | None = None,
    db: Any = None,
    rate_per_min: int = 30,
    web_dist: Path | None = None,
) -> FastAPI:
    """Build the FastAPI app. Pass `graph` (and `db`) to inject test doubles."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if app.state.graph is None:
            from sql_copilot.db import Database
            from sql_copilot.graph import build_graph, postgres_checkpointer

            app.state.db = Database(settings.database_url_ro, settings.row_limit)
            app.state.graph = build_graph(
                postgres_checkpointer(settings.database_url), settings=settings, db=app.state.db
            )
        yield

    app = FastAPI(title="SQL Copilot", lifespan=lifespan)
    app.state.graph = graph
    app.state.db = db
    app.state.limiter = TokenBucket(rate_per_min)
    app.state.ledger = CostLedger(settings.cost_cap_usd)
    app.state.counted: dict[str, float] = {}  # type: ignore[misc]  # in-flight turn cost per thread

    def limit(request: Request) -> None:
        ip = request.client.host if request.client else "unknown"
        if not app.state.limiter.allow(ip):
            raise HTTPException(
                429, "Rate limit exceeded (30 requests per minute). Try again soon."
            )

    def cfg(thread_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": thread_id}}

    def pending_interrupt(state: Any) -> dict[str, Any] | None:
        for task in getattr(state, "tasks", ()) or ():
            for itr in getattr(task, "interrupts", ()) or ():
                return dict(itr.value)
        return None

    def run_stream(thread_id: str, graph_input: Any) -> Iterator[dict[str, str]]:
        g = app.state.graph
        t0 = time.perf_counter()
        try:
            for chunk in g.stream(graph_input, cfg(thread_id), stream_mode="updates"):
                for node, update in chunk.items():
                    if node == "__interrupt__":
                        value = dict(update[0].value)
                        yield _sse("approval_required", value)
                    elif isinstance(update, dict):
                        for name, data in update_events(node, update):
                            yield _sse(name, data)
            state = g.get_state(cfg(thread_id))
            values = state.values or {}
            usage = usage_of(values)
            counted = app.state.counted.get(thread_id, 0.0)
            app.state.ledger.add(thread_id, max(0.0, usage["cost_usd"] - counted))
            if pending_interrupt(state) is not None:
                app.state.counted[thread_id] = usage["cost_usd"]
                return
            app.state.counted.pop(thread_id, None)
            yield _sse("done", {**usage, "ms": round((time.perf_counter() - t0) * 1000)})
        except Exception as e:  # surface as an SSE error rather than a broken stream
            log.exception("graph run failed")
            yield _sse("error", {"message": f"{type(e).__name__}: {e}"[:500]})

    async def stream_response(thread_id: str, graph_input: Any) -> EventSourceResponse:
        return EventSourceResponse(
            iterate_in_threadpool(run_stream(thread_id, graph_input)), ping=15
        )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/threads", dependencies=[Depends(limit)])
    def create_thread() -> dict[str, str]:
        return {"thread_id": uuid.uuid4().hex}

    @app.post("/api/threads/{thread_id}/messages", dependencies=[Depends(limit)])
    async def post_message(thread_id: str, body: MessageIn) -> EventSourceResponse:
        if app.state.ledger.exceeded(thread_id):
            raise HTTPException(
                429,
                f"Daily cost cap of ${settings.cost_cap_usd:.2f} reached for this conversation.",
            )
        state = app.state.graph.get_state(cfg(thread_id))
        if pending_interrupt(state) is not None:
            raise HTTPException(409, "A query is waiting for approval. Approve or reject it first.")
        return await stream_response(thread_id, {"question": body.question.strip()})

    @app.post("/api/threads/{thread_id}/approve", dependencies=[Depends(limit)])
    async def approve(thread_id: str, body: ApproveIn) -> EventSourceResponse:
        state = app.state.graph.get_state(cfg(thread_id))
        if pending_interrupt(state) is None:
            raise HTTPException(409, "Nothing is waiting for approval in this thread.")
        return await stream_response(thread_id, Command(resume=body.decision))

    @app.get("/api/threads/{thread_id}", dependencies=[Depends(limit)])
    def get_thread(thread_id: str) -> dict[str, Any]:
        g = app.state.graph
        final: list[dict[str, Any]] = []
        current = g.get_state(cfg(thread_id))
        if not current.values:
            raise HTTPException(404, "Unknown thread")
        for snap in g.get_state_history(cfg(thread_id)):  # newest first
            v = snap.values or {}
            if not snap.next and v.get("outcome") and v.get("question"):
                final.append(turn_from_values(v))
        final.reverse()
        # one final snapshot per run, but a run's last checkpoint may repeat on resume; dedupe
        turns: list[dict[str, Any]] = []
        for t in final:
            if not turns or turns[-1] != t:
                turns.append(t)
        pending = pending_interrupt(current)
        if pending is not None:
            turns.append(turn_from_values(current.values, pending))
        return {"thread_id": thread_id, "turns": turns}

    @app.get("/api/schema", dependencies=[Depends(limit)])
    def get_schema() -> dict[str, Any]:
        database = app.state.db
        if database is None:
            raise HTTPException(503, "Database not ready")
        return {"tables": database.catalog.to_json()}

    dist = web_dist or Path(os.environ.get("WEB_DIST", ROOT / "web" / "dist"))
    if (dist / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=dist / "assets", check_dir=False), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            if path.startswith("api/"):
                raise HTTPException(404)
            target = (dist / path).resolve()
            if path and target.is_file() and dist.resolve() in target.parents:
                return FileResponse(target)
            return FileResponse(dist / "index.html")

    return app


def _default_app() -> FastAPI:
    return create_app()


app = _default_app()
