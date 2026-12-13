import { useCallback, useEffect, useRef, useState } from "react";

import { api, onUnauthorized } from "./api";
import { Composer } from "./components/Composer";
import { Login } from "./components/Login";
import { RunView, defaultTab, type RunTab } from "./components/RunView";
import { Sidebar } from "./components/Sidebar";
import { Toasts, useToasts } from "./components/Toasts";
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
  const [workspaceId, setWorkspaceId] = useState<string | null>(null);
  const [repoName, setRepoName] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [task, setTask] = useState("");
  const [mode, setMode] = useState<RunMode>("fix");
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [patches, setPatches] = useState<Patch[]>([]);
  const [history, setHistory] = useState<Run[]>([]);
  const [tab, setTab] = useState<RunTab>("activity");
  const source = useRef<EventSource | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const { toasts, notify, dismiss } = useToasts();
  // "loading" until the server says whether a login is needed; "login" shows the sign-in form.
  const [auth, setAuth] = useState<"loading" | "ready" | "login">("loading");
  const [user, setUser] = useState<string | null>(null);

  useEffect(() => {
    onUnauthorized(() => setAuth("login"));
    api
      .session()
      .then((info) => {
        setUser(info.user);
        setAuth(info.authenticated ? "ready" : "login");
      })
      .catch(() => setAuth("ready")); // server unreachable: let the normal error messages show
    return () => onUnauthorized(null);
  }, []);

  // First paint: the sidebar slides in and the home content rises, staggered.
  useGSAP(
    () =>
      whenMotionAllowed(() => {
        gsap
          .timeline({ defaults: { duration: 0.45, clearProps: "opacity,visibility,transform" } })
          .from(".sidebar", { x: -12, autoAlpha: 0 })
          .from(".home > *", { y: 12, autoAlpha: 0, stagger: 0.06 }, "<0.05");
      }, root.current),
    { scope: root, dependencies: [auth === "ready"] },
  );

  const refreshHistory = useCallback((id: string) => {
    api.listRuns(id).then(setHistory).catch(() => setHistory([]));
  }, []);

  const loadRun = useCallback(async (runId: string) => {
    const [loaded, loadedPatches] = await Promise.all([api.getRun(runId), api.listPatches(runId)]);
    setRun(loaded);
    setPatches(loadedPatches);
    return { loaded, loadedPatches };
  }, []);

  useEffect(() => () => source.current?.close(), []);

  async function upload(file: File) {
    setUploading(true);
    setUploadError(null);
    try {
      const { workspace_id } = await api.uploadWorkspace(file);
      setWorkspaceId(workspace_id);
      setRepoName(file.name);
      setHistory([]);
      refreshHistory(workspace_id);
      notify(`${file.name} uploaded`);
    } catch (e) {
      setUploadError((e as Error).message);
    } finally {
      setUploading(false);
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
      const { loaded, loadedPatches } = await loadRun(runId);
      setTab(defaultTab(loaded, loadedPatches));
      notify(
        loaded.status === "completed"
          ? loadedPatches.length > 0
            ? "Run finished — a patch is ready for review"
            : "Run finished — report ready"
          : `Run ${loaded.status}`,
        loaded.status === "completed" ? "ok" : "bad",
      );
      if (loaded.workspace_id) refreshHistory(loaded.workspace_id);
    });
  }

  async function start() {
    if (!workspaceId || !task.trim()) return;
    setStarting(true);
    setStartError(null);
    try {
      const created = await api.createRun(workspaceId, task.trim(), mode);
      setEvents([]);
      setPatches([]);
      setRun(created);
      setTab("activity");
      setTask("");
      follow(created.id);
      refreshHistory(workspaceId);
    } catch (e) {
      setStartError((e as Error).message);
    } finally {
      setStarting(false);
    }
  }

  async function openPastRun(runId: string) {
    source.current?.close();
    try {
      const { loaded, loadedPatches } = await loadRun(runId);
      setEvents(await api.listEvents(runId));
      setTab(defaultTab(loaded, loadedPatches));
      if (!TERMINAL.has(loaded.status)) follow(runId);
    } catch (e) {
      notify((e as Error).message, "bad");
    }
  }

  function newTask() {
    source.current?.close();
    source.current = null;
    setRun(null);
    setEvents([]);
    setPatches([]);
  }

  function changeRepo() {
    newTask();
    setWorkspaceId(null);
    setRepoName(null);
    setHistory([]);
  }

  async function cancel() {
    if (!run) return;
    try {
      await api.cancelRun(run.id);
      notify("Cancellation requested", "info");
    } catch (e) {
      notify((e as Error).message, "bad");
    }
  }

  function patchChanged(updated: Patch) {
    const before = patches.find((p) => p.id === updated.id)?.status;
    setPatches((all) => all.map((x) => (x.id === updated.id ? updated : x)));
    if (before === updated.status) return;
    const messages: Partial<Record<Patch["status"], [string, "ok" | "bad" | "info"]>> = {
      approved: ["Patch approved — apply it when ready", "ok"],
      applied: ["Patch applied to the workspace copy", "ok"],
      rejected: ["Patch rejected", "info"],
      stale: ["Patch is stale — the files changed", "bad"],
    };
    const message = messages[updated.status];
    if (message) notify(message[0], message[1]);
    if (run) refreshHistory(run.workspace_id);
  }

  async function signIn(key: string) {
    const info = await api.login(key); // throws ApiError with the server's message
    setUser(info.user);
    setAuth("ready");
  }

  async function signOut() {
    source.current?.close();
    source.current = null;
    await api.logout().catch(() => undefined);
    setRun(null);
    setEvents([]);
    setPatches([]);
    setWorkspaceId(null);
    setRepoName(null);
    setHistory([]);
    setUser(null);
    setAuth("login");
  }

  if (auth === "loading") return <div className="app" ref={root} aria-busy="true" />;
  if (auth === "login") {
    return (
      <div className="app" ref={root}>
        <Login onSubmit={signIn} />
      </div>
    );
  }

  return (
    <div className="app" ref={root}>
      <a className="skip-link" href="#content">
        Skip to content
      </a>
      <Sidebar
        workspaceId={workspaceId}
        repoName={repoName}
        history={history}
        activeRunId={run?.id ?? null}
        onNewTask={newTask}
        onOpenRun={openPastRun}
        onChangeRepo={changeRepo}
        user={user}
        onSignOut={signOut}
      />
      <main id="content" className="main" tabIndex={-1}>
        {run ? (
          <RunView
            run={run}
            events={events}
            patches={patches}
            tab={tab}
            onTab={setTab}
            onCancel={cancel}
            onPatchChange={patchChanged}
          />
        ) : (
          <Composer
            workspaceId={workspaceId}
            repoName={repoName}
            uploading={uploading}
            uploadError={uploadError}
            onFile={upload}
            onChangeRepo={changeRepo}
            task={task}
            onTask={setTask}
            mode={mode}
            onMode={setMode}
            starting={starting}
            startError={startError}
            onStart={start}
          />
        )}
      </main>
      <Toasts toasts={toasts} onDismiss={dismiss} />
    </div>
  );
}
