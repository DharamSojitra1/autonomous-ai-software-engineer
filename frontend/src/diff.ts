// Minimal unified-diff parser for display. The server's diff is authoritative;
// this only splits it into files, hunks, and typed lines with line numbers.

export type DiffLineKind = "context" | "add" | "remove" | "note";

export interface DiffLine {
  kind: DiffLineKind;
  text: string;
  oldNumber: number | null;
  newNumber: number | null;
}

export interface DiffHunk {
  header: string;
  lines: DiffLine[];
}

export interface DiffFile {
  oldPath: string | null; // null for a created file
  newPath: string;
  hunks: DiffHunk[];
}

const HUNK = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/;

function stripPrefix(path: string): string | null {
  if (path === "/dev/null") return null;
  return path.replace(/^[ab]\//, "");
}

export function parseUnifiedDiff(diff: string): DiffFile[] {
  const files: DiffFile[] = [];
  let file: DiffFile | null = null;
  let hunk: DiffHunk | null = null;
  let oldLine = 0;
  let newLine = 0;

  const lines = diff.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    // The server always writes "--- a/<path>" or "--- /dev/null" followed by "+++ b/<path>",
    // which keeps a removed line that happens to start with "-- " from looking like a header.
    if (
      (line.startsWith("--- a/") || line === "--- /dev/null") &&
      lines[i + 1]?.startsWith("+++ b/")
    ) {
      file = {
        oldPath: stripPrefix(line.slice(4).trim()),
        newPath: stripPrefix(lines[i + 1].slice(4).trim()) ?? "",
        hunks: [],
      };
      files.push(file);
      hunk = null;
      i++;
      continue;
    }
    if (!file) continue;

    const match = HUNK.exec(line);
    if (match) {
      oldLine = Number(match[1]);
      newLine = Number(match[2]);
      hunk = { header: line, lines: [] };
      file.hunks.push(hunk);
      continue;
    }
    if (!hunk) continue;

    if (line.startsWith("+")) {
      hunk.lines.push({ kind: "add", text: line.slice(1), oldNumber: null, newNumber: newLine++ });
    } else if (line.startsWith("-")) {
      hunk.lines.push({ kind: "remove", text: line.slice(1), oldNumber: oldLine++, newNumber: null });
    } else if (line.startsWith(" ")) {
      hunk.lines.push({ kind: "context", text: line.slice(1), oldNumber: oldLine++, newNumber: newLine++ });
    } else if (line.startsWith("\\")) {
      hunk.lines.push({ kind: "note", text: line.slice(2), oldNumber: null, newNumber: null });
    }
  }
  return files;
}
