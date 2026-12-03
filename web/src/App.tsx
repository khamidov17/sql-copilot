import { useCallback, useEffect, useRef, useState } from "react";
import { api, MOCK } from "./api";
import type { Schema, StreamEvent, Turn } from "./types";
import TurnView from "./components/TurnView";
import SchemaSidebar from "./components/SchemaSidebar";

const EXAMPLES = [
  "What is our monthly recurring revenue by month?",
  "Top 10 customers by total payments",
  "Average CSAT by support channel",
  "Which plan has the highest churn rate?",
  "How many tickets were opened per month in 2026?",
];

const uid = () => Math.random().toString(36).slice(2, 10);

function reduce(t: Turn, ev: StreamEvent): Turn {
  switch (ev.event) {
    case "node":
      return { ...t, nodes: [...t.nodes, ev.data] };
    case "sql":
      return { ...t, sql: ev.data.sql, explanation: ev.data.explanation || t.explanation };
    case "approval_required":
      return { ...t, status: "awaiting_approval", approval: ev.data, sql: ev.data.sql || t.sql };
    case "result":
      return { ...t, result: ev.data };
    case "answer":
      return { ...t, answer: ev.data };
    case "error":
      return { ...t, status: "error", error: ev.data.message };
    case "done":
      return { ...t, status: t.status === "error" ? "error" : "done", usage: ev.data };
  }
}

export default function App() {
  const [theme, setTheme] = useState<string>(() => document.documentElement.dataset.theme ?? "light");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [input, setInput] = useState("");
  const [schema, setSchema] = useState<Schema | null>(null);
  const [sidebar, setSidebar] = useState(true);
  const threadRef = useRef<string | null>(localStorage.getItem("thread_id"));
  const bottomRef = useRef<HTMLDivElement>(null);
  const busy = turns.some((t) => t.status === "running");
  const waiting = turns.some((t) => t.status === "awaiting_approval");

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("theme", theme);
  }, [theme]);

  useEffect(() => {
    api.schema().then(setSchema).catch(() => setSchema({ tables: [] }));
    const id = threadRef.current;
    if (id && !MOCK) {
      api
        .history(id)
        .then((h) =>
          setTurns(
            h.turns.map((t) => ({
              ...t,
              nodes: t.nodes ?? [],
              id: uid(),
              status: t.pending_approval ? "awaiting_approval" : t.error ? "error" : "done",
            })),
          ),
        )
        .catch(() => {
          threadRef.current = null;
          localStorage.removeItem("thread_id");
        });
    }
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);

  const consume = useCallback(async (tid: string, stream: AsyncGenerator<StreamEvent>) => {
    try {
      for await (const ev of stream) {
        setTurns((ts) => ts.map((t) => (t.id === tid ? reduce(t, ev) : t)));
      }
    } catch (e) {
      const message = e instanceof Error ? e.message : "Connection lost";
      setTurns((ts) => ts.map((t) => (t.id === tid ? { ...t, status: "error", error: message } : t)));
    }
    setTurns((ts) => ts.map((t) => (t.id === tid && t.status === "running" ? { ...t, status: "done" } : t)));
  }, []);

  const ask = useCallback(
    async (q: string) => {
      const question = q.trim();
      if (!question || busy || waiting) return;
      setInput("");
      const id = uid();
      setTurns((ts) => [...ts, { id, question, status: "running", nodes: [] }]);
      try {
        if (!threadRef.current) {
          const { thread_id } = await api.createThread();
          threadRef.current = thread_id;
          localStorage.setItem("thread_id", thread_id);
        }
        await consume(id, api.send(threadRef.current, question));
      } catch (e) {
        const message = e instanceof Error ? e.message : "Request failed";
        setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, status: "error", error: message } : t)));
      }
    },
    [busy, waiting, consume],
  );

  const decide = useCallback(
    async (tid: string, decision: "approve" | "reject") => {
      if (!threadRef.current) return;
      setTurns((ts) =>
        ts.map((t) => (t.id === tid ? { ...t, status: "running", approvalDecision: decision } : t)),
      );
      await consume(tid, api.approve(threadRef.current, decision));
    },
    [consume],
  );

  const newChat = () => {
    threadRef.current = null;
    localStorage.removeItem("thread_id");
    setTurns([]);
  };

  return (
    <div className={"app" + (sidebar ? "" : " no-sidebar")}>
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
              <path d="M5 8h14M5 12h14M5 16h8" />
            </svg>
          </span>
          <span className="brand-name">SQL Copilot</span>
          <span className="brand-sub">Relay analytics</span>
          {MOCK && <span className="badge">mock</span>}
        </div>
        <div className="actions">
          <button className="btn ghost" onClick={newChat} disabled={busy}>
            New chat
          </button>
          <button className="btn ghost" onClick={() => setSidebar((s) => !s)} aria-pressed={sidebar}>
            Schema
          </button>
          <button
            className="btn ghost icon"
            onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
            aria-label="Toggle theme"
            title="Toggle theme"
          >
            {theme === "dark" ? "☀" : "☾"}
          </button>
        </div>
      </header>

      <main className="chat">
        <div className="chat-scroll">
          {turns.length === 0 ? (
            <div className="empty">
              <h1>Ask your data anything</h1>
              <p>Plain-English questions become safe, read-only SQL. Expensive queries wait for your approval.</p>
              <div className="chips">
                {EXAMPLES.map((e) => (
                  <button key={e} className="chip" onClick={() => ask(e)}>
                    {e}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="turns">
              {turns.map((t) => (
                <TurnView key={t.id} turn={t} onDecide={(d) => decide(t.id, d)} />
              ))}
              <div ref={bottomRef} />
            </div>
          )}
        </div>
        <form
          className="composer"
          onSubmit={(e) => {
            e.preventDefault();
            ask(input);
          }}
        >
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={waiting ? "Approve or reject the pending query first" : "Ask a question about the business..."}
            disabled={busy || waiting}
            aria-label="Question"
          />
          <button className="btn primary" type="submit" disabled={busy || waiting || !input.trim()}>
            {busy ? "Working..." : "Ask"}
          </button>
        </form>
      </main>

      {sidebar && <SchemaSidebar schema={schema} />}
    </div>
  );
}
