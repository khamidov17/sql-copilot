import { useState } from "react";
import type { Schema } from "../types";

export default function SchemaSidebar({ schema }: { schema: Schema | null }) {
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [q, setQ] = useState("");
  const tables = (schema?.tables ?? []).filter(
    (t) => !q || t.name.includes(q.toLowerCase()) || t.columns.some((c) => c.name.includes(q.toLowerCase())),
  );
  return (
    <aside className="sidebar" aria-label="Schema browser">
      <div className="sidebar-head">
        <h2>Schema</h2>
        <input placeholder="Filter tables..." value={q} onChange={(e) => setQ(e.target.value)} aria-label="Filter tables" />
      </div>
      <div className="sidebar-body">
        {schema === null && <p className="muted pad">Loading...</p>}
        {schema && tables.length === 0 && <p className="muted pad">No tables.</p>}
        {tables.map((t) => {
          const isOpen = open[t.name] ?? !!q;
          return (
            <div key={t.name} className="tbl">
              <button className="tbl-head" onClick={() => setOpen({ ...open, [t.name]: !isOpen })} aria-expanded={isOpen}>
                <span className="caret">{isOpen ? "▾" : "▸"}</span>
                <span className="tbl-name">{t.name}</span>
                <span className="muted count">{t.columns.length}</span>
              </button>
              {isOpen && (
                <div className="cols">
                  {t.comment && <p className="tbl-comment">{t.comment}</p>}
                  {t.columns.map((c) => (
                    <div key={c.name} className="col" title={c.comment ?? undefined}>
                      <span className="col-name">{c.name}</span>
                      <span className="col-type">{c.type}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </aside>
  );
}
