import { useMemo } from "react";

import { parseUnifiedDiff } from "../diff";

interface Props {
  diff: string;
}

const SIGN = { add: "+", remove: "-", context: " ", note: "\\" } as const;

/** Read-only diff display. All text is rendered as React text nodes (never HTML). */
export function DiffViewer({ diff }: Props) {
  const files = useMemo(() => parseUnifiedDiff(diff), [diff]);

  if (files.length === 0) {
    return <p className="muted">No changes to display.</p>;
  }

  return (
    <div className="diff" data-testid="diff-viewer">
      {files.map((file) => (
        <section key={file.newPath} className="diff-file" aria-label={`Diff for ${file.newPath}`}>
          <header className="diff-file-header">
            <span className="mono">{file.newPath}</span>
            {file.oldPath === null && <span className="badge badge-new">new file</span>}
          </header>
          <table className="diff-table">
            <tbody>
              {file.hunks.map((hunk, h) => [
                <tr key={`h${h}`} className="diff-hunk">
                  <td colSpan={4} className="mono">
                    {hunk.header}
                  </td>
                </tr>,
                ...hunk.lines.map((line, l) => (
                  <tr key={`h${h}l${l}`} className={`diff-line diff-${line.kind}`}>
                    <td className="diff-num">{line.oldNumber ?? ""}</td>
                    <td className="diff-num">{line.newNumber ?? ""}</td>
                    <td className="diff-sign" aria-hidden="true">
                      {SIGN[line.kind]}
                    </td>
                    <td className="diff-text mono">{line.text}</td>
                  </tr>
                )),
              ])}
            </tbody>
          </table>
        </section>
      ))}
    </div>
  );
}
