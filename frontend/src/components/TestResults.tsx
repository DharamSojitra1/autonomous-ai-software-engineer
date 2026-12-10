import type { PatchTestRun } from "../types";

const LABEL: Record<string, string> = {
  passed: "passed",
  failed: "failed",
  error: "error",
  no_tests: "no tests",
  timeout: "timed out",
  ambiguous: "result unclear",
};

const TONE: Record<string, string> = {
  passed: "ok",
  failed: "bad",
  error: "bad",
  timeout: "bad",
  no_tests: "warn",
  ambiguous: "warn",
};

function Phase({ title, run }: { title: string; run: PatchTestRun | undefined }) {
  if (!run) {
    return (
      <div className="test-phase">
        <strong>{title}:</strong> <span className="muted">not run yet</span>
      </div>
    );
  }
  if (!run.ran) {
    return (
      <div className="test-phase">
        <strong>{title}:</strong> <span className="muted">not run — {run.reason}</span>
      </div>
    );
  }
  const outcome = run.outcome ?? "ambiguous";
  const counts = run.result?.counts;
  return (
    <div className="test-phase" data-testid={`tests-${run.phase}`}>
      <strong>{title}:</strong>{" "}
      <span className={`badge badge-${TONE[outcome]}`}>{LABEL[outcome] ?? outcome}</span>
      {counts && (
        <span className="muted small">
          {" "}
          {counts.passed} passed · {counts.failed} failed · {counts.errors} errors · {counts.skipped} skipped ·{" "}
          {run.seconds}s
        </span>
      )}
      {run.result?.note && <div className="muted small">{run.result.note}</div>}
      {run.result && run.result.failures.length > 0 && (
        <ul className="failures">
          {run.result.failures.map((f) => (
            <li key={f.test} className="mono small">
              {f.kind}: {f.test} — {f.message}
            </li>
          ))}
        </ul>
      )}
      {run.output && (
        <details>
          <summary className="small">Output{run.output_truncated ? " (truncated)" : ""}</summary>
          <pre className="output mono">{run.output}</pre>
        </details>
      )}
    </div>
  );
}

interface Props {
  runs: PatchTestRun[];
  diffSha256: string;
}

/** Latest before/after sandbox results for the current diff. Text only, never HTML. */
export function TestResults({ runs, diffSha256 }: Props) {
  const current = runs.filter((r) => r.diff_sha256 === diffSha256);
  const latest = (phase: "before" | "after") => current.filter((r) => r.phase === phase).at(-1);
  return (
    <div className="tests" aria-label="Test results">
      <Phase title="Before the patch" run={latest("before")} />
      <Phase title="With the patch" run={latest("after")} />
      <p className="muted small">
        Tests run in an isolated container on a copy of the code. The results come from the repository's own
        test code, so treat them as evidence, not proof.
      </p>
    </div>
  );
}
