import type { AuditEntry, Patch, PatchDiff, PatchTestRun, Run, RunEvent, RunMode, SessionInfo, PullRequestPreview, PullRequestRecord, PullRequestTarget } from "./types";

const API = "/api/v1";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

let unauthorizedHandler: (() => void) | null = null;

/** Called when the API answers 401 on a normal request (the session ended). */
export function onUnauthorized(handler: (() => void) | null) {
  unauthorizedHandler = handler;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API}${path}`, init);
  const body = response.status === 204 ? null : await response.json().catch(() => null);
  if (response.status === 401 && !path.startsWith("/auth/")) unauthorizedHandler?.();
  if (!response.ok) {
    const detail = body && typeof body.detail === "string" ? body.detail : `HTTP ${response.status}`;
    throw new ApiError(detail, response.status);
  }
  return body as T;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  session: () => request<SessionInfo>("/auth/session"),
  login: (key: string) => request<SessionInfo>("/auth/login", json("POST", { key })),
  logout: () => request<null>("/auth/logout", { method: "POST" }),
  uploadWorkspace(file: File) {
    const form = new FormData();
    form.append("file", file);
    return request<{ workspace_id: string }>("/workspaces/upload", { method: "POST", body: form });
  },
  createRun(workspaceId: string, task: string, mode: RunMode) {
    return request<Run>("/runs", json("POST", { workspace_id: workspaceId, task, mode }));
  },
  getRun: (runId: string) => request<Run>(`/runs/${runId}`),
  listRuns: (workspaceId: string) =>
    request<Run[]>(`/runs?workspace_id=${encodeURIComponent(workspaceId)}`),
  listEvents: (runId: string) =>
    request<{ events?: RunEvent[] }>(`/runs/${runId}/events`).then((body) => body?.events ?? []),
  cancelRun: (runId: string) => request<Run>(`/runs/${runId}/cancel`, { method: "POST" }),
  listPatches: (runId: string) => request<Patch[]>(`/runs/${runId}/patches`),
  getPatchDiff: (patchId: string) => request<PatchDiff>(`/patches/${patchId}/diff`),
  revalidatePatch: (patchId: string) => request<Patch>(`/patches/${patchId}/validate`, { method: "POST" }),
  decidePatch(patchId: string, decision: "approve" | "reject", diffSha256: string, comment: string) {
    return request<Patch>(
      `/patches/${patchId}/approval`,
      json("POST", { decision, diff_sha256: diffSha256, comment: comment || null }),
    );
  },
  applyPatch: (patchId: string) => request<Patch>(`/patches/${patchId}/apply`, { method: "POST" }),
  listPatchTests: (patchId: string) => request<PatchTestRun[]>(`/patches/${patchId}/tests`),
  runPatchTests: (patchId: string) => request<PatchTestRun[]>(`/patches/${patchId}/tests`, { method: "POST" }),
  githubStatus: () => request<{ configured: boolean }>("/github/status"),
  previewPullRequest: (patchId: string, target: PullRequestTarget) =>
    request<PullRequestPreview>(`/patches/${patchId}/pull-request/preview`, json("POST", target)),
  createPullRequest: (patchId: string, target: PullRequestTarget, confirmRepo: string, diffSha256: string) =>
    request<PullRequestRecord>(
      `/patches/${patchId}/pull-request`,
      json("POST", { ...target, confirm_repo: confirmRepo, confirm_diff_sha256: diffSha256 }),
    ),
  listPullRequests: (patchId: string) => request<PullRequestRecord[]>(`/patches/${patchId}/pull-requests`),
  getAudit: (patchId: string) => request<AuditEntry[]>(`/patches/${patchId}/audit`),
  downloadUrl: (patchId: string) => `${API}/patches/${patchId}/download`,
  streamUrl: (runId: string) => `${API}/runs/${runId}/stream`,
};

export type Api = typeof api;
