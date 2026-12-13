import { useState, type FormEvent } from "react";

import { Icon } from "./Icon";

interface Props {
  /** Resolves when signed in; throws an Error with a message to show when it fails. */
  onSubmit: (key: string) => Promise<void>;
}

export function Login({ onSubmit }: Props) {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!key.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      await onSubmit(key.trim());
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="login" id="content">
      <form className="login-card" onSubmit={submit} aria-labelledby="login-title">
        <span className="brand-mark">
          <Icon name="logo" size={18} />
        </span>
        <h1 id="login-title">Sign in</h1>
        <p className="login-help">This server requires an access key. Ask the person who runs it for yours.</p>
        <label className="field-label" htmlFor="access-key">
          Access key
        </label>
        <input
          id="access-key"
          className="login-input"
          type="password"
          autoComplete="current-password"
          autoFocus
          value={key}
          onChange={(e) => setKey(e.target.value)}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? "login-error" : undefined}
        />
        {error && (
          <p id="login-error" className="error field-error" role="alert">
            {error}
          </p>
        )}
        <button className="btn btn-primary btn-block" type="submit" disabled={busy || !key.trim()}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </main>
  );
}
