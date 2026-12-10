import { useEffect, useRef } from "react";

import type { RunEvent } from "../types";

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
      return `→ ${d.name}(${JSON.stringify(d.args)})`;
    case "tool_result":
      return `${d.ok ? "✓" : "✗"} ${d.name}: ${d.summary}${d.truncated ? " (truncated)" : ""}`;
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
        ? `✓ Patch passed validation (attempt ${d.attempt}): ${(d.files as string[]).join(", ")}`
        : `✗ Patch rejected (attempt ${d.attempt}): ${(d.errors as string[]).join("; ")}`;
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

export function EventLog({ events }: { events: RunEvent[] }) {
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => {
    list.current?.scrollTo?.({ top: list.current.scrollHeight });
  }, [events.length]);

  if (events.length === 0) return <p className="muted">No activity yet.</p>;
  return (
    <ul className="events" ref={list}>
      {events.map((event, i) => (
        <li key={event.id ?? `e${i}`} className={event.type === "error" ? "error" : undefined}>
          {describeEvent(event)}
        </li>
      ))}
    </ul>
  );
}
