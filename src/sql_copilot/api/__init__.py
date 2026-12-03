"""HTTP API: SSE streaming of graph events, approval resume, history, schema, web UI."""

from sql_copilot.api.app import create_app

__all__ = ["create_app"]
