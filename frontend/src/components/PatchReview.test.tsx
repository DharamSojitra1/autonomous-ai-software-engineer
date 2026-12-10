import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

import { ApiError, type Api } from "../api";
import type { Patch, PatchTestRun } from "../types";
import { describeEvent, eventKind } from "./EventLog";
import { PatchReview } from "./PatchReview";

const HASH = "a".repeat(64);
const DIFF = "--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-return a - b\n+return a + b\n";

function makePatch(overrides: Partial<Patch> = {}): Patch {
  return {
    id: "p1",
    run_id: "r1",
    workspace_id: "w1",
    status: "validated",
    summary: "Use + in add().",
    validation: {
      ok: true,
      errors: [],
      warnings: ["The patch does not add or change a test."],
      files: [{ path: "app.py", change: "modified", additions: 1, deletions: 1, is_test: false }],
    },
    diff_sha256: HASH,
    created_at: "2026-12-10T10:00:00Z",
    updated_at: "2026-12-10T10:00:00Z",
    ...overrides,
  };
}

function fakeApi(overrides: Partial<Api> = {}): Api {
  return {
    getPatchDiff: vi.fn().mockResolvedValue({ patch_id: "p1", status: "validated", diff_sha256: HASH, diff: DIFF, redactions: 0 }),
    getAudit: vi.fn().mockResolvedValue([]),
    listPatchTests: vi.fn().mockResolvedValue([]),
    downloadUrl: (id: string) => `/api/v1/patches/${id}/download`,
    runPatchTests: vi.fn().mockResolvedValue([]),
    decidePatch: vi.fn().mockImplementation(async (_id, decision) =>
      makePatch({ status: decision === "approve" ? "approved" : "rejected" }),
    ),
    applyPatch: vi.fn().mockResolvedValue(makePatch({ status: "applied" })),
    revalidatePatch: vi.fn().mockResolvedValue(makePatch()),
    ...overrides,
  } as unknown as Api;
}

describe("PatchReview", () => {
  it("shows the patch as proposed and not applied, with diff, files and warnings", async () => {
    render(<PatchReview patch={makePatch()} api={fakeApi()} />);

    expect(screen.getByRole("status")).toHaveTextContent("PROPOSED — NOT APPLIED");
    expect(await screen.findByText("return a + b")).toBeInTheDocument();
    expect(screen.getByText(/does not add or change a test/)).toBeInTheDocument();
    expect(screen.getByText("modified").closest("tr")).toHaveTextContent("app.py");
    expect(screen.queryByText("Apply to workspace")).not.toBeInTheDocument();
  });

  it("approves with the hash of the diff that was displayed, then applies", async () => {
    const user = userEvent.setup();
    const api = fakeApi();
    const onChange = vi.fn();
    render(<PatchReview patch={makePatch()} api={api} onChange={onChange} />);
    await screen.findByText("return a + b");

    await user.type(screen.getByLabelText("Review comment"), "Looks right");
    await user.click(screen.getByText("Approve this diff"));

    expect(api.decidePatch).toHaveBeenCalledWith("p1", "approve", HASH, "Looks right");
    expect(screen.getByRole("status")).toHaveTextContent("APPROVED — NOT APPLIED YET");

    await user.click(screen.getByText("Apply to workspace"));

    expect(api.applyPatch).toHaveBeenCalledWith("p1");
    expect(screen.getByRole("status")).toHaveTextContent("APPLIED");
    expect(onChange).toHaveBeenLastCalledWith(expect.objectContaining({ status: "applied" }));
  });

  it("cannot approve before the diff has loaded", () => {
    const api = fakeApi({ getPatchDiff: vi.fn().mockReturnValue(new Promise(() => undefined)) });
    render(<PatchReview patch={makePatch()} api={api} />);

    expect(screen.getByText("Approve this diff")).toBeDisabled();
  });

  it("shows server refusals and reloads the patch state", async () => {
    const user = userEvent.setup();
    const api = fakeApi({
      decidePatch: vi.fn().mockRejectedValue(new ApiError("The workspace changed; this patch is stale.", 409)),
      revalidatePatch: vi.fn().mockResolvedValue(makePatch({ status: "stale" })),
    });
    render(<PatchReview patch={makePatch()} api={api} />);
    await screen.findByText("return a + b");

    await user.click(screen.getByText("Approve this diff"));

    expect(await screen.findByRole("alert")).toHaveTextContent("stale");
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("STALE"));
    expect(screen.queryByText("Approve this diff")).not.toBeInTheDocument();
  });

  it("shows validation errors for an invalid patch and offers no actions", () => {
    const api = fakeApi();
    render(
      <PatchReview
        patch={makePatch({
          status: "invalid",
          validation: { ok: false, errors: ["Edit 1 (../x): Invalid repository path."], warnings: [], files: [] },
        })}
        api={api}
      />,
    );

    expect(screen.getByRole("status")).toHaveTextContent("INVALID");
    expect(screen.getByText(/Invalid repository path/)).toBeInTheDocument();
    expect(screen.queryByText("Approve this diff")).not.toBeInTheDocument();
    expect(api.getPatchDiff).not.toHaveBeenCalled();
  });
});

