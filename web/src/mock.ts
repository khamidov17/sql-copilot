import type { StreamEvent } from "./types";

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

const SQL_SMALL = `SELECT date_trunc('month', s.start_date)::date AS month,
       SUM(s.mrr_cents) / 100.0 AS new_mrr
FROM app.subscriptions s
WHERE s.status = 'active'
GROUP BY 1
ORDER BY 1
LIMIT 500`;

const months = ["2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06"];
const mrr = [18200, 19650, 21480, 20310, 23940, 26120];

export async function* mockSend(question: string): AsyncGenerator<StreamEvent> {
  const heavy = /ticket|all|every/i.test(question);
  for (const node of ["route", "select_schema", "generate_sql", "validate"]) {
    await sleep(350);
    yield { event: "node", data: { node, ms: 120 + Math.round(Math.random() * 400) } };
    if (node === "generate_sql")
      yield { event: "sql", data: { sql: SQL_SMALL, explanation: "Monthly new MRR from active subscriptions." } };
  }
  await sleep(300);
  yield { event: "node", data: { node: "cost_check", ms: 18 } };
  if (heavy) {
    yield { event: "approval_required", data: { sql: SQL_SMALL, estimated_cost: 84210.5, estimated_rows: 412000 } };
    return;
  }
  yield* finish();
}

export async function* mockApprove(decision: "approve" | "reject"): AsyncGenerator<StreamEvent> {
  await sleep(300);
  if (decision === "reject") {
    yield { event: "answer", data: { text: "Okay, I did not run that query.", chart: null } };
    yield { event: "done", data: { tokens: 0, cost_usd: 0, ms: 5 } };
    return;
  }
  yield* finish();
}

async function* finish(): AsyncGenerator<StreamEvent> {
  await sleep(350);
  yield { event: "node", data: { node: "execute", ms: 42 } };
  yield {
    event: "result",
    data: {
      columns: ["month", "new_mrr"],
      rows: months.map((m, i) => [m, mrr[i]]),
      row_count: months.length,
      truncated: false,
    },
  };
  await sleep(500);
  yield { event: "node", data: { node: "answer", ms: 910 } };
  yield {
    event: "answer",
    data: {
      text: "New MRR grew from $18,200 in January to $26,120 in June, with one dip in April ($20,310).",
      chart: { type: "line", x: "month", y: "new_mrr" },
    },
  };
  yield { event: "done", data: { tokens: 2310, cost_usd: 0.0031, ms: 2240 } };
}
