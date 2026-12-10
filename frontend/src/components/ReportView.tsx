import type { Run } from "../types";
import { Icon } from "./Icon";

export function ReportView({ run }: { run: Run }) {
  const report = run.report;
  if (!report) {
    return run.error ? (
      <div className="empty-state empty-state-bad" role="alert">
        <Icon name="alert" size={22} />
        <strong>This run ended without a report</strong>
        <p>{run.error}</p>
      </div>
    ) : (
      <div className="empty-state">
        <Icon name="info" size={22} />
        <p>No report was produced{run.status === "cancelled" ? " because the run was cancelled" : ""}.</p>
      </div>
    );
  }
  const stats = run.stats;
  return (
    <div className="report">
      <p className="report-summary">{report.summary}</p>

      {stats && (
        <dl className="stats">
          <div>
            <dt>Iterations</dt>
            <dd>{stats.iterations ?? 0}</dd>
          </div>
          <div>
            <dt>Tool calls</dt>
            <dd>{stats.tool_calls ?? 0}</dd>
          </div>
          <div>
            <dt>Tokens</dt>
            <dd>{((stats.input_tokens ?? 0) + (stats.output_tokens ?? 0)).toLocaleString()}</dd>
          </div>
          <div>
            <dt>Duration</dt>
            <dd>{stats.duration_seconds ?? 0}s</dd>
          </div>
        </dl>
      )}

      {report.findings.length > 0 && <h3 className="subhead">Findings</h3>}
      {report.findings.map((f, i) => (
        <article className={`finding finding-${f.status}`} key={i}>
          <div className="finding-title">
            <span className={`badge badge-${f.status}`}>
              <Icon name={f.status === "verified" ? "check" : "info"} size={12} />
              {f.status}
            </span>
            <strong>{f.title}</strong>
          </div>
          {f.path && (
            <div className="mono path">
              {f.path}
              {f.start_line ? `:${f.start_line}${f.end_line ? `-${f.end_line}` : ""}` : ""}
            </div>
          )}
          <p>{f.explanation}</p>
        </article>
      ))}

      {report.relevant_files.length > 0 && (
        <>
          <h3 className="subhead">Relevant files</h3>
          <ul className="file-chips">
            {report.relevant_files.map((p) => (
              <li key={p} className="mono">
                {p}
              </li>
            ))}
          </ul>
        </>
      )}

      {report.suggested_next_steps.length > 0 && (
        <>
          <h3 className="subhead">Suggested next steps</h3>
          <ul className="next-steps">
            {report.suggested_next_steps.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </>
      )}

      {report.verification_notes.length > 0 && (
        <div className="notes">
          {report.verification_notes.map((n) => (
            <p className="hint" key={n}>
              <Icon name="info" size={13} /> Check: {n}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
