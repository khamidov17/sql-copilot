import { useState } from "react";

const KW =
  /\b(SELECT|FROM|WHERE|GROUP BY|ORDER BY|LIMIT|JOIN|LEFT|RIGHT|INNER|OUTER|ON|AS|AND|OR|NOT|IN|IS|NULL|WITH|HAVING|DISTINCT|CASE|WHEN|THEN|ELSE|END|DESC|ASC|BETWEEN|LIKE|ILIKE|UNION|ALL|COUNT|SUM|AVG|MIN|MAX|OVER|PARTITION BY|INTERVAL|FILTER)\b/gi;

const BREAKS = /\s+(FROM|WHERE|GROUP BY|ORDER BY|HAVING|LIMIT|LEFT JOIN|RIGHT JOIN|INNER JOIN|JOIN|UNION)\b/gi;

// Generated SQL arrives on one line; break it before the main clauses for readability.
function pretty(sql: string) {
  return sql.includes("\n") ? sql : sql.replace(BREAKS, "\n$1");
}

function highlight(sql: string) {
  const parts: (string | JSX.Element)[] = [];
  const re = new RegExp(`(--[^\\n]*)|('(?:[^']|'')*')|(\\b\\d+(?:\\.\\d+)?\\b)|${KW.source}`, "gi");
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;
  while ((m = re.exec(sql))) {
    if (m.index > last) parts.push(sql.slice(last, m.index));
    const cls = m[1] ? "c" : m[2] ? "s" : m[3] ? "n" : "k";
    parts.push(
      <span key={k++} className={"tok-" + cls}>
        {m[0]}
      </span>,
    );
    last = m.index + m[0].length;
  }
  parts.push(sql.slice(last));
  return parts;
}

export default function SqlBlock({ sql, explanation, defaultOpen = false }: { sql: string; explanation?: string; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(sql);
      setCopied(true);
      setTimeout(() => setCopied(false), 1400);
    } catch {
      /* clipboard unavailable */
    }
  };
  return (
    <div className="sqlblock">
      <div className="sql-bar">
        <button className="link" onClick={() => setOpen(!open)} aria-expanded={open}>
          <span className="caret">{open ? "▾" : "▸"}</span> SQL
        </button>
        {explanation && <span className="muted sql-expl">{explanation}</span>}
        <button className="btn small ghost" onClick={copy}>
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      {open && (
        <pre className="sql">
          <code>{highlight(pretty(sql))}</code>
        </pre>
      )}
    </div>
  );
}
