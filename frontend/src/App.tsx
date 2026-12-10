import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";

import { api } from "./api";
import { EventLog } from "./components/EventLog";
import { Icon, type IconName } from "./components/Icon";
import { PatchReview } from "./components/PatchReview";
import { ReportView } from "./components/ReportView";
import { gsap, useGSAP, whenMotionAllowed } from "./motion";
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
  const root = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);

  // First paint: top bar, sidebar and the initial cards rise in, staggered.
  useGSAP(
    () => {
      const revert = whenMotionAllowed(() => {
        gsap
          .timeline({ defaults: { duration: 0.45, clearProps: "opacity,visibility,transform" } })
          .from(".topbar", { y: -8, autoAlpha: 0 })
          .from(".sidebar", { x: -12, autoAlpha: 0 }, "<0.05")
          .from(".content > *", { y: 12, autoAlpha: 0, stagger: 0.06 }, "<0.05");
      }, root.current);
      setReady(true);
      return revert;
    },
    { scope: root },
  );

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
  const finished = run !== null && TERMINAL.has(run.status);

  const stages: StageInfo[] = [
    { id: "repo", title: "Repository", icon: "upload", state: workspaceId ? "done" : "current" },
    { id: "task", title: "Task", icon: "task", state: !workspaceId ? "locked" : run ? "done" : "current" },
    { id: "progress", title: "Progress", icon: "activity", state: !run ? "locked" : finished ? "done" : "current" },
    { id: "report", title: "Report", icon: "report", state: !finished ? "locked" : run?.mode === "fix" ? "done" : "current" },
  ];
  if (run?.mode !== "investigate") {
    const patchState: StageState = !finished || run?.mode !== "fix" ? "locked" : "current";
    stages.push({ id: "patch", title: "Patch review", icon: "diff", state: patchState });
  }

  return (
    <div className="app" ref={root}>
      <a className="skip-link" href="#content">
        Skip to content
      </a>
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark">
            <Icon name="logo" size={18} />
          </span>
          <div>
            <div className="brand-name">AI Software Engineer</div>
            <div className="brand-sub">Investigate · Propose · Review · Verify</div>
          </div>
        </div>
        <div className="topbar-meta">
          {workspaceId && (
            <span className="chip mono" title={`workspace ${workspaceId}`}>
              <Icon name="lock" size={13} /> workspace {workspaceId.slice(0, 8)}
            </span>
          )}
          {run && <StatusPill status={run.status} />}
        </div>
      </header>

      <div className="shell">
        <nav className="sidebar" aria-label="Workflow">
          <p className="sidebar-label">Workflow</p>
          <ol className="stepper">
            {stages.map((s, i) => (
              <li key={s.id} className={`step step-${s.state}`}>
                <a href={`#stage-${s.id}`} aria-current={s.state === "current" ? "step" : undefined}>
                  <span className="step-num" aria-hidden="true">
                    {s.state === "done" ? <Icon name="check" size={13} /> : i + 1}
                  </span>
                  <span className="step-title">{s.title}</span>
                  <span className="sr-only">
                    {s.state === "done" ? " (done)" : s.state === "locked" ? " (not available yet)" : " (current)"}
                  </span>
                </a>
              </li>
            ))}
          </ol>

          <div className="safety-note">
            <Icon name="shield" size={15} />
            <p>
              Code runs only in an isolated sandbox. Nothing is written until you approve and apply a patch.
            </p>
          </div>

          {history.length > 0 && (
            <>
              <p className="sidebar-label">
                <Icon name="history" size={13} /> Run history
              </p>
              <ul className="history">
                {history.map((h) => (
                  <li key={h.id}>
                    <button
                      className={`history-item${run?.id === h.id ? " is-active" : ""}`}
                      onClick={() => openPastRun(h.id)}
                    >
                      <span className={`dot dot-${STATUS_TONE[h.status]}`} aria-hidden="true" />
                      <span className="history-text">
                        <span className="history-task">{h.task.slice(0, 80)}</span>
                        <span className="history-meta mono">
                          {h.created_at.replace("T", " ").slice(5, 16)} · {h.mode} · {h.status}
                          {h.stats?.patch_status ? ` · patch ${h.stats.patch_status}` : ""}
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </>
          )}
        </nav>

        <main id="content" className="content" tabIndex={-1}>
          <p className="intro">
            Upload a repository, describe a bug, and the agent investigates it and can propose a patch for your
            review. Uploaded code is sent to the configured LLM provider, so use sample or open-source
            repositories only.
          </p>

          <StageCard info={stages[0]} index={1} animateOnMount={ready}>
            <div className="upload-row">
              <label className="file-drop">
                <Icon name="upload" size={18} />
                <span className="file-drop-text">{file ? file.name : "Choose a repository .zip"}</span>
                <input
                  type="file"
                  accept=".zip"
                  aria-label="Repository ZIP"
                  onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                />
              </label>
              <button className={workspaceId ? "btn" : "btn btn-primary"} onClick={upload} disabled={!file}>
                Upload ZIP
              </button>
            </div>
            {workspaceId && (
              <p className="hint ok-text">
                <Icon name="check" size={14} /> Uploaded as workspace <span className="mono">{workspaceId}</span>
              </p>
            )}
            {uploadError && (
              <p className="error" role="alert">
                {uploadError}
              </p>
            )}
          </StageCard>

          <StageCard info={stages[1]} index={2} animateOnMount={ready}>
            <fieldset className="plain" disabled={!workspaceId}>
              <label className="field-label" htmlFor="task-input">
                What should the agent look into?
              </label>
              <textarea
                id="task-input"
                placeholder="Describe the bug, e.g. 'Users cannot log in when their email has uppercase letters.'"
                value={task}
                onChange={(e) => setTask(e.target.value)}
              />
              <label className="toggle">
                <input
                  type="checkbox"
                  checked={mode === "fix"}
                  onChange={(e) => setMode(e.target.checked ? "fix" : "investigate")}
                />
                <span>Also propose a fix (patch for review)</span>
              </label>
              <div className="actions">
                <button className="btn btn-primary" onClick={start} disabled={running || !task.trim()}>
                  <Icon name="play" size={14} /> Start
                </button>
                <button className="btn" onClick={() => run && api.cancelRun(run.id)} disabled={!running}>
                  <Icon name="stop" size={14} /> Cancel
                </button>
                {run && (
                  <span className="hint mono">
                    run {run.id.slice(0, 8)} · {run.mode} · {run.status}
                  </span>
                )}
              </div>
              {startError && (
                <p className="error" role="alert">
                  {startError}
                </p>
              )}
            </fieldset>
          </StageCard>

          {run && (
            <>
              <StageCard info={stages[2]} index={3} animateOnMount={ready}>
                <EventLog events={events} />
              </StageCard>

              <StageCard info={stages[3]} index={4} animateOnMount={ready}>
                {finished ? (
                  <ReportView run={run} />
                ) : (
                  <div className="working">
                    <span className="spinner" aria-hidden="true" /> Working…
                  </div>
                )}
              </StageCard>

              {run.mode === "fix" && finished && (
                <StageCard info={stages[4]} index={5} animateOnMount={ready}>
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
                </StageCard>
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}

type StageState = "done" | "current" | "locked";

interface StageInfo {
  id: string;
  title: string;
  icon: IconName;
  state: StageState;
}

const STATUS_TONE: Record<RunStatus, string> = {
  queued: "muted",
  running: "accent",
  completed: "ok",
  failed: "bad",
  cancelled: "muted",
};

function StatusPill({ status }: { status: RunStatus }) {
  return (
    <span className={`pill pill-${STATUS_TONE[status]}`}>
      <span className={`dot dot-${STATUS_TONE[status]}${status === "running" ? " dot-pulse" : ""}`} aria-hidden="true" />
      {status}
    </span>
  );
}

function StageCard({
  info,
  index,
  animateOnMount,
  children,
}: {
  info: StageInfo;
  index: number;
  animateOnMount: boolean;
  children: ReactNode;
}) {
  const ref = useRef<HTMLElement>(null);
  // Cards that appear after the first paint (progress, report, patch) rise into place.
  useGSAP(
    () => {
      if (!animateOnMount) return;
      return whenMotionAllowed(() => {
        gsap.from(ref.current, { y: 16, autoAlpha: 0, duration: 0.4, clearProps: "opacity,visibility,transform" });
      });
    },
    { scope: ref },
  );
  return (
    <section
      ref={ref}
      id={`stage-${info.id}`}
      className={`stage stage-${info.state}`}
      aria-labelledby={`stage-${info.id}-title`}
    >
      <header className="stage-header">
        <span className="stage-num" aria-hidden="true">
          {info.state === "done" ? <Icon name="check" size={14} /> : index}
        </span>
        <Icon name={info.icon} size={17} className="stage-icon" />
        <h2 id={`stage-${info.id}-title`}>{info.title}</h2>
        {info.state === "locked" && <span className="stage-hint">Waiting for the previous step</span>}
      </header>
      <div className="stage-body">{children}</div>
    </section>
  );
}
