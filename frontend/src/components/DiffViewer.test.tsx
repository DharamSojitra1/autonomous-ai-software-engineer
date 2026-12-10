import { render, screen } from "@testing-library/react";

import { DiffViewer } from "./DiffViewer";

describe("DiffViewer", () => {
  it("renders added and removed lines per file", () => {
    render(
      <DiffViewer
        diff={"--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-old = 1\n+new = 2\n"}
      />,
    );

    expect(screen.getByLabelText("Diff for x.py")).toBeInTheDocument();
    expect(screen.getByText("old = 1").closest("tr")).toHaveClass("diff-remove");
    expect(screen.getByText("new = 2").closest("tr")).toHaveClass("diff-add");
  });

  it("renders repository text as text, never as HTML", () => {
    const hostile = '<img src=x onerror="alert(1)"><script>alert(2)</script>';
    const { container } = render(
      <DiffViewer diff={`--- /dev/null\n+++ b/evil.html\n@@ -0,0 +1 @@\n+${hostile}\n`} />,
    );

    expect(screen.getByText(hostile)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByText("new file")).toBeInTheDocument();
  });

  it("handles an empty diff", () => {
    render(<DiffViewer diff="" />);
    expect(screen.getByText("No changes to display.")).toBeInTheDocument();
  });
});
