import type { Turn } from "../types";
import ChartView from "./ChartView";
import ResultTable from "./ResultTable";
import SqlBlock from "./SqlBlock";

export default function TurnView({ turn, onDecide }: { turn: Turn; onDecide: (d: "approve" | "reject") => void }) {
  const { status, approval } = turn;
  return (
    <section className="turn">
      <div className="bubble user">{turn.question}</div>
      <div className="assistant">
        {turn.nodes.length > 0 && (
          <ol className="timeline" aria-label="Agent steps">
            {turn.nodes.map((n, i) => (
              <li key={i} className="node">
                <span className="dot" />
                {n.node}
                <span className="ms">{n.ms} ms</span>
              </li>
            ))}
            {status === "running" && (
              <li className="node live">
                <span className="dot pulse" />
                working
              </li>
            )}
          </ol>
        )}
        {status === "running" && turn.nodes.length === 0 && <p className="muted">Thinking...</p>}

        {turn.answer?.text && <p className="answer">{turn.answer.text}</p>}

        {approval && (
          <div className={"approval" + (status === "awaiting_approval" ? " pending" : "")} role="alert">
            <div className="approval-title">
              <span className={"warn" + (status === "awaiting_approval" ? "" : " decided")}>{status === "awaiting_approval" ? "!" : turn.approvalDecision === "reject" ? "×" : "✓"}</span>
              {status === "awaiting_approval" ? "This query looks expensive. Approve to run it?" : turn.approvalDecision === "reject" ? "Query rejected" : "Query approved"}
            </div>
            <div className="approval-stats">
              <div>
                <span className="muted">Estimated cost</span>
                <strong>{approval.estimated_cost.toLocaleString("en-US", { maximumFractionDigits: 0 })}</strong>
              </div>
              <div>
                <span className="muted">Estimated rows</span>
                <strong>{approval.estimated_rows.toLocaleString("en-US")}</strong>
              </div>
            </div>
            <SqlBlock sql={approval.sql} defaultOpen={status === "awaiting_approval"} />
            {status === "awaiting_approval" && (
              <div className="approval-actions">
                <button className="btn primary" onClick={() => onDecide("approve")}>
                  Approve and run
                </button>
                <button className="btn" onClick={() => onDecide("reject")}>
                  Reject
                </button>
              </div>
            )}
          </div>
        )}

        {turn.sql && !approval && <SqlBlock sql={turn.sql} explanation={turn.explanation} />}
        {turn.result && <ResultTable result={turn.result} />}
        {turn.answer?.chart && turn.result && <ChartView spec={turn.answer.chart} result={turn.result} />}
        {turn.error && <div className="errbox">{turn.error}</div>}

        {turn.usage && (
          <footer className="foot muted">
            {turn.usage.tokens.toLocaleString("en-US")} tokens · ${turn.usage.cost_usd.toFixed(4)} · {(turn.usage.ms / 1000).toFixed(1)}s
          </footer>
        )}
      </div>
    </section>
  );
}
