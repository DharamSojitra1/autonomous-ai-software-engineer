import type { Run } from "../types";

export function ReportView({ run }: { run: Run }) {
  const report = run.report;
  if (!report) {
    return <p className={run.error ? "error" : "muted"}>{run.error ? `No report: ${run.error}` : "No report."}</p>;
  }
  const stats = run.stats;
  return (
    <div className="report">
      <p>{report.summary}</p>
      {report.findings.map((f, i) => (
        <div className="finding" key={i}>
          <div>
            <span className={`badge badge-${f.status}`}>{f.status}</span> <strong>{f.title}</strong>
          </div>
          {f.path && (
            <div className="mono muted">
              {f.path}
              {f.start_line ? `:${f.start_line}${f.end_line ? `-${f.end_line}` : ""}` : ""}
            </div>
          )}
          <p>{f.explanation}</p>
        </div>
      ))}
      {report.relevant_files.length > 0 && (
        <p className="mono small">Relevant files: {report.relevant_files.join(", ")}</p>
      )}
      {report.suggested_next_steps.length > 0 && (
        <ul>
          {report.suggested_next_steps.map((s) => (
            <li key={s}>{s}</li>
          ))}
        </ul>
      )}
      {report.verification_notes.map((n) => (
        <p className="muted small" key={n}>
          Check: {n}
        </p>
      ))}
      {stats && (
        <p className="muted small">
          {stats.iterations ?? 0} iterations · {stats.tool_calls ?? 0} tool calls ·{" "}
          {(stats.input_tokens ?? 0) + (stats.output_tokens ?? 0)} tokens · {stats.duration_seconds ?? 0}s
        </p>
      )}
    </div>
  );
}
