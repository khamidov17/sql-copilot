export type ChartSpec = {
  type: "bar" | "line" | "pie";
  x: string;
  y: string | string[];
  series?: string | null;
} | null;

export type ResultSet = {
  columns: string[];
  rows: unknown[][];
  row_count: number;
  truncated: boolean;
};

export type NodeEvent = { node: string; ms: number; detail?: unknown };
export type Approval = { sql: string; estimated_cost: number; estimated_rows: number };
export type Usage = { tokens: number; cost_usd: number; ms: number };

export type StreamEvent =
  | { event: "node"; data: NodeEvent }
  | { event: "sql"; data: { sql: string; explanation?: string } }
  | { event: "approval_required"; data: Approval }
  | { event: "result"; data: ResultSet }
  | { event: "answer"; data: { text: string; chart: ChartSpec } }
  | { event: "error"; data: { message: string } }
  | { event: "done"; data: Usage };

export type TurnStatus = "running" | "awaiting_approval" | "done" | "error";

export type Turn = {
  id: string;
  question: string;
  status: TurnStatus;
  nodes: NodeEvent[];
  sql?: string;
  explanation?: string;
  approval?: Approval;
  approvalDecision?: "approve" | "reject";
  result?: ResultSet;
  answer?: { text: string; chart: ChartSpec };
  error?: string;
  usage?: Usage;
};

export type Column = { name: string; type?: string; comment?: string | null };
export type Table = { name: string; comment?: string | null; columns: Column[] };
export type Schema = { tables: Table[] };