describe("describeEvent", () => {
  it("summarises patch events", () => {
    expect(
      describeEvent({ type: "patch_validated", data: { ok: false, attempt: 1, errors: ["old_text was not found"] } }),
    ).toBe("Patch rejected (attempt 1): old_text was not found");
    expect(describeEvent({ type: "tool_call", data: { name: "read_file", args: { path: "a.py" } } })).toBe(
      'read_file({"path":"a.py"})',
    );
  });

  it("labels each line with a tag and tone, not color alone", () => {
    expect(eventKind({ type: "tool_result", data: { ok: false } })).toMatchObject({ tone: "bad", tag: "fail" });
    expect(eventKind({ type: "tool_result", data: { ok: true } })).toMatchObject({ tone: "ok", tag: "ok" });
    expect(eventKind({ type: "error", data: {} })).toMatchObject({ tone: "bad", tag: "error" });
    expect(eventKind({ type: "something_new", data: {} })).toMatchObject({ tone: "muted" });
  });
});


function testRun(overrides: Partial<PatchTestRun>): PatchTestRun {
  return {
    id: 1,
    patch_id: "p1",
    phase: "before",
    diff_sha256: HASH,
    ran: true,
    outcome: "failed",
    result: {
      counts: { total: 1, passed: 0, failed: 1, errors: 0, skipped: 0 },
      failures: [{ test: "tests.test_app::test_add", kind: "failed", message: "assert -1 == 3" }],
      note: null,
    },
    output: "1 failed",
    output_truncated: false,
    reason: null,
    seconds: 1.2,
    created_at: "2026-12-10T10:00:00Z",
    ...overrides,
  };
}

describe("PatchReview tests section", () => {
  it("shows before and after results for the current diff", async () => {
    const api = fakeApi({
      listPatchTests: vi.fn().mockResolvedValue([
        testRun({ id: 1, phase: "before" }),
        testRun({
          id: 2,
          phase: "after",
          outcome: "passed",
          result: { counts: { total: 2, passed: 2, failed: 0, errors: 0, skipped: 0 }, failures: [], note: null },
        }),
        // A run for an older diff is ignored.
        testRun({ id: 3, phase: "after", outcome: "failed", diff_sha256: "b".repeat(64) }),
      ]),
    });
    render(<PatchReview patch={makePatch()} api={api} />);

    expect(await screen.findByTestId("tests-after")).toHaveTextContent("passed");
    expect(screen.getByTestId("tests-before")).toHaveTextContent("failed");
    expect(screen.getByText(/assert -1 == 3/)).toBeInTheDocument();
  });

  it("says why tests were not run", async () => {
    const reason = "Docker is not installed, so tests were not run.";
    const api = fakeApi({
      listPatchTests: vi.fn().mockResolvedValue([
        testRun({ phase: "before", ran: false, outcome: null, result: null, output: "", reason }),
        testRun({ id: 2, phase: "after", ran: false, outcome: null, result: null, output: "", reason }),
      ]),
    });
    render(<PatchReview patch={makePatch()} api={api} />);

    expect(await screen.findAllByText(new RegExp(reason))).toHaveLength(2);
  });

  it("re-runs tests on request and shows refusals", async () => {
    const user = userEvent.setup();
    const api = fakeApi({
      runPatchTests: vi.fn().mockRejectedValue(new ApiError("Another sandbox test run is in progress.", 409)),
    });
    render(<PatchReview patch={makePatch()} api={api} />);

    await user.click(await screen.findByText("Run tests in sandbox"));

    expect(api.runPatchTests).toHaveBeenCalledWith("p1");
    expect(await screen.findByRole("alert")).toHaveTextContent("in progress");
    await waitFor(() => expect(api.listPatchTests).toHaveBeenCalledTimes(2));
  });
});


describe("PatchReview download", () => {
  it("offers the .patch file with apply instructions", async () => {
    render(<PatchReview patch={makePatch()} api={fakeApi()} />);

    const link = await screen.findByRole("link", { name: "Download .patch" });
    expect(link).toHaveAttribute("href", "/api/v1/patches/p1/download");
    expect(link).toHaveAttribute("download");
    expect(screen.getByText("git apply patch-p1.patch")).toBeInTheDocument();
    expect(screen.getByText(/not approved yet/)).toBeInTheDocument();
  });

  it("warns that the file is not redacted when the view hides secrets", async () => {
    const api = fakeApi({
      getPatchDiff: vi.fn().mockResolvedValue({ patch_id: "p1", status: "approved", diff_sha256: HASH, diff: DIFF, redactions: 1 }),
    });
    render(<PatchReview patch={makePatch({ status: "approved" })} api={api} />);

    expect(await screen.findByText(/including the values hidden in this view/)).toBeInTheDocument();
    expect(screen.queryByText(/not approved yet/)).not.toBeInTheDocument();
  });

  it("is not offered for rejected or stale patches", async () => {
    render(<PatchReview patch={makePatch({ status: "rejected" })} api={fakeApi()} />);

    await screen.findByText("return a + b");
    expect(screen.queryByText("Download .patch")).not.toBeInTheDocument();
  });
});
