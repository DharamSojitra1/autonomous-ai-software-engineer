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
  tests?: Record<string, string>;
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

export type TestOutcome = "passed" | "failed" | "error" | "no_tests" | "timeout" | "ambiguous";

export interface PatchTestRun {
  id: number;
  patch_id: string;
  phase: "before" | "after";
  diff_sha256: string;
  ran: boolean;
  outcome: TestOutcome | null;
  result: {
    counts: { total: number; passed: number; failed: number; errors: number; skipped: number };
    failures: { test: string; kind: string; message: string }[];
    note: string | null;
  } | null;
  output: string;
  output_truncated: boolean;
  reason: string | null;
  seconds: number;
  created_at: string;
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

export interface SessionInfo {
  auth_required: boolean;
  authenticated: boolean;
  user: string | null;
}

export interface PullRequestTarget {
  owner: string;
  repo: string;
  base_branch: string;
}

export interface PullRequestPreview extends PullRequestTarget {
  base_sha: string;
  branch: string;
  title: string;
  body: string;
  draft: boolean;
  files: { path: string; change: string; additions: number; deletions: number }[];
  diff_matches: boolean;
  diff_sha256: string;
  errors: string[];
  ok: boolean;
}

export interface PullRequestRecord extends PullRequestTarget {
  id: number;
  patch_id: string;
  branch: string;
  number: number;
  url: string;
  draft: boolean;
  actor: string;
  created_at: string;
}
