import type { Schema, StreamEvent, Turn } from "./types";
import { mockApprove, mockSend } from "./mock";

export const MOCK = new URLSearchParams(location.search).has("mock");

async function* parseSSE(res: Response): AsyncGenerator<StreamEvent> {
  if (!res.body) throw new Error("No response body");
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true }).replace(/\r\n/g, "\n");
    let i: number;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of chunk.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
      }
      if (!data.length) continue;
      try {
        yield { event, data: JSON.parse(data.join("\n")) } as StreamEvent;
      } catch {
        /* ignore malformed frame */
      }
    }
  }
}

async function http<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) throw new Error(await errText(res));
  return res.json() as Promise<T>;
}

async function errText(res: Response): Promise<string> {
  try {
    const j = await res.json();
    return j.detail?.toString?.() ?? `HTTP ${res.status}`;
  } catch {
    return `HTTP ${res.status}`;
  }
}

async function* post(url: string, body: unknown): AsyncGenerator<StreamEvent> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    yield { event: "error", data: { message: await errText(res) } };
    return;
  }
  yield* parseSSE(res);
}

export const api = {
  createThread: (): Promise<{ thread_id: string }> =>
    MOCK
      ? Promise.resolve({ thread_id: "mock-" + Math.random().toString(36).slice(2, 8) })
      : http("/api/threads", { method: "POST" }),
  send: (id: string, question: string): AsyncGenerator<StreamEvent> =>
    MOCK ? mockSend(question) : post(`/api/threads/${id}/messages`, { question }),
  approve: (id: string, decision: "approve" | "reject"): AsyncGenerator<StreamEvent> =>
    MOCK ? mockApprove(decision) : post(`/api/threads/${id}/approve`, { decision }),
  history: (id: string): Promise<{ turns: (Omit<Turn, "id" | "status"> & { pending_approval?: boolean })[] }> =>
    http(`/api/threads/${id}`),
  schema: (): Promise<Schema> => (MOCK ? Promise.resolve(MOCK_SCHEMA) : http("/api/schema")),
};

const MOCK_SCHEMA: Schema = {
  tables: [
    {
      name: "customers",
      comment: "Company accounts",
      columns: [
        { name: "id", type: "integer", comment: "Primary key" },
        { name: "name", type: "text" },
        { name: "country", type: "text", comment: "ISO country" },
        { name: "industry", type: "text" },
        { name: "signup_date", type: "date" },
      ],
    },
    {
      name: "subscriptions",
      comment: "Plan subscriptions per customer",
      columns: [
        { name: "id", type: "integer" },
        { name: "customer_id", type: "integer" },
        { name: "plan_id", type: "integer" },
        { name: "status", type: "text" },
        { name: "mrr_cents", type: "integer" },
      ],
    },
    {
      name: "tickets",
      comment: "Support tickets",
      columns: [
        { name: "id", type: "integer" },
        { name: "channel", type: "text" },
        { name: "priority", type: "text" },
        { name: "csat", type: "smallint", comment: "1-5" },
      ],
    },
  ],
};
