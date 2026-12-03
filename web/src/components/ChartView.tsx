import { useMemo } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { ChartSpec, ResultSet } from "../types";

const COLORS = ["#4f46e5", "#0ea5e9", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#14b8a6", "#ec4899"];

type Row = Record<string, string | number>;

function build(spec: NonNullable<ChartSpec>, result: ResultSet): { data: Row[]; keys: string[] } | null {
  const idx = (c: string) => result.columns.indexOf(c);
  const xi = idx(spec.x);
  const ys = (Array.isArray(spec.y) ? spec.y : [spec.y]).filter((y) => idx(y) >= 0);
  if (xi < 0 || ys.length === 0) return null;
  const num = (v: unknown) => (v === null || v === undefined ? 0 : Number(v));
  const label = (v: unknown) => (v === null || v === undefined ? "NULL" : /^\d{4}-\d{2}-\d{2}T/.test(String(v)) ? String(v).slice(0, 10) : String(v));

  const si = spec.series ? idx(spec.series) : -1;
  if (si >= 0) {
    const map = new Map<string, Row>();
    const keys = new Set<string>();
    for (const r of result.rows) {
      const x = label(r[xi]);
      const s = String(r[si]);
      keys.add(s);
      const row = map.get(x) ?? { [spec.x]: x };
      row[s] = num(r[idx(ys[0])]);
      map.set(x, row);
    }
    return { data: [...map.values()], keys: [...keys] };
  }
  return {
    data: result.rows.map((r) => {
      const row: Row = { [spec.x]: label(r[xi]) };
      for (const y of ys) row[y] = num(r[idx(y)]);
      return row;
    }),
    keys: ys,
  };
}

const compact = (v: number) => Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(v);

export default function ChartView({ spec, result }: { spec: NonNullable<ChartSpec>; result: ResultSet }) {
  const built = useMemo(() => build(spec, result), [spec, result]);
  if (!built || built.data.length === 0) return null;
  const { data, keys } = built;
  const axis = { stroke: "var(--muted)", fontSize: 11, tickLine: false } as const;
  const tip = {
    contentStyle: { background: "var(--panel)", border: "1px solid var(--border)", borderRadius: 8, fontSize: 12 },
    labelStyle: { color: "var(--text)" },
  };

  return (
    <div className="chart" role="img" aria-label={`${spec.type} chart of ${keys.join(", ")} by ${spec.x}`}>
      <ResponsiveContainer width="100%" height={260}>
        {spec.type === "pie" ? (
          <PieChart>
            <Pie data={data} dataKey={keys[0]} nameKey={spec.x} outerRadius={95} innerRadius={50} paddingAngle={2} stroke="var(--panel)">
              {data.map((_, i) => (
                <Cell key={i} fill={COLORS[i % COLORS.length]} />
              ))}
            </Pie>
            <Tooltip {...tip} />
            <Legend wrapperStyle={{ fontSize: 12 }} />
          </PieChart>
        ) : spec.type === "line" ? (
          <LineChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey={spec.x} {...axis} />
            <YAxis {...axis} tickFormatter={compact} width={44} axisLine={false} />
            <Tooltip {...tip} />
            {keys.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} />}
            {keys.map((k, i) => (
              <Line key={k} type="monotone" dataKey={k} stroke={COLORS[i % COLORS.length]} strokeWidth={2.2} dot={{ r: 2.5 }} />
            ))}
          </LineChart>
        ) : (
          <BarChart data={data} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
            <CartesianGrid stroke="var(--border)" strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey={spec.x} {...axis} interval="preserveStartEnd" />
            <YAxis {...axis} tickFormatter={compact} width={44} axisLine={false} />
            <Tooltip {...tip} cursor={{ fill: "var(--hover)" }} />
            {keys.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} />}
            {keys.map((k, i) => (
              <Bar key={k} dataKey={k} fill={COLORS[i % COLORS.length]} radius={[4, 4, 0, 0]} />
            ))}
          </BarChart>
        )}
      </ResponsiveContainer>
    </div>
  );
}
