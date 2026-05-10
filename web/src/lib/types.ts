export type EventKind =
  | "planning"
  | "subagent_start"
  | "subagent_complete"
  | "skill_loaded"
  | "tool_call"
  | "tool_result"
  | "synthesizing"
  | "audit"
  | "warning";

export interface TurnEvent {
  kind: EventKind;
  line: string;
  active_status?: string | null;
  activity_detail?: string | null;
  status_bar_message?: string | null;
}

export interface ArtifactTable {
  id: string;
  type: "table";
  title: string;
  columns: string[];
  rows: Array<Record<string, unknown>>;
  row_count: number;
  truncated: boolean;
}

export interface ArtifactChartCandidate {
  id: string;
  type: "chart_candidate";
  chart_type: "line" | "bar";
  title: string;
  x_key: string;
  series: string[];
  rows: Array<Record<string, unknown>>;
}

export interface ArtifactExport {
  id: string;
  type: "export";
  title: string;
  path: string;
  format: string;
  row_count: number;
  exported_rows: number;
  truncated: boolean;
  columns: string[];
}

export type Artifact = ArtifactTable | ArtifactChartCandidate | ArtifactExport;

export interface DatasetMetadata {
  id: string;
  label: string;
  description: string;
  table_description: string;
  business_purpose: string[];
  data_granularity: string;
  dataset_origin: string[];
  refresh_cadence: string[];
  skill_name?: string | null;
}

export interface ApiSession {
  session_id: string;
  created_at: string;
}

export interface TurnCompletedPayload {
  final_text: string;
  events: TurnEvent[];
  artifacts: Artifact[];
  warnings: string[];
  duration_seconds: number;
  turn_number: number;
}

export interface SseEnvelope<TPayload = unknown> {
  type: string;
  timestamp: string;
  payload: TPayload;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  events?: TurnEvent[];
  artifacts?: Artifact[];
  warnings?: string[];
  durationSeconds?: number;
  error?: boolean;
}
