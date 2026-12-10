import { type KeyboardEvent, useRef } from "react";

import { gsap, useGSAP, whenMotionAllowed } from "../motion";
import type { Patch, Run, RunEvent, RunStatus } from "../types";
import { EventLog } from "./EventLog";
import { Icon } from "./Icon";
import { PatchReview } from "./PatchReview";
import { ReportView } from "./ReportView";
import { STATUS_TONE } from "./Sidebar";

export type RunTab = "activity" | "report" | "patch";
export type PhaseState = "done" | "current" | "upcoming" | "failed" | "skipped";
export interface Phase {
  key: string;
  label: string;
  state: PhaseState;
}

const TERMINAL = new Set<RunStatus>(["completed", "failed", "cancelled"]);

/** The tab worth opening first: the log while running, the patch when there is one, otherwise the report. */
export function defaultTab(run: Run, patches: Patch[]): RunTab {
  if (!TERMINAL.has(run.status)) return "activity";
  if (run.mode === "fix" && patches.length > 0) return "patch";
  return "report";
}

/** Phase tracker state, derived only from the run's status, its events and its patches. */
export function runPhases(run: Run, events: RunEvent[], patches: Patch[]): Phase[] {
  const seen = new Set(events.map((e) => e.type));
  const finished = TERMINAL.has(run.status);
  const ok = run.status === "completed";
  const investigated = seen.has("report") || seen.has("propose_started") || (finished && ok);
  const phases: Phase[] = [
    { key: "investigate", label: "Investigate", state: investigated ? "done" : run.status === "queued" ? "upcoming" : "current" },
  ];

  if (run.mode === "investigate") {
    phases.push({ key: "report", label: "Report", state: finished && ok ? "done" : "upcoming" });
  } else {
    const proposed = seen.has("patch_proposed") || seen.has("patch_not_produced");
    phases.push({
      key: "propose",
      label: "Propose",
      state: proposed ? "done" : seen.has("propose_started") ? "current" : "upcoming",
    });
    phases.push({
      key: "test",
      label: "Test",
      state: seen.has("tests_finished")
        ? "done"
        : seen.has("tests_started")
          ? "current"
          : finished && proposed
            ? "skipped"
            : "upcoming",
    });
    const patch = patches[0];
    phases.push({
      key: "review",
      label: "Review",
      state: !finished || !patch || patch.status === "invalid"
        ? finished && ok
          ? "skipped"
          : "upcoming"
        : patch.status === "applied" || patch.status === "rejected"
          ? "done"
          : "current",
    });
  }

  if (finished && !ok) {
    const stuck = phases.find((p) => p.state === "current") ?? phases.find((p) => p.state === "upcoming");
    if (stuck) stuck.state = "failed";
  }
  return phases;
}

const PATCH_LABEL: Record<Patch["status"], string> = {
  validated: "proposed",
  approved: "approved",
  applied: "applied",
  rejected: "rejected",
  stale: "stale",
  invalid: "invalid",
};

interface Props {
  run: Run;
  events: RunEvent[];
  patches: Patch[];
  tab: RunTab;
  onTab: (tab: RunTab) => void;
  onCancel: () => void;
  onPatchChange: (patch: Patch) => void;
}

