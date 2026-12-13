import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";

import type { Api } from "../api";
import type { PullRequestPreview, PullRequestRecord } from "../types";
import { PullRequestPanel } from "./PullRequestPanel";

const HASH = "a".repeat(64);

const okPreview: PullRequestPreview = {
  owner: "octo",
  repo: "demo",
  base_branch: "main",
  base_sha: "abc",
  branch: "ai-swe/patch-12345678-aaaaaa",
  title: "Fix: Use + in add().",
  body: "body",
  draft: true,
  files: [{ path: "app/main.py", change: "modified", additions: 1, deletions: 1 }],
  diff_matches: true,
  diff_sha256: HASH,
  errors: [],
  ok: true,
};

const record: PullRequestRecord = {
  id: 1,
  patch_id: "p1",
  owner: "octo",
  repo: "demo",
  base_branch: "main",
  branch: okPreview.branch,
  number: 7,
  url: "https://github.com/octo/demo/pull/7",
  draft: true,
  actor: "local-user",
  created_at: "2026-12-13T10:00:00Z",
};

function fakeApi(overrides: Partial<Api> = {}): Api {
  return {
    githubStatus: vi.fn().mockResolvedValue({ configured: true }),
    listPullRequests: vi.fn().mockResolvedValue([]),
    previewPullRequest: vi.fn().mockResolvedValue(okPreview),
    createPullRequest: vi.fn().mockResolvedValue(record),
    ...overrides,
  } as unknown as Api;
}

async function fillTarget() {
  await userEvent.type(await screen.findByLabelText("Owner"), "octo");
  await userEvent.type(screen.getByLabelText("Repository"), "demo");
}

describe("PullRequestPanel", () => {
  it("renders nothing when the server has no GitHub token", async () => {
    const api = fakeApi({ githubStatus: vi.fn().mockResolvedValue({ configured: false }) });
    const { container } = render(<PullRequestPanel patchId="p1" diffSha256={HASH} api={api} />);

    await waitFor(() => expect(api.githubStatus).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("also stays hidden if the status call fails or is missing", async () => {
    const { container } = render(<PullRequestPanel patchId="p1" diffSha256={HASH} api={{} as Api} />);

    await new Promise((r) => setTimeout(r, 20));
    expect(container).toBeEmptyDOMElement();
  });

  it("states that it makes a draft and never merges", async () => {
    render(<PullRequestPanel patchId="p1" diffSha256={HASH} api={fakeApi()} />);

    expect(await screen.findByText(/never merges/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Preview pull request" })).toBeDisabled();
  });

  it("previews first and cannot create until owner/repo is typed", async () => {
    const api = fakeApi();
    render(<PullRequestPanel patchId="p1" diffSha256={HASH} api={api} />);
    await fillTarget();

    await userEvent.click(screen.getByRole("button", { name: "Preview pull request" }));

    expect(api.previewPullRequest).toHaveBeenCalledWith("p1", { owner: "octo", repo: "demo", base_branch: "main" });
    expect(await screen.findByText("Fix: Use + in add().")).toBeInTheDocument();
    expect(screen.getByText("Identical to the diff you approved.")).toBeInTheDocument();
    const create = screen.getByRole("button", { name: "Create draft pull request" });
    expect(create).toBeDisabled();
    expect(api.createPullRequest).not.toHaveBeenCalled();

    await userEvent.type(screen.getByLabelText(/to confirm/), "octo/other");
    expect(create).toBeDisabled();
    await userEvent.clear(screen.getByLabelText(/to confirm/));
    await userEvent.type(screen.getByLabelText(/to confirm/), "Octo/Demo");
    expect(create).toBeEnabled();
  });

  it("creates the pull request with the confirmation and the approved hash, then links to it", async () => {
    const onCreated = vi.fn();
    const api = fakeApi();
    render(<PullRequestPanel patchId="p1" diffSha256={HASH} api={api} onCreated={onCreated} />);
    await fillTarget();
    await userEvent.click(screen.getByRole("button", { name: "Preview pull request" }));
    await userEvent.type(await screen.findByLabelText(/to confirm/), "octo/demo");

    await userEvent.click(screen.getByRole("button", { name: "Create draft pull request" }));

    expect(api.createPullRequest).toHaveBeenCalledWith(
      "p1",
      { owner: "octo", repo: "demo", base_branch: "main" },
      "octo/demo",
      HASH,
    );
    const link = await screen.findByRole("link", { name: "octo/demo#7" });
    expect(link).toHaveAttribute("href", "https://github.com/octo/demo/pull/7");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noreferrer"));
    expect(onCreated).toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: "Create draft pull request" })).not.toBeInTheDocument();
  });

  it("shows problems and offers no way to create when the diff does not match", async () => {
    const bad = { ...okPreview, ok: false, diff_matches: false, errors: ["The base branch differs from the reviewed files."] };
    render(<PullRequestPanel patchId="p1" diffSha256={HASH} api={fakeApi({ previewPullRequest: vi.fn().mockResolvedValue(bad) })} />);
    await fillTarget();

    await userEvent.click(screen.getByRole("button", { name: "Preview pull request" }));

    expect(await screen.findByText(/base branch differs/)).toBeInTheDocument();
    expect(screen.queryByText("Identical to the diff you approved.")).not.toBeInTheDocument();
    expect(screen.queryByLabelText(/to confirm/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Create draft pull request" })).not.toBeInTheDocument();
  });

  it("drops the preview when the target is edited", async () => {
    render(<PullRequestPanel patchId="p1" diffSha256={HASH} api={fakeApi()} />);
    await fillTarget();
    await userEvent.click(screen.getByRole("button", { name: "Preview pull request" }));
    await screen.findByText("Fix: Use + in add().");

    await userEvent.type(screen.getByLabelText("Repository"), "x");

    expect(screen.queryByText("Fix: Use + in add().")).not.toBeInTheDocument();
  });

  it("shows the server's error", async () => {
    const api = fakeApi({ previewPullRequest: vi.fn().mockRejectedValue(new Error("The GitHub token was rejected.")) });
    render(<PullRequestPanel patchId="p1" diffSha256={HASH} api={api} />);
    await fillTarget();

    await userEvent.click(screen.getByRole("button", { name: "Preview pull request" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("token was rejected");
  });

  it("never links to a non-https URL", async () => {
    const api = fakeApi({ listPullRequests: vi.fn().mockResolvedValue([{ ...record, url: "javascript:alert(1)" }]) });
    render(<PullRequestPanel patchId="p1" diffSha256={HASH} api={api} />);

    expect(await screen.findByText("octo/demo#7")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /octo\/demo#7/ })).not.toBeInTheDocument();
  });
});
