import { parseUnifiedDiff } from "./diff";

const DIFF = [
  "--- a/calc/ops.py",
  "+++ b/calc/ops.py",
  "@@ -1,2 +1,2 @@",
  " def add(a, b):",
  "-    return a - b",
  "+    return a + b",
  "--- /dev/null",
  "+++ b/tests/test_add.py",
  "@@ -0,0 +1,2 @@",
  "+def test_add():",
  "+    assert True",
  "\\ No newline at end of file",
  "",
].join("\n");

describe("parseUnifiedDiff", () => {
  it("splits files, hunks and typed lines with line numbers", () => {
    const files = parseUnifiedDiff(DIFF);

    expect(files.map((f) => [f.oldPath, f.newPath])).toEqual([
      ["calc/ops.py", "calc/ops.py"],
      [null, "tests/test_add.py"],
    ]);
    const lines = files[0].hunks[0].lines;
    expect(lines.map((l) => [l.kind, l.oldNumber, l.newNumber])).toEqual([
      ["context", 1, 1],
      ["remove", 2, null],
      ["add", null, 2],
    ]);
    expect(lines[2].text).toBe("    return a + b");
    expect(files[1].hunks[0].lines.at(-1)).toMatchObject({ kind: "note", text: "No newline at end of file" });
  });

  it("does not mistake removed lines starting with dashes for file headers", () => {
    const diff = [
      "--- a/notes.md",
      "+++ b/notes.md",
      "@@ -1,2 +1,2 @@",
      "--- old heading",
      "+++ new heading",
      "",
    ].join("\n");

    const [file] = parseUnifiedDiff(diff);

    expect(file.hunks[0].lines.map((l) => [l.kind, l.text])).toEqual([
      ["remove", "-- old heading"],
      ["add", "++ new heading"],
    ]);
  });

  it("returns nothing for an empty diff", () => {
    expect(parseUnifiedDiff("")).toEqual([]);
  });
});