export function RunView({ run, events, patches, tab, onTab, onCancel, onPatchChange }: Props) {
  const root = useRef<HTMLDivElement>(null);
  const finished = TERMINAL.has(run.status);
  const phases = runPhases(run, events, patches);
  const stats = run.stats;
  const tabs: { id: RunTab; label: string; badge?: string }[] = [
    { id: "activity", label: "Activity", badge: String(events.length) },
    { id: "report", label: "Report" },
  ];
  if (run.mode === "fix") {
    tabs.push({ id: "patch", label: "Patch review", badge: patches[0] ? PATCH_LABEL[patches[0].status] : undefined });
  }

  // Opening a run: header and tracker rise in.
  useGSAP(
    () =>
      whenMotionAllowed(() => {
        gsap.from(".run-head > *", { y: 8, autoAlpha: 0, stagger: 0.05, duration: 0.3, clearProps: "opacity,visibility,transform" });
      }),
    { dependencies: [run.id], scope: root, revertOnUpdate: true },
  );
  // Switching tabs: the panel fades up.
  useGSAP(
    () =>
      whenMotionAllowed(() => {
        gsap.from(".tab-panel", { y: 8, autoAlpha: 0, duration: 0.3, clearProps: "opacity,visibility,transform" });
      }),
    { dependencies: [tab, run.id], scope: root, revertOnUpdate: true },
  );
  // A phase reached: its node pops.
  const doneKey = phases.map((p) => p.state).join();
  useGSAP(
    () =>
      whenMotionAllowed(() => {
        gsap.from(".phase-current .phase-node", { scale: 0.6, duration: 0.35, ease: "back.out(2)", clearProps: "transform" });
      }),
    { dependencies: [doneKey], scope: root },
  );

  function tabKeys(e: KeyboardEvent<HTMLDivElement>) {
    const i = tabs.findIndex((t) => t.id === tab);
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const nextTab = tabs[(i + step + tabs.length) % tabs.length];
    onTab(nextTab.id);
    root.current?.querySelector<HTMLButtonElement>(`#tab-${nextTab.id}`)?.focus();
  }

  return (
    <div className="run" ref={root}>
      <header className="run-head">
        <div className="run-title-row">
          <h1 className="run-title">{run.task}</h1>
          <div className="run-actions">
            {!finished && (
              <button className="btn" onClick={onCancel}>
                <Icon name="stop" size={14} /> Cancel run
              </button>
            )}
          </div>
        </div>
        <div className="run-meta">
          <span className={`pill pill-${STATUS_TONE[run.status]}`}>
            <span
              className={`dot dot-${STATUS_TONE[run.status]}${run.status === "running" ? " dot-pulse" : ""}`}
              aria-hidden="true"
            />
            {run.status}
          </span>
          <span className="meta-item">
            <Icon name={run.mode === "fix" ? "sparkle" : "search"} size={13} />
            {run.mode === "fix" ? "Investigate + fix" : "Investigate"}
          </span>
          {run.model && (
            <span className="meta-item mono">
              <Icon name="cpu" size={13} />
              {run.model}
            </span>
          )}
          {stats?.duration_seconds !== undefined && (
            <span className="meta-item">
              <Icon name="clock" size={13} />
              {stats.duration_seconds}s
            </span>
          )}
          {stats && (stats.input_tokens || stats.output_tokens) ? (
            <span className="meta-item">{((stats.input_tokens ?? 0) + (stats.output_tokens ?? 0)).toLocaleString()} tokens</span>
          ) : null}
          <span className="meta-item mono muted">#{run.id.slice(0, 8)}</span>
        </div>

        <ol className="phases" aria-label="Run phases">
          {phases.map((p) => (
            <li key={p.key} className={`phase phase-${p.state}`}>
              <span className="phase-node" aria-hidden="true">
                {p.state === "done" ? (
                  <Icon name="check" size={12} />
                ) : p.state === "failed" ? (
                  <Icon name="x" size={12} />
                ) : p.state === "current" && !finished ? (
                  <span className="spinner spinner-xs" />
                ) : null}
              </span>
              <span className="phase-label">{p.label}</span>
              <span className="sr-only">: {p.state}</span>
            </li>
          ))}
        </ol>
      </header>

      <div className="tabs" role="tablist" aria-label="Run details" onKeyDown={tabKeys}>
        {tabs.map((t) => (
          <button
            key={t.id}
            id={`tab-${t.id}`}
            role="tab"
            aria-selected={tab === t.id}
            aria-controls={`panel-${t.id}`}
            tabIndex={tab === t.id ? 0 : -1}
            className={`tab${tab === t.id ? " is-active" : ""}`}
            onClick={() => onTab(t.id)}
          >
            {t.label}
            {t.badge && <span className={`tab-badge${t.id === "patch" ? ` tab-badge-${patches[0]?.status}` : ""}`}>{t.badge}</span>}
          </button>
        ))}
      </div>

      <div className="tab-panel" role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "activity" && <EventLog events={events} />}
        {tab === "report" &&
          (finished ? (
            <ReportView run={run} />
          ) : (
            <div className="empty-state">
              <span className="spinner" aria-hidden="true" />
              <p>The report appears when the agent finishes investigating.</p>
              <button className="btn btn-ghost" onClick={() => onTab("activity")}>
                Watch activity
              </button>
            </div>
          ))}
        {tab === "patch" &&
          (!finished ? (
            <div className="empty-state">
              <span className="spinner" aria-hidden="true" />
              <p>A patch is proposed after the investigation.</p>
            </div>
          ) : patches.length === 0 ? (
            <div className="empty-state">
              <Icon name="info" size={20} />
              <p>No patch was produced for this run. See the Report tab for the findings.</p>
            </div>
          ) : (
            patches.map((p) => <PatchReview key={p.id} patch={p} onChange={onPatchChange} />)
          ))}
      </div>
    </div>
  );
}
