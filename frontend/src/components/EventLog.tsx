import { useRef } from "react";

import { gsap, useGSAP, whenMotionAllowed } from "../motion";
import type { RunEvent } from "../types";
import { Icon, type IconName } from "./Icon";

export function describeEvent(event: RunEvent): string {
  const d = event.data as Record<string, any>;
  switch (event.type) {
    case "run_created":
      return `Run created (${d.mode ?? "investigate"} mode, model ${d.model ?? "?"})`;
    case "run_started":
      return "Run started";
    case "plan":
      return `Plan:\n${d.plan}`;
    case "tool_call":
      return `${d.name}(${JSON.stringify(d.args)})`;
    case "tool_result":
      return `${d.name}: ${d.summary}${d.truncated ? " (truncated)" : ""}`;
    case "model_message":
      return `Model: ${d.text}`;
    case "limit_reached":
      return `Limit reached: ${d.reason}`;
    case "report":
      return `Report submitted (${d.findings} finding(s))`;
    case "propose_started":
      return "Proposing a patch…";
    case "patch_validated":
      return d.ok
        ? `Patch passed validation (attempt ${d.attempt}): ${(d.files as string[]).join(", ")}`
        : `Patch rejected (attempt ${d.attempt}): ${(d.errors as string[]).join("; ")}`;
    case "patch_not_produced":
      return `No patch produced: ${d.reason}`;
    case "patch_proposed":
      return `Patch stored for review (${d.status})`;
    case "tests_started":
      return "Running tests in the sandbox (before and after the patch)…";
    case "tests_finished":
      return d.error
        ? `Tests could not run: ${d.error}`
        : `Tests — before: ${d.before}, after: ${d.after}${d.reason ? ` (${d.reason})` : ""}`;
    case "error":
      return `Error: ${d.message}`;
    case "cancel_requested":
      return "Cancellation requested";
    case "cancelled":
      return "Cancelled";
    case "run_finished":
      return `Run finished: ${d.status}`;
    default:
      return event.type;
  }
}

type Tone = "ok" | "bad" | "warn" | "accent" | "muted";

/** Icon, tone and short tag for a log line, so lines are scannable without relying on color alone. */
export function eventKind(event: RunEvent): { icon: IconName; tone: Tone; tag: string } {
  const d = event.data as Record<string, unknown>;
  switch (event.type) {
    case "tool_call":
      return { icon: "tool", tone: "accent", tag: "call" };
    case "tool_result":
      return d.ok ? { icon: "check", tone: "ok", tag: "ok" } : { icon: "x", tone: "bad", tag: "fail" };
    case "plan":
      return { icon: "task", tone: "accent", tag: "plan" };
    case "model_message":
      return { icon: "chat", tone: "muted", tag: "model" };
    case "patch_validated":
      return d.ok ? { icon: "check", tone: "ok", tag: "patch" } : { icon: "x", tone: "bad", tag: "patch" };
    case "patch_proposed":
    case "propose_started":
    case "patch_not_produced":
      return { icon: "diff", tone: "warn", tag: "patch" };
    case "tests_started":
    case "tests_finished":
      return { icon: "flask", tone: d.error ? "warn" : "accent", tag: "tests" };
    case "limit_reached":
    case "cancel_requested":
    case "cancelled":
      return { icon: "alert", tone: "warn", tag: "stop" };
    case "error":
      return { icon: "alert", tone: "bad", tag: "error" };
    case "report":
      return { icon: "report", tone: "ok", tag: "report" };
    case "run_finished":
      return { icon: "info", tone: d.status === "completed" ? "ok" : d.status === "failed" ? "bad" : "muted", tag: "run" };
    default:
      return { icon: "arrow", tone: "muted", tag: "run" };
  }
}

export function EventLog({ events }: { events: RunEvent[] }) {
  const list = useRef<HTMLOListElement>(null);
  const shown = useRef(0);

  useGSAP(
    () => {
      list.current?.scrollTo?.({ top: list.current.scrollHeight });
      const items = list.current ? Array.from(list.current.children).slice(shown.current) : [];
      shown.current = events.length;
      if (items.length === 0 || items.length > 20) return; // bulk loads (history) appear instantly
      return whenMotionAllowed(() => {
        gsap.from(items, { x: -8, autoAlpha: 0, duration: 0.25, stagger: 0.03, clearProps: "opacity,visibility,transform" });
      });
    },
    { dependencies: [events.length], scope: list },
  );

  if (events.length === 0) return <p className="muted">No activity yet.</p>;
  return (
    <div className="terminal">
      <div className="terminal-bar" aria-hidden="true">
        <span />
        <span />
        <span />
        <em className="mono">agent log · {events.length} events</em>
      </div>
      <ol className="events mono" ref={list} aria-label="Agent activity">
        {events.map((event, i) => {
          const kind = eventKind(event);
          return (
            <li key={event.id ?? `e${i}`} className={`event event-${kind.tone}`}>
              <Icon name={kind.icon} size={13} className="event-icon" />
              <span className="event-tag">{kind.tag}</span>
              <span className="event-text">{describeEvent(event)}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
