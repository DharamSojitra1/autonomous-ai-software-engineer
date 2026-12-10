import { useCallback, useEffect, useRef, useState } from "react";

import { api } from "./api";
import { EventLog } from "./components/EventLog";
import { PatchReview } from "./components/PatchReview";
import { ReportView } from "./components/ReportView";
import type { Patch, Run, RunEvent, RunMode, RunStatus } from "./types";

const EVENT_TYPES = [
  "run_created",
  "run_started",
  "plan",
  "tool_call",
  "tool_result",
  "model_message",
  "limit_reached",
  "report",
  "propose_started",
  "patch_validated",
  "patch_not_produced",
  "patch_proposed",
  "tests_started",
  "tests_finished",
  "error",
  "cancel_requested",
  "cancelled",
  "run_finished",
];

const TERMINAL = new Set(["completed", "failed", "cancelled"]);

/** The run status implied by a live event, so the header is current during the run. */
export function statusAfterEvent(status: RunStatus, event: RunEvent): RunStatus {
  if (TERMINAL.has(status)) return status;
  if (event.type === "run_started") return "running";
  if (event.type === "run_finished") {
    const finished = event.data.status;
    if (finished === "completed" || finished === "failed" || finished === "cancelled") return finished;
  }
  return status;
}

export default function App() {
  const [file, setFile] = useState<File | null>(null);
  const [workspaceId, setWorkspaceId] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [task, setTask] = useState("");
  const [mode, setMode] = useState<RunMode>("fix");
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [patches, setPatches] = useState<Patch[]>([]);
  const [history, setHistory] = useState<Run[]>([]);
  const [startError, setStartError] = useState<string | null>(null);
  const source = useRef<EventSource | null>(null);

  const refreshHistory = useCallback((id: string) => {
    api.listRuns(id).then(setHistory).catch(() => setHistory([]));
  }, []);

  const loadRun = useCallback(async (runId: string) => {
    const [loaded, loadedPatches] = await Promise.all([api.getRun(runId), api.listPatches(runId)]);
    setRun(loaded);
    setPatches(loadedPatches);
    return loaded;
  }, []);

  useEffect(() => () => source.current?.close(), []);

  async function upload() {
    if (!file) return;
    setUploadError(null);
    try {
      const { workspace_id } = await api.uploadWorkspace(file);
      setWorkspaceId(workspace_id);
      setRun(null);
      setEvents([]);
      setPatches([]);
      refreshHistory(workspace_id);
    } catch (e) {
      setUploadError((e as Error).message);
    }
  }

  function follow(runId: string) {
    source.current?.close();
    const es = new EventSource(api.streamUrl(runId));
    source.current = es;
    for (const type of EVENT_TYPES) {
      es.addEventListener(type, (message) => {
        const event: RunEvent = {
          id: Number((message as MessageEvent).lastEventId) || undefined,
          type,
          data: JSON.parse((message as MessageEvent).data),
        };
        setEvents((current) => [...current, event]);
        setRun((current) => (current ? { ...current, status: statusAfterEvent(current.status, event) } : current));
      });
    }
    es.addEventListener("end", async () => {
      es.close();
      source.current = null;
      await loadRun(runId);
      if (workspaceId) refreshHistory(workspaceId);
    });
  }

  async function start() {
    if (!workspaceId || !task.trim()) return;
    setStartError(null);
    setEvents([]);
    setPatches([]);
    try {
      const created = await api.createRun(workspaceId, task.trim(), mode);
      setRun(created);
      follow(created.id);
    } catch (e) {
      setStartError((e as Error).message);
    }
  }

  async function openPastRun(runId: string) {
    source.current?.close();
    const loaded = await loadRun(runId);
    setEvents(await api.listEvents(runId));
    if (!TERMINAL.has(loaded.status)) follow(runId);
  }

  const running = run !== null && !TERMINAL.has(run.status);

  return (
    <main>
      <h1>AI Software Engineer</h1>
      <p className="muted">
        Investigates a task in your repository and can propose a patch for review. Your code only ever runs
        inside an isolated test sandbox (no network, on a copy), and nothing is written to the workspace until
        you approve and apply a patch. Uploaded code is sent to the configured LLM provider, so use sample or
        open-source repositories only.
      </p>

      <fieldset>
        <legend>1. Repository</legend>
        <input type="file" accept=".zip" aria-label="Repository ZIP" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
        <button onClick={upload} disabled={!file}>
          Upload ZIP
        </button>
        {workspaceId && <span className="mono muted small">workspace {workspaceId}</span>}
        {uploadError && <p className="error">{uploadError}</p>}
      </fieldset>

      <fieldset disabled={!workspaceId}>
        <legend>2. Task</legend>
        <textarea
          aria-label="Task"
          placeholder="Describe the bug, e.g. 'Users cannot log in when their email has uppercase letters.'"
          value={task}
          onChange={(e) => setTask(e.target.value)}
        />
        <label className="inline">
          <input type="checkbox" checked={mode === "fix"} onChange={(e) => setMode(e.target.checked ? "fix" : "investigate")} />
          Also propose a fix (patch for review)
        </label>
        <div>
          <button className="primary" onClick={start} disabled={running || !task.trim()}>
            Start
          </button>
          <button onClick={() => run && api.cancelRun(run.id)} disabled={!running}>
            Cancel
          </button>
          {run && (
            <span className="muted small">
              run {run.id.slice(0, 8)} · {run.mode} · {run.status}
            </span>
          )}
        </div>
        {startError && <p className="error">{startError}</p>}
      </fieldset>

      {run && (
        <>
          <fieldset>
            <legend>3. Progress</legend>
            <EventLog events={events} />
          </fieldset>

          <fieldset>
            <legend>4. Report</legend>
            {TERMINAL.has(run.status) ? <ReportView run={run} /> : <p className="muted">Working…</p>}
          </fieldset>

          {run.mode === "fix" && TERMINAL.has(run.status) && (
            <fieldset>
              <legend>5. Proposed patch</legend>
              {patches.length === 0 ? (
                <p className="muted">No patch was produced.</p>
              ) : (
                patches.map((p) => (
                  <PatchReview
                    key={p.id}
                    patch={p}
                    onChange={(updated) => setPatches((all) => all.map((x) => (x.id === updated.id ? updated : x)))}
                  />
                ))
              )}
            </fieldset>
          )}
        </>
      )}

      {history.length > 0 && (
        <fieldset>
          <legend>Run history</legend>
          <ul className="history">
            {history.map((h) => (
              <li key={h.id}>
                <button className="link" onClick={() => openPastRun(h.id)}>
                  {h.created_at.replace("T", " ").slice(0, 19)} · {h.mode} · {h.status}
                  {h.stats?.patch_status ? ` · patch ${h.stats.patch_status}` : ""} — {h.task.slice(0, 80)}
                </button>
              </li>
            ))}
          </ul>
        </fieldset>
      )}
    </main>
  );
}
