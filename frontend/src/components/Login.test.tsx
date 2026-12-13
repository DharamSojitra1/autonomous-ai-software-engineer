import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Login } from "./Login";
import { Sidebar } from "./Sidebar";

describe("Login", () => {
  it("keeps the key hidden and submits it trimmed", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    render(<Login onSubmit={onSubmit} />);

    const input = screen.getByLabelText("Access key");
    expect(input).toHaveAttribute("type", "password");
    await userEvent.type(input, "  my-secret-key-1234  ");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(onSubmit).toHaveBeenCalledWith("my-secret-key-1234");
  });

  it("does not submit an empty key", async () => {
    const onSubmit = vi.fn();
    render(<Login onSubmit={onSubmit} />);

    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Access key"), "   ");

    expect(screen.getByRole("button", { name: "Sign in" })).toBeDisabled();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("shows the server's error as an alert and lets the user retry", async () => {
    const onSubmit = vi.fn().mockRejectedValue(new Error("Invalid key."));
    render(<Login onSubmit={onSubmit} />);

    await userEvent.type(screen.getByLabelText("Access key"), "wrong-key");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid key.");
    expect(screen.getByLabelText("Access key")).toHaveAttribute("aria-invalid", "true");
    await waitFor(() => expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled());
  });
});

describe("Sidebar sign-out", () => {
  const base = {
    workspaceId: null,
    repoName: null,
    history: [],
    activeRunId: null,
    onNewTask: () => {},
    onOpenRun: () => {},
    onChangeRepo: () => {},
  };

  it("shows the signed-in user and signs out", async () => {
    const onSignOut = vi.fn();
    render(<Sidebar {...base} user="alice" onSignOut={onSignOut} />);

    expect(screen.getByText("alice")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Sign out" }));

    expect(onSignOut).toHaveBeenCalledOnce();
  });

  it("shows nothing about users when authentication is off", () => {
    render(<Sidebar {...base} />);

    expect(screen.queryByRole("button", { name: "Sign out" })).not.toBeInTheDocument();
  });
});
