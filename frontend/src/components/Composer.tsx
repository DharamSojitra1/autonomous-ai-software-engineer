import { type DragEvent, type KeyboardEvent, useRef, useState } from "react";

import type { RunMode } from "../types";
import { Icon, type IconName } from "./Icon";

export const EXAMPLES = [
  "Users cannot log in when their email has uppercase letters.",
  "The CSV export drops the last row of the table.",
  "Explain how request authentication works and where it could be bypassed.",
];

const STEPS: { icon: IconName; title: string; text: string }[] = [
  { icon: "search", title: "Investigate", text: "Reads and searches your code with read-only tools, citing files and lines." },
  { icon: "diff", title: "Propose", text: "Drafts a validated patch. Nothing is written to your files." },
  { icon: "flask", title: "Verify", text: "Runs your tests before and after the patch in a network-less sandbox." },
  { icon: "check", title: "Approve", text: "You review the exact diff. Only an approved patch can be applied." },
];

interface Props {
  workspaceId: string | null;
  repoName: string | null;
  uploading: boolean;
  uploadError: string | null;
  onFile: (file: File) => void;
  onChangeRepo: () => void;
  task: string;
  onTask: (task: string) => void;
  mode: RunMode;
  onMode: (mode: RunMode) => void;
  starting: boolean;
  startError: string | null;
  onStart: () => void;
}

export function Composer(props: Props) {
  const { workspaceId, repoName, uploading, uploadError, onFile, task, onTask, mode, onMode, starting, onStart } = props;
  const [dragging, setDragging] = useState(false);
  const taskRef = useRef<HTMLTextAreaElement>(null);
  const canStart = Boolean(workspaceId) && task.trim().length > 0 && !starting;

  function drop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) onFile(file);
  }

  function keyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && canStart) {
      e.preventDefault();
      onStart();
    }
  }

  return (
    <div className="home">
      <div className="hero">
        <span className="eyebrow">
          <Icon name="shield" size={13} /> Sandboxed · human-approved patches
        </span>
        <h1>What should we fix today?</h1>
        <p className="hero-sub">
          Describe a bug or a question about your code. The agent investigates, proposes a patch, and tests it in
          isolation — you stay in control of every change.
        </p>
      </div>

      <div className={`composer${dragging ? " is-dragging" : ""}`}>
        <div className="composer-repo">
          {workspaceId ? (
            <div className="repo-chip">
              <Icon name="box" size={15} />
              <span className="repo-chip-name">{repoName ?? "Uploaded repository"}</span>
              <span className="repo-chip-ok">
                <Icon name="check" size={13} /> ready
              </span>
              <button className="btn btn-ghost btn-xs" onClick={props.onChangeRepo}>
                Change
              </button>
            </div>
          ) : (
            <label
              className={`dropzone${uploading ? " is-busy" : ""}`}
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={drop}
            >
              {uploading ? <span className="spinner" aria-hidden="true" /> : <Icon name="upload" size={18} />}
              <span>
                {uploading ? (
                  "Uploading and checking the archive…"
                ) : (
                  <>
                    <strong>Drop a repository .zip</strong> or click to choose
                  </>
                )}
              </span>
              <input
                type="file"
                accept=".zip"
                aria-label="Repository ZIP"
                disabled={uploading}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) onFile(file);
                  e.target.value = "";
                }}
              />
            </label>
          )}
          {uploadError && (
            <p className="error field-error" role="alert">
              {uploadError}
            </p>
          )}
        </div>

        <label className="sr-only" htmlFor="task-input">
          Task
        </label>
        <textarea
          id="task-input"
          ref={taskRef}
          className="composer-input"
          placeholder={
            workspaceId ? "Describe the bug or task…" : "Upload a repository first, then describe the bug or task…"
          }
          value={task}
          onChange={(e) => onTask(e.target.value)}
          onKeyDown={keyDown}
          rows={3}
        />

        <div className="composer-foot">
          <div className="segmented" role="radiogroup" aria-label="Mode">
            <button
              role="radio"
              aria-checked={mode === "investigate"}
              className={mode === "investigate" ? "is-on" : ""}
              onClick={() => onMode("investigate")}
            >
              <Icon name="search" size={14} /> Investigate
            </button>
            <button
              role="radio"
              aria-checked={mode === "fix"}
              className={mode === "fix" ? "is-on" : ""}
              onClick={() => onMode("fix")}
            >
              <Icon name="sparkle" size={14} /> Investigate + fix
            </button>
          </div>
          <span className="kbd-hint" aria-hidden="true">
            <kbd>Ctrl</kbd> + <kbd>Enter</kbd>
          </span>
          <button className="btn btn-primary" onClick={onStart} disabled={!canStart}>
            {starting ? <span className="spinner spinner-sm" aria-hidden="true" /> : <Icon name="play" size={14} />}
            Start run
          </button>
        </div>
        {props.startError && (
          <p className="error field-error" role="alert">
            {props.startError}
          </p>
        )}
      </div>

      <p className="privacy-note">
        <Icon name="info" size={13} /> Uploaded code is sent to the configured LLM provider. Use sample or open-source
        repositories only.
      </p>

      <div className="examples">
        <span className="examples-label">Try</span>
        {EXAMPLES.map((ex) => (
          <button
            key={ex}
            className="example"
            onClick={() => {
              onTask(ex);
              taskRef.current?.focus();
            }}
          >
            {ex}
          </button>
        ))}
      </div>

      <ol className="how">
        {STEPS.map((s, i) => (
          <li key={s.title} className="how-step">
            <span className="how-icon">
              <Icon name={s.icon} size={17} />
            </span>
            <span className="how-num mono">0{i + 1}</span>
            <strong>{s.title}</strong>
            <p>{s.text}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}
