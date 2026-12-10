import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

import type { Patch, Run, RunEvent } from "../types";
import { Composer, EXAMPLES } from "./Composer";
import { defaultTab, runPhases } from "./RunView";

function makeRun(overrides: Partial<Run> = {}): Run {
  return {
    id: "r1",
    workspace_id: "w1",
    task: "Fix login",
    mode: "fix",
    status: "running",
    model: null,
    created_at: "2026-12-10T10:00:00",
    updated_at: "2026-12-10T10:00:00",
    report: null,
    error: null,
    stats: null,
    ...overrides,
  };
}

const ev = (...types: string[]): RunEvent[] => types.map((type) => ({ type, data: {} }));
const patch = (status: Patch["status"]) => ({ id: "p1", status }) as Patch;
const states = (phases: { state: string }[]) => phases.map((p) => p.state);

describe("runPhases", () => {
  it("tracks a fix run as it progresses", () => {
    expect(states(runPhases(makeRun(), ev("run_started"), []))).toEqual(["current", "upcoming", "upcoming", "upcoming"]);
    expect(states(runPhases(makeRun(), ev("report", "propose_started"), []))).toEqual([
      "done",
      "current",
      "upcoming",
      "upcoming",
    ]);
    expect(
      states(runPhases(makeRun(), ev("report", "propose_started", "patch_proposed", "tests_started"), [])),
    ).toEqual(["done", "done", "current", "upcoming"]);
  });

  it("puts a finished run with a proposed patch in review, and marks it done once decided", () => {
    const all = ev("report", "propose_started", "patch_proposed", "tests_started", "tests_finished");
    const done = makeRun({ status: "completed" });
    expect(states(runPhases(done, all, [patch("validated")]))).toEqual(["done", "done", "done", "current"]);
    expect(states(runPhases(done, all, [patch("applied")]))).toEqual(["done", "done", "done", "done"]);
  });

  it("marks skipped tests and the failed phase", () => {
    const noTests = runPhases(makeRun({ status: "completed" }), ev("report", "propose_started", "patch_proposed"), [
      patch("validated"),
    ]);
    expect(states(noTests)[2]).toBe("skipped");
    const failed = runPhases(makeRun({ status: "failed" }), ev("report", "propose_started"), []);
    expect(states(failed)).toEqual(["done", "failed", "upcoming", "upcoming"]);
  });

  it("has two phases in investigate mode", () => {
    expect(runPhases(makeRun({ mode: "investigate", status: "completed" }), ev("report"), []).map((p) => p.label)).toEqual([
      "Investigate",
      "Report",
    ]);
  });
});

describe("defaultTab", () => {
  it("opens the most useful tab", () => {
    expect(defaultTab(makeRun(), [])).toBe("activity");
    expect(defaultTab(makeRun({ status: "completed" }), [patch("validated")])).toBe("patch");
    expect(defaultTab(makeRun({ status: "completed" }), [])).toBe("report");
    expect(defaultTab(makeRun({ status: "completed", mode: "investigate" }), [])).toBe("report");
  });
});

describe("Composer", () => {
  function setup(overrides: Partial<Parameters<typeof Composer>[0]> = {}) {
    const props = {
      workspaceId: "w1",
      repoName: "repo.zip",
      uploading: false,
      uploadError: null,
      onFile: vi.fn(),
      onChangeRepo: vi.fn(),
      task: "",
      onTask: vi.fn(),
      mode: "fix" as const,
      onMode: vi.fn(),
      starting: false,
      startError: null,
      onStart: vi.fn(),
      ...overrides,
    };
    render(<Composer {...props} />);
    return props;
  }

  it("needs a repository and a task before starting", () => {
    setup({ workspaceId: null, repoName: null, task: "Fix it" });
    expect(screen.getByRole("button", { name: /Start run/ })).toBeDisabled();
    expect(screen.getByLabelText("Repository ZIP")).toBeInTheDocument();
  });

  it("starts with Ctrl+Enter and fills examples", async () => {
    const user = userEvent.setup();
    const props = setup({ task: "Fix it" });
    expect(screen.getByRole("button", { name: /Start run/ })).toBeEnabled();
    await user.click(screen.getByLabelText("Task"));
    await user.keyboard("{Control>}{Enter}{/Control}");
    expect(props.onStart).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: EXAMPLES[1] }));
    expect(props.onTask).toHaveBeenCalledWith(EXAMPLES[1]);
  });

  it("switches mode with the segmented control", async () => {
    const user = userEvent.setup();
    const props = setup();
    expect(screen.getByRole("radio", { name: /Investigate \+ fix/ })).toHaveAttribute("aria-checked", "true");
    await user.click(screen.getByRole("radio", { name: /^Investigate$/ }));
    expect(props.onMode).toHaveBeenCalledWith("investigate");
  });
});
