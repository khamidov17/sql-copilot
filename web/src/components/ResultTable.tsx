import type { ResultSet } from "../types";

function fmt(v: unknown): string {
  if (v === null || v === undefined) return "NULL";
  if (typeof v === "number") return Number.isInteger(v) ? v.toLocaleString("en-US") : v.toLocaleString("en-US", { maximumFractionDigits: 4 });
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

export default function ResultTable({ result }: { result: ResultSet }) {
  return (
    <div className="result">
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              {result.columns.map((c, i) => (
                <th key={c} className={typeof result.rows[0]?.[i] === "number" ? "num" : ""}>
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {result.rows.map((r, i) => (
              <tr key={i}>
                {r.map((v, j) => (
                  <td key={j} className={typeof v === "number" ? "num" : v == null ? "nul" : ""}>
                    {fmt(v)}
                  </td>
                ))}
              </tr>
            ))}
            {result.rows.length === 0 && (
              <tr>
                <td colSpan={Math.max(1, result.columns.length)} className="nul">
                  No rows
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="muted result-foot">
        {result.row_count.toLocaleString("en-US")} row{result.row_count === 1 ? "" : "s"}
        {result.truncated && " (showing first 500)"}
      </div>
    </div>
  );
}
