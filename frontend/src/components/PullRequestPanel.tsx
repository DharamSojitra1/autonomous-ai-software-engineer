import { useEffect, useState } from "react";

import type { Api } from "../api";
import type { PullRequestPreview, PullRequestRecord } from "../types";
import { Icon } from "./Icon";

interface Props {
  patchId: string;
  diffSha256: string;
  api: Api;
  onCreated?: () => void;
}

/** Only link to https URLs, so a malformed server value can never become a javascript: link. */
function safeLink(url: string) {
  return url.startsWith("https://") ? url : null;
}

/**
 * Optional GitHub step for an approved patch: preview exactly what would be created (read-only),
 * then create a DRAFT pull request after typing owner/repo. Nothing here merges anything.
 * Hidden entirely unless the server has a GitHub token.
 */
export function PullRequestPanel({ patchId, diffSha256, api, onCreated }: Props) {
  const [configured, setConfigured] = useState(false);
  const [owner, setOwner] = useState("");
  const [repo, setRepo] = useState("");
  const [base, setBase] = useState("main");
  const [preview, setPreview] = useState<PullRequestPreview | null>(null);
  const [confirm, setConfirm] = useState("");
  const [created, setCreated] = useState<PullRequestRecord[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    Promise.resolve()
      .then(() => api.githubStatus())
      .then((status) => live && setConfigured(Boolean(status?.configured)))
      .catch(() => live && setConfigured(false));
    Promise.resolve()
      .then(() => api.listPullRequests(patchId))
      .then((list) => live && setCreated(Array.isArray(list) ? list : []))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [api, patchId]);

  if (!configured) return null;

  const target = { owner: owner.trim(), repo: repo.trim(), base_branch: base.trim() };
  const ready = target.owner && target.repo && target.base_branch;
  const slug = `${target.owner}/${target.repo}`;
  const confirmed = confirm.trim().toLowerCase() === slug.toLowerCase();

  function edit(setter: (value: string) => void) {
    return (value: string) => {
      setter(value);
      setPreview(null); // a preview only describes the target it was made for
      setConfirm("");
    };
  }

  async function runPreview() {
    setBusy(true);
    setError(null);
    try {
      setPreview(await api.previewPullRequest(patchId, target));
    } catch (e) {
      setPreview(null);
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function create() {
    setBusy(true);
    setError(null);
    try {
      const record = await api.createPullRequest(patchId, target, confirm.trim(), diffSha256);
      setCreated((list) => [...list, record]);
      setPreview(null);
      setConfirm("");
      onCreated?.();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="side-card pr-panel" aria-label="GitHub pull request">
      <h2 className="subhead">
        <Icon name="diff" size={15} /> Pull request
      </h2>

      {created.length > 0 && (
        <ul className="pr-created" aria-label="Created pull requests">
          {created.map((p) => (
            <li key={p.id}>
              {safeLink(p.url) ? (
                <a href={safeLink(p.url)!} target="_blank" rel="noreferrer noopener">
                  {p.owner}/{p.repo}#{p.number}
                </a>
              ) : (
                <span>
                  {p.owner}/{p.repo}#{p.number}
                </span>
              )}{" "}
              <span className="badge">{p.draft ? "draft" : "open"}</span>
            </li>
          ))}
        </ul>
      )}

      <p className="hint">
        Creates a new branch and a <strong>draft</strong> pull request from this approved diff. It never merges and
        never touches the base branch.
      </p>

      <div className="pr-form">
        <label className="field-label" htmlFor={`pr-owner-${patchId}`}>
          Owner
        </label>
        <input id={`pr-owner-${patchId}`} className="login-input" value={owner} onChange={(e) => edit(setOwner)(e.target.value)} />
        <label className="field-label" htmlFor={`pr-repo-${patchId}`}>
          Repository
        </label>
        <input id={`pr-repo-${patchId}`} className="login-input" value={repo} onChange={(e) => edit(setRepo)(e.target.value)} />
        <label className="field-label" htmlFor={`pr-base-${patchId}`}>
          Base branch
        </label>
        <input id={`pr-base-${patchId}`} className="login-input" value={base} onChange={(e) => edit(setBase)(e.target.value)} />
        <button className="btn btn-block" disabled={busy || !ready} onClick={runPreview}>
          {busy && !preview ? "Checking…" : "Preview pull request"}
        </button>
      </div>

      {preview && (
        <div className="pr-preview" aria-label="Pull request preview">
          <p>
            <strong>{preview.title}</strong>
          </p>
          <p className="hint">
            Branch <code className="mono">{preview.branch}</code> from <code className="mono">{preview.base_branch}</code>
          </p>
          <ul className="pr-files">
            {preview.files.map((f) => (
              <li key={f.path}>
                <span className="mono">{f.path}</span> <span className="muted">{f.change}</span>
              </li>
            ))}
          </ul>
          {preview.diff_matches ? (
            <p className="ok-text" role="status">
              <Icon name="check" size={14} /> Identical to the diff you approved.
            </p>
          ) : null}
          {preview.errors.length > 0 && (
            <ul className="errors" aria-label="Pull request problems">
              {preview.errors.map((e) => (
                <li key={e}>
                  <Icon name="x" size={14} /> {e}
                </li>
              ))}
            </ul>
          )}
          {preview.ok && (
            <>
              <label className="field-label" htmlFor={`pr-confirm-${patchId}`}>
                Type <span className="mono">{slug}</span> to confirm
              </label>
              <input
                id={`pr-confirm-${patchId}`}
                className="login-input"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                autoComplete="off"
              />
              <button className="btn btn-primary btn-block" disabled={busy || !confirmed} onClick={create}>
                {busy ? "Creating…" : "Create draft pull request"}
              </button>
            </>
          )}
        </div>
      )}

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}
