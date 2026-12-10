// Mirrors the backend response schemas in backend/app/schemas/.

export type RunMode = "investigate" | "fix";
export type RunStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type PatchStatus = "validated" | "invalid" | "approved" | "rejected" | "applied" | "stale";

export interface Finding {
  title: string;
  explanation: string;
  path: string | null;
  start_line: number | null;
  end_line: number | null;
  status: "verified" | "hypothesis";
}

export interface Report {
  summary: string;
  findings: Finding[];
  relevant_files: string[];
  suggested_next_steps: string[];
  verification_notes: string[];
  stop_reason: string | null;
}

export interface RunStats {
  iterations?: number;
  tool_calls?: number;
  input_tokens?: number;
  output_tokens?: number;
  duration_seconds?: number;
  patch_id?: string;
  patch_status?: PatchStatus;
}

export interface Run {
  id: string;
  workspace_id: string;
  task: string;
  mode: RunMode;
  status: RunStatus;
  model: string | null;
  created_at: string;
  updated_at: string;
  report: Report | null;
  error: string | null;
  stats: RunStats | null;
}

export interface RunEvent {
  id?: number;
  type: string;
  data: Record<string, unknown>;
}

export interface PatchFile {
  path: string;
  change: "modified" | "created";
  additions: number;
  deletions: number;
  is_test: boolean;
}

export interface Patch {
  id: string;
  run_id: string;
  workspace_id: string;
  status: PatchStatus;
  summary: string;
  validation: { ok: boolean; errors: string[]; warnings: string[]; files: PatchFile[] };
  diff_sha256: string;
  created_at: string;
  updated_at: string;
}

export interface PatchDiff {
  patch_id: string;
  status: PatchStatus;
  diff_sha256: string;
  diff: string;
  redactions: number;
}

export interface AuditEntry {
  id: number;
  action: string;
  result: string;
  actor: string;
  diff_sha256: string | null;
  comment: string | null;
  detail: string | null;
  created_at: string;
}
