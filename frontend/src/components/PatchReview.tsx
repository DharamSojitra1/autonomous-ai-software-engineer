import { useCallback, useEffect, useState } from "react";

import { api as defaultApi, type Api } from "../api";
import type { AuditEntry, Patch, PatchDiff, PatchTestRun } from "../types";
import { DiffViewer } from "./DiffViewer";
import { TestResults } from "./TestResults";

interface Props {
  patch: Patch;
  api?: Api;
  onChange?: (patch: Patch) => void;
}

const DOWNLOADABLE = new Set<Patch["status"]>(["validated", "approved", "applied"]);

const BANNERS: Record<Patch["status"], { text: string; tone: string }> = {
  validated: { text: "PROPOSED — NOT APPLIED. Review the diff before approving.", tone: "warn" },
  approved: { text: "APPROVED — NOT APPLIED YET. Applying writes these changes to the workspace.", tone: "warn" },
  applied: { text: "APPLIED to the workspace files.", tone: "ok" },
  rejected: { text: "REJECTED — this patch will not be applied.", tone: "muted" },
  stale: { text: "STALE — the files changed since this patch was proposed. It cannot be applied.", tone: "bad" },
  invalid: { text: "INVALID — the agent did not produce a patch that passed validation.", tone: "bad" },
};

export function PatchReview({ patch: initial, api = defaultApi, onChange }: Props) {
  const [patch, setPatch] = useState(initial);
  const [diff, setDiff] = useState<PatchDiff | null>(null);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tests, setTests] = useState<PatchTestRun[]>([]);
  const [testing, setTesting] = useState(false);

  const refreshAudit = useCallback(() => {
    api.getAudit(initial.id).then(setAudit).catch(() => setAudit([]));
  }, [api, initial.id]);

  useEffect(() => {
    setPatch(initial);
    setDiff(null);
    setError(null);
    if (initial.status !== "invalid") {
      api.getPatchDiff(initial.id).then(setDiff).catch((e: Error) => setError(e.message));
    }
    refreshAudit();
    setTests([]);
    if (initial.status !== "invalid") {
      api.listPatchTests(initial.id).then(setTests).catch(() => setTests([]));
    }
  }, [api, initial, refreshAudit]);

  async function runTests() {
    setTesting(true);
    setError(null);
    try {
      await api.runPatchTests(patch.id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setTesting(false);
      api.listPatchTests(patch.id).then(setTests).catch(() => undefined);
    }
  }

  async function act(action: () => Promise<Patch>) {
    setBusy(true);
    setError(null);
    try {
      const updated = await action();
      setPatch(updated);
      onChange?.(updated);
    } catch (e) {
      setError((e as Error).message);
      // The server may have marked the patch stale; reload its state.
      api.revalidatePatch(patch.id).then((p) => {
        setPatch(p);
        onChange?.(p);
      }).catch(() => undefined);
    } finally {
      setBusy(false);
      refreshAudit();
    }
  }

  const banner = BANNERS[patch.status];
  // Approval echoes the hash of the diff this reviewer actually loaded.
  const reviewedHash = diff?.diff_sha256 ?? null;

  return (
    <div className="patch" data-testid="patch-review">
      <div className={`banner banner-${banner.tone}`} role="status">
        {banner.text}
      </div>
      <p>{patch.summary}</p>

      {patch.validation.errors.length > 0 && (
        <ul className="errors" aria-label="Validation errors">
          {patch.validation.errors.map((e) => (
            <li key={e}>{e}</li>
          ))}
        </ul>
      )}
      {patch.validation.warnings.length > 0 && (
        <ul className="warnings" aria-label="Warnings">
          {patch.validation.warnings.map((w) => (
            <li key={w}>⚠ {w}</li>
          ))}
        </ul>
      )}

      {patch.validation.files.length > 0 && (
        <table className="file-list">
          <tbody>
            {patch.validation.files.map((f) => (
              <tr key={f.path}>
                <td className="mono">{f.path}</td>
                <td>{f.change}</td>
                <td className="add">+{f.additions}</td>
                <td className="remove">−{f.deletions}</td>
                <td>{f.is_test && <span className="badge">test</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {diff && (
        <>
          <DiffViewer diff={diff.diff} />
          <p className="muted small">
            diff sha256 <span className="mono">{diff.diff_sha256.slice(0, 16)}…</span>
            {diff.redactions > 0 && ` · ${diff.redactions} likely secret(s) hidden in this view`}
          </p>
        </>
      )}

      {diff && DOWNLOADABLE.has(patch.status) && (
        <div className="download">
          <a
            className="button"
            href={api.downloadUrl(patch.id)}
            download
            onClick={() => window.setTimeout(refreshAudit, 1000)}
          >
            Download .patch
          </a>
          <p className="muted small">
            Apply it in your own repository, from its root folder:{" "}
            <code className="mono">git apply patch-{patch.id.slice(0, 8)}.patch</code>. The file&apos;s SHA-256 equals
            the diff hash above.
            {patch.status === "validated" && " This patch is not approved yet — review it before applying."}
            {diff.redactions > 0 && " The file contains the exact code, including the values hidden in this view."}
          </p>
        </div>
      )}

      {patch.status !== "invalid" && (
        <section className="tests-section">
          <h3>Tests</h3>
          <TestResults runs={tests} diffSha256={patch.diff_sha256} />
          {(patch.status === "validated" || patch.status === "approved") && (
            <button disabled={testing || busy} onClick={runTests}>
              {testing ? "Running tests…" : "Run tests in sandbox"}
            </button>
          )}
        </section>
      )}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {patch.status === "validated" && (
        <div className="actions">
          <textarea
            aria-label="Review comment"
            placeholder="Optional review comment"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
          <button
            disabled={busy || !reviewedHash}
            onClick={() => act(() => api.decidePatch(patch.id, "approve", reviewedHash!, comment))}
          >
            Approve this diff
          </button>
          <button
            disabled={busy || !reviewedHash}
            onClick={() => act(() => api.decidePatch(patch.id, "reject", reviewedHash!, comment))}
          >
            Reject
          </button>
          <button disabled={busy} onClick={() => act(() => api.revalidatePatch(patch.id))}>
            Re-check against workspace
          </button>
        </div>
      )}

      {patch.status === "approved" && (
        <div className="actions">
          <button className="primary" disabled={busy} onClick={() => act(() => api.applyPatch(patch.id))}>
            Apply to workspace
          </button>
          <span className="muted small">Writes the files shown above to the uploaded workspace copy.</span>
        </div>
      )}

      {audit.length > 0 && (
        <details>
          <summary>Audit trail ({audit.length})</summary>
          <ul className="audit">
            {audit.map((a) => (
              <li key={a.id}>
                <span className="mono">{a.created_at.replace("T", " ").slice(0, 19)}</span> {a.action} →{" "}
                <strong>{a.result}</strong> by {a.actor}
                {a.comment && <> — “{a.comment}”</>}
                {a.detail && <span className="muted"> ({a.detail})</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
