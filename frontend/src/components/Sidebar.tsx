import type { Run, RunStatus } from "../types";
import { Icon } from "./Icon";

export const STATUS_TONE: Record<RunStatus, string> = {
  queued: "muted",
  running: "accent",
  completed: "ok",
  failed: "bad",
  cancelled: "muted",
};

interface Props {
  workspaceId: string | null;
  repoName: string | null;
  history: Run[];
  activeRunId: string | null;
  onNewTask: () => void;
  onOpenRun: (runId: string) => void;
  onChangeRepo: () => void;
  /** Signed-in user name; set only when the server requires authentication. */
  user?: string | null;
  onSignOut?: () => void;
}

function when(iso: string) {
  return iso.replace("T", " ").slice(5, 16);
}

export function Sidebar({
  workspaceId,
  repoName,
  history,
  activeRunId,
  onNewTask,
  onOpenRun,
  onChangeRepo,
  user,
  onSignOut,
}: Props) {
  return (
    <aside className="sidebar" aria-label="Navigation">
      <div className="brand">
        <span className="brand-mark">
          <Icon name="logo" size={18} />
        </span>
        <div>
          <div className="brand-name">AI Software Engineer</div>
          <div className="brand-sub">agentic code review</div>
        </div>
      </div>

      <button className="btn btn-primary btn-block" onClick={onNewTask}>
        <Icon name="plus" size={15} /> New task
      </button>

      <section className="side-section" aria-label="Repository">
        <p className="side-label">Repository</p>
        {workspaceId ? (
          <div className="repo-card">
            <Icon name="box" size={16} className="repo-icon" />
            <div className="repo-text">
              <span className="repo-name">{repoName ?? "Uploaded repository"}</span>
              <span className="repo-id mono">{workspaceId.slice(0, 12)}</span>
            </div>
            <button className="btn btn-ghost btn-xs" onClick={onChangeRepo}>
              Change
            </button>
          </div>
        ) : (
          <p className="side-empty">No repository yet. Upload a ZIP to begin.</p>
        )}
      </section>

      <section className="side-section side-runs" aria-label="Runs">
        <p className="side-label">Runs</p>
        {history.length === 0 ? (
          <p className="side-empty">Your runs will appear here.</p>
        ) : (
          <ul className="run-list">
            {history.map((h) => (
              <li key={h.id}>
                <button
                  className={`run-item${activeRunId === h.id ? " is-active" : ""}`}
                  onClick={() => onOpenRun(h.id)}
                  aria-current={activeRunId === h.id ? "page" : undefined}
                >
                  <span className={`dot dot-${STATUS_TONE[h.status]}`} aria-hidden="true" />
                  <span className="run-item-text">
                    <span className="run-item-task">{h.task}</span>
                    <span className="run-item-meta">
                      {when(h.created_at)} · {h.mode === "fix" ? "fix" : "investigate"} · {h.status}
                      {h.stats?.patch_status ? ` · patch ${h.stats.patch_status}` : ""}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      {user && onSignOut && (
        <div className="side-user">
          <span className="side-user-name">
            Signed in as <strong>{user}</strong>
          </span>
          <button className="btn btn-ghost btn-xs" onClick={onSignOut}>
            Sign out
          </button>
        </div>
      )}

      <div className="side-foot">
        <Icon name="shield" size={15} />
        <p>Code runs only in an isolated sandbox. Nothing is written until you approve and apply a patch.</p>
      </div>
    </aside>
  );
}
