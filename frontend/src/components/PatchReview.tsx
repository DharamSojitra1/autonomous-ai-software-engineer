import { useCallback, useEffect, useRef, useState } from "react";

import { api as defaultApi, type Api } from "../api";
import { gsap, useGSAP, whenMotionAllowed } from "../motion";
import type { AuditEntry, Patch, PatchDiff, PatchTestRun } from "../types";
import { DiffViewer } from "./DiffViewer";
import { Icon, type IconName } from "./Icon";
import { PullRequestPanel } from "./PullRequestPanel";
import { TestResults } from "./TestResults";

interface Props {
  patch: Patch;
  api?: Api;
  onChange?: (patch: Patch) => void;
}

const DOWNLOADABLE = new Set<Patch["status"]>(["validated", "approved", "applied"]);

const BANNERS: Record<Patch["status"], { text: string; tone: string; icon: IconName }> = {
  validated: { text: "PROPOSED — NOT APPLIED. Review the diff before approving.", tone: "warn", icon: "alert" },
  approved: {
    text: "APPROVED — NOT APPLIED YET. Applying writes these changes to the workspace.",
    tone: "warn",
    icon: "alert",
  },
  applied: { text: "APPLIED to the workspace files.", tone: "ok", icon: "check" },
  rejected: { text: "REJECTED — this patch will not be applied.", tone: "muted", icon: "x" },
  stale: {
    text: "STALE — the files changed since this patch was proposed. It cannot be applied.",
    tone: "bad",
    icon: "alert",
  },
  invalid: { text: "INVALID — the agent did not produce a patch that passed validation.", tone: "bad", icon: "x" },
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
  const root = useRef<HTMLDivElement>(null);

  // Each status change (approve, apply, stale…) re-announces the banner with a small scale-in.
  useGSAP(
    () =>
      whenMotionAllowed(() => {
        gsap.from(".banner", { scale: 0.98, autoAlpha: 0, duration: 0.3, clearProps: "opacity,visibility,transform" });
      }),
    { dependencies: [patch.status], scope: root, revertOnUpdate: true },
  );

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
    <div className="patch" data-testid="patch-review" ref={root}>
      <div className={`banner banner-${banner.tone}`} role="status">
        <Icon name={banner.icon} size={18} />
        <span>{banner.text}</span>
      </div>

      <div className="patch-layout">
        <div className="patch-main">
          <p className="patch-summary">{patch.summary}</p>

          {patch.validation.errors.length > 0 && (
            <ul className="errors" aria-label="Validation errors">
              {patch.validation.errors.map((e) => (
                <li key={e}>
                  <Icon name="x" size={14} /> {e}
                </li>
              ))}
            </ul>
          )}
          {patch.validation.warnings.length > 0 && (
            <ul className="warnings" aria-label="Warnings">
              {patch.validation.warnings.map((w) => (
                <li key={w}>
                  <Icon name="alert" size={14} /> {w}
                </li>
              ))}
            </ul>
          )}

          {patch.validation.files.length > 0 && (
            <table className="file-list">
              <caption className="sr-only">Changed files</caption>
              <tbody>
                {patch.validation.files.map((f) => (
                  <tr key={f.path}>
                    <td className="mono">{f.path}</td>
                    <td className="muted">{f.change}</td>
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
              <p className="hint">
                diff sha256 <span className="mono">{diff.diff_sha256.slice(0, 16)}…</span>
                {diff.redactions > 0 && ` · ${diff.redactions} likely secret(s) hidden in this view`}
              </p>
            </>
          )}
        </div>

        <aside className="patch-side" aria-label="Verification">
          {patch.status !== "invalid" && (
            <section className="side-card tests-section">
              <h2 className="subhead">
                <Icon name="flask" size={15} /> Tests
              </h2>
              <TestResults runs={tests} diffSha256={patch.diff_sha256} />
              {(patch.status === "validated" || patch.status === "approved") && (
                <button className="btn btn-block" disabled={testing || busy} onClick={runTests}>
                  {testing ? <span className="spinner spinner-sm" aria-hidden="true" /> : <Icon name="refresh" size={14} />}
                  {testing ? "Running tests…" : "Run tests in sandbox"}
                </button>
              )}
            </section>
          )}

          {diff && DOWNLOADABLE.has(patch.status) && (
            <section className="side-card download">
              <h2 className="subhead">
                <Icon name="download" size={15} /> Use in your repository
              </h2>
              <a
                className="btn btn-block"
                href={api.downloadUrl(patch.id)}
                download
                onClick={() => window.setTimeout(refreshAudit, 1000)}
              >
                <Icon name="download" size={14} />
                Download .patch
              </a>
              <p className="hint">
                From your repository&apos;s root folder:{" "}
                <code className="mono">git apply patch-{patch.id.slice(0, 8)}.patch</code>. The file&apos;s SHA-256
                equals the diff hash.
                {patch.status === "validated" && " This patch is not approved yet — review it before applying."}
                {diff.redactions > 0 && " The file contains the exact code, including the values hidden in this view."}
              </p>
            </section>
          )}

          {(patch.status === "approved" || patch.status === "applied") && (
            <PullRequestPanel patchId={patch.id} diffSha256={patch.diff_sha256} api={api} onCreated={refreshAudit} />
          )}

          {audit.length > 0 && (
            <section className="side-card">
              <h2 className="subhead">
                <Icon name="history" size={15} /> Audit trail
              </h2>
              <ol className="audit">
                {audit.map((a) => (
                  <li key={a.id}>
                    <span className="audit-action">
                      {a.action} → <strong>{a.result}</strong>
                    </span>
                    <span className="audit-meta mono">
                      {a.created_at.replace("T", " ").slice(5, 19)} · {a.actor}
                    </span>
                    {a.comment && <span className="audit-comment">“{a.comment}”</span>}
                    {a.detail && <span className="muted small">{a.detail}</span>}
                  </li>
                ))}
              </ol>
            </section>
          )}
        </aside>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {patch.status === "validated" && (
        <div className="review-bar">
          <input
            className="review-comment"
            aria-label="Review comment"
            placeholder="Optional review comment"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
          <div className="review-buttons">
            <button
              className="btn btn-ghost"
              disabled={busy}
              onClick={() => act(() => api.revalidatePatch(patch.id))}
            >
              Re-check against workspace
            </button>
            <button
              className="btn btn-danger"
              disabled={busy || !reviewedHash}
              onClick={() => act(() => api.decidePatch(patch.id, "reject", reviewedHash!, comment))}
            >
              Reject
            </button>
            <button
              className="btn btn-primary"
              disabled={busy || !reviewedHash}
              onClick={() => act(() => api.decidePatch(patch.id, "approve", reviewedHash!, comment))}
            >
              <Icon name="check" size={14} />
              Approve this diff
            </button>
          </div>
        </div>
      )}

      {patch.status === "approved" && (
        <div className="review-bar review-bar-warn">
          <span className="review-bar-text">
            <Icon name="alert" size={15} /> Writes the files shown above to the uploaded workspace copy.
          </span>
          <div className="review-buttons">
            <button className="btn btn-primary" disabled={busy} onClick={() => act(() => api.applyPatch(patch.id))}>
              Apply to workspace
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
