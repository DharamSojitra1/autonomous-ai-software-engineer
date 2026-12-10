import { statusAfterEvent } from "./App";

describe("statusAfterEvent", () => {
  it("moves a queued run to running when it starts", () => {
    expect(statusAfterEvent("queued", { type: "run_started", data: {} })).toBe("running");
  });

  it("takes the final status from run_finished", () => {
    expect(statusAfterEvent("running", { type: "run_finished", data: { status: "failed" } })).toBe("failed");
    expect(statusAfterEvent("running", { type: "run_finished", data: { status: "cancelled" } })).toBe("cancelled");
  });

  it("ignores other events and unexpected values", () => {
    expect(statusAfterEvent("running", { type: "tool_call", data: {} })).toBe("running");
    expect(statusAfterEvent("running", { type: "run_finished", data: { status: "<b>x</b>" } })).toBe("running");
  });

  it("never moves a finished run backwards", () => {
    expect(statusAfterEvent("completed", { type: "run_started", data: {} })).toBe("completed");
  });
});
