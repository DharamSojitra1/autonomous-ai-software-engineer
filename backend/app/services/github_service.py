"""Optional GitHub workflow (Phase 5): turn an approved patch into a DRAFT pull request.

Safety rules, all enforced here rather than in a prompt:
- Off unless ``GITHUB_TOKEN`` is set. Use a fine-grained token limited to ONE repository with
  only "Contents: read and write" and "Pull requests: read and write". The token is a SecretStr,
  sent only in the Authorization header, and never logged, stored or returned.
- Only a patch a human approved (status ``approved`` or ``applied``) can be sent.
- A read-only *preview* re-applies the patch's edits to the files GitHub has at the base
  commit (using the same validator as the review step) and refuses unless the resulting diff
  has exactly the SHA-256 the reviewer approved. The PR therefore contains the reviewed change
  or nothing.
- Creating the PR is a separate call that must repeat the diff hash and type ``owner/repo``.
- It writes only to a NEW branch (``ai-swe/...``), never to the base branch, always opens a
  DRAFT, and there is no merge code at all: merging stays with the user.
- Only the small set of GitHub calls in ``GitHubClient`` exists; the base URL must be https.
"""

import base64
import re
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx

from app.config import get_settings
from app.core.metrics import metrics
from app.core.redaction import redact_secrets
from app.db import database
from app.patching.patches import PatchSubmission, validate_patch

ALLOWED_STATUSES = ("approved", "applied")
MAX_BODY_CHARS = 6_000
OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
REPO_RE = re.compile(r"^(?!\.{1,2}$)[A-Za-z0-9._-]{1,100}$")
BRANCH_RE = re.compile(r"^(?!-)(?!.*\.\.)(?!.*//)[A-Za-z0-9._/-]{1,200}$")

metrics.describe("ai_swe_pull_requests_total", "GitHub pull request attempts by result.")

_create_lock = threading.Lock()


class GitHubError(RuntimeError):
    """A GitHub call failed or the request cannot be honored."""

    def __init__(
        self, message: str, status_code: int = 502, github_status: int | None = None
    ) -> None:
        super().__init__(message)
        self.status_code = status_code  # what this API answers with
        self.github_status = github_status  # what GitHub answered, when it did


class GitHubNotConfiguredError(GitHubError):
    def __init__(self) -> None:
        super().__init__("GitHub is not configured (set GITHUB_TOKEN on the server).", 409)


def configured() -> bool:
    token = get_settings().github_token
    return bool(token and token.get_secret_value().strip())


def validate_target(owner: str, repo: str, base_branch: str) -> None:
    if not OWNER_RE.match(owner):
        raise GitHubError("Invalid repository owner.", 422)
    if not REPO_RE.match(repo):
        raise GitHubError("Invalid repository name.", 422)
    if not BRANCH_RE.match(base_branch) or base_branch.endswith(("/", ".lock")):
        raise GitHubError("Invalid base branch name.", 422)


class GitHubClient:
    """The only GitHub calls this app makes. Everything else is deliberately absent."""

    def __init__(
        self, token: str, base_url: str, transport: httpx.BaseTransport | None = None
    ) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise GitHubError("GITHUB_API_URL must be an https URL.", 500)
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "ai-software-engineer",
            },
            timeout=20.0,
            follow_redirects=False,
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def _call(self, method: str, path: str, *, ok: tuple[int, ...] = (200,), **kwargs: Any) -> Any:
        try:
            response = self._http.request(method, path, **kwargs)
        except httpx.HTTPError as exc:
            raise GitHubError(f"Could not reach GitHub ({type(exc).__name__}).") from exc
        if response.status_code in ok:
            return response.json() if response.content else None
        detail = ""
        try:
            detail = str(response.json().get("message", ""))[:200]
        except (ValueError, AttributeError):
            pass
        detail, _ = redact_secrets(detail)
        hints = {
            401: "The GitHub token was rejected.",
            403: "The GitHub token lacks permission, or a rate limit was hit.",
            404: "Not found (the repository, branch or file does not exist, or the token cannot see it).",
            422: "GitHub rejected the request.",
        }
        message = hints.get(response.status_code, f"GitHub returned HTTP {response.status_code}.")
        raise GitHubError(
            f"{message} {detail}".strip(),
            502 if response.status_code >= 500 else 400,
            github_status=response.status_code,
        )

    # --- read-only ---------------------------------------------------------------
    def repository(self, owner: str, repo: str) -> dict[str, Any]:
        return self._call("GET", f"/repos/{owner}/{repo}")

    def branch(self, owner: str, repo: str, branch: str) -> dict[str, Any] | None:
        try:
            return self._call("GET", f"/repos/{owner}/{repo}/branches/{quote(branch, safe='')}")
        except GitHubError as exc:
            if exc.github_status == 404:
                return None
            raise

    def file(self, owner: str, repo: str, path: str, ref: str) -> tuple[str, str] | None:
        """(text, blob sha) for a file at a commit, or None if it does not exist."""
        url = f"/repos/{owner}/{repo}/contents/{quote(path)}"
        try:
            data = self._call("GET", url, params={"ref": ref})
        except GitHubError as exc:
            if exc.github_status == 404:
                return None
            raise
        if (
            not isinstance(data, dict)
            or data.get("type") != "file"
            or data.get("encoding") != "base64"
        ):
            raise GitHubError(f"{path}: not a regular text file GitHub can return directly.", 409)
        try:
            return base64.b64decode(data["content"]).decode("utf-8"), data["sha"]
        except (ValueError, UnicodeDecodeError) as exc:
            raise GitHubError(f"{path}: not UTF-8 text.", 409) from exc

    # --- writes (only ever to the new branch, then a draft PR) --------------------
    def create_branch(self, owner: str, repo: str, branch: str, sha: str) -> None:
        self._call(
            "POST",
            f"/repos/{owner}/{repo}/git/refs",
            ok=(201,),
            json={"ref": f"refs/heads/{branch}", "sha": sha},
        )

    def put_file(
        self,
        owner: str,
        repo: str,
        path: str,
        *,
        branch: str,
        content: str,
        message: str,
        sha: str | None,
    ) -> None:
        body: dict[str, Any] = {
            "message": message,
            "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            "branch": branch,
        }
        if sha:
            body["sha"] = sha
        self._call("PUT", f"/repos/{owner}/{repo}/contents/{quote(path)}", ok=(200, 201), json=body)

    def create_pull(
        self, owner: str, repo: str, *, head: str, base: str, title: str, body: str, draft: bool
    ) -> dict[str, Any]:
        return self._call(
            "POST",
            f"/repos/{owner}/{repo}/pulls",
            ok=(201,),
            json={"title": title, "body": body, "head": head, "base": base, "draft": draft},
        )

    def delete_own_branch(self, owner: str, repo: str, branch: str) -> None:
        """Cleanup of a branch this app just created; refuses anything outside the prefix."""
        if not branch.startswith(get_settings().github_branch_prefix):
            raise GitHubError("Refusing to delete a branch this app did not create.", 500)
        self._call(
            "DELETE", f"/repos/{owner}/{repo}/git/refs/heads/{quote(branch, safe='/')}", ok=(204,)
        )


def _default_client() -> GitHubClient:
    settings = get_settings()
    if not configured():
        raise GitHubNotConfiguredError()
    return GitHubClient(settings.github_token.get_secret_value().strip(), settings.github_api_url)  # type: ignore[union-attr]


# Replaceable in tests so no real network is ever used there.
client_factory: Callable[[], GitHubClient] = _default_client


def _first_line(text: str, limit: int) -> str:
    line = next((ln.strip() for ln in text.splitlines() if ln.strip()), "AI-proposed change")
    line, _ = redact_secrets(line)
    return line[:limit]


def _tests_section(patch_id: str, diff_sha256: str) -> str:
    runs = [r for r in database.list_patch_test_runs(patch_id) if r["diff_sha256"] == diff_sha256]
    latest = {r["phase"]: r for r in runs}  # list is ordered by id, so the last one per phase wins
    if not latest:
        return "Tests: **not run** in the sandbox for this diff."
    lines = []
    for phase, label in (("before", "Before the patch"), ("after", "With the patch")):
        run = latest.get(phase)
        if run is None:
            lines.append(f"- {label}: not run")
        elif not run["ran"]:
            lines.append(f"- {label}: not run ({run.get('reason') or 'sandbox unavailable'})")
        else:
            counts = (run.get("result") or {}).get("counts") or {}
            lines.append(
                f"- {label}: **{run['outcome']}** "
                f"({counts.get('passed', 0)} passed, {counts.get('failed', 0)} failed, "
                f"{counts.get('errors', 0)} errors)"
            )
    note = "Sandbox results are evidence, not proof: the repository's own test code produced them."
    return "Tests (isolated sandbox):\n" + "\n".join(lines) + "\n\n" + note


def _pr_text(patch: dict[str, Any], files: list[dict[str, Any]], actor: str) -> tuple[str, str]:
    title = "Fix: " + _first_line(patch["summary"], 72)
    summary, _ = redact_secrets(patch["summary"].strip())
    file_lines = "\n".join(f"- `{f['path']}` ({f['change']})" for f in files)
    warnings = (patch.get("validation") or {}).get("warnings") or []
    warn_text = (
        ("\n\n**Warnings from validation:**\n" + "\n".join(f"- {w}" for w in warnings))
        if warnings
        else ""
    )
    body = (
        f"{summary}\n\n**Changed files**\n{file_lines}{warn_text}\n\n{_tests_section(patch['id'], patch['diff_sha256'])}\n\n"
        f"---\nProposed by AI Software Engineer (patch `{patch['id'][:8]}`, diff SHA-256 "
        f"`{patch['diff_sha256'][:16]}…`) and approved by **{actor}** before this PR was created. "
        "This is a draft: review it as you would any contribution. It will not merge itself."
    )
    return title, body[:MAX_BODY_CHARS]


def build_plan(
    patch_id: str, owner: str, repo: str, base_branch: str, client: GitHubClient
) -> dict[str, Any]:
    """Read-only: work out exactly what a PR would contain, and whether it is the approved diff."""
    validate_target(owner, repo, base_branch)
    patch = database.get_patch(patch_id)
    if patch is None:
        raise LookupError(patch_id)
    if patch["status"] not in ALLOWED_STATUSES:
        raise GitHubError(
            f"Only an approved or applied patch can be sent to GitHub (status: {patch['status']}).",
            409,
        )

    info = client.repository(owner, repo)
    errors: list[str] = []
    if info.get("archived"):
        errors.append("The repository is archived.")
    if not (info.get("permissions") or {}).get("push"):
        errors.append("The token cannot push to this repository.")

    base = client.branch(owner, repo, base_branch)
    if base is None:
        raise GitHubError(f"Base branch '{base_branch}' was not found.", 404)
    base_sha = base["commit"]["sha"]

    submission = PatchSubmission.model_validate(
        {"summary": patch["summary"], "edits": patch["edits"]}
    )
    paths = sorted({e.path for e in submission.edits})
    existing_sha: dict[str, str | None] = {}
    with tempfile.TemporaryDirectory(prefix="gh-plan-") as tmp:
        root = Path(tmp)
        for path in paths:
            found = client.file(owner, repo, path, base_sha)
            existing_sha[path] = found[1] if found else None
            if found:
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(found[0].encode("utf-8"))
        validation = validate_patch(root, submission)

    matches = validation.ok and validation.diff_sha256 == patch["diff_sha256"]
    if not validation.ok:
        errors.append(
            "The patch no longer applies to the base branch: " + "; ".join(validation.errors)
        )
    elif not matches:
        errors.append(
            "The base branch differs from the reviewed files, so the change would not be the diff you "
            "approved. Re-run the investigation on the current code."
        )

    branch = f"{get_settings().github_branch_prefix}patch-{patch_id[:8]}-{patch['diff_sha256'][:6]}"
    if client.branch(owner, repo, branch) is not None:
        errors.append(f"Branch '{branch}' already exists.")

    files = [
        {"path": f.path, "change": f.change, "additions": f.additions, "deletions": f.deletions}
        for f in validation.files
    ]
    return {
        "owner": owner,
        "repo": repo,
        "base_branch": base_branch,
        "base_sha": base_sha,
        "branch": branch,
        "files": files,
        "diff_matches": matches,
        "diff_sha256": patch["diff_sha256"],
        "errors": errors,
        "ok": not errors,
        "_updated": validation.updated,
        "_existing_sha": existing_sha,
        "_patch": patch,
    }


def _public(plan: dict[str, Any], actor: str) -> dict[str, Any]:
    title, body = _pr_text(plan["_patch"], plan["files"], actor)
    visible = {k: v for k, v in plan.items() if not k.startswith("_")}
    return {**visible, "title": title, "body": body, "draft": True}


def preview(patch_id: str, owner: str, repo: str, base_branch: str, actor: str) -> dict[str, Any]:
    """What a PR would contain. Performs only GitHub reads."""
    client = client_factory()
    try:
        return _public(build_plan(patch_id, owner, repo, base_branch, client), actor)
    finally:
        client.close()


def list_pull_requests(patch_id: str) -> list[dict[str, Any]]:
    if database.get_patch(patch_id) is None:
        raise LookupError(patch_id)
    return database.list_pull_requests(patch_id)


def create_pull_request(
    patch_id: str,
    *,
    owner: str,
    repo: str,
    base_branch: str,
    confirm_repo: str,
    confirm_diff_sha256: str,
    actor: str,
) -> dict[str, Any]:
    """Create the branch, commit the approved files and open a DRAFT pull request."""

    def refuse(message: str, status_code: int = 409) -> GitHubError:
        metrics.inc("ai_swe_pull_requests_total", result="refused")
        patch = database.get_patch(patch_id)
        database.insert_patch_audit(
            patch_id,
            action="pull_request",
            result="refused",
            actor=actor,
            diff_sha256=patch["diff_sha256"] if patch else None,
            detail=f"{owner}/{repo}: {message}"[:500],
        )
        return GitHubError(message, status_code)

    validate_target(owner, repo, base_branch)
    patch = database.get_patch(patch_id)
    if patch is None:
        raise LookupError(patch_id)
    if confirm_repo.strip().lower() != f"{owner}/{repo}".lower():
        raise refuse("Confirmation failed: type the repository as owner/repo.")
    if confirm_diff_sha256 != patch["diff_sha256"]:
        raise refuse("The diff hash does not match the current patch. Reload and review again.")
    if not _create_lock.acquire(blocking=False):
        raise GitHubError("Another pull request is being created. Try again in a moment.", 409)
    try:
        if any(
            p["owner"] == owner and p["repo"] == repo for p in database.list_pull_requests(patch_id)
        ):
            raise refuse(f"A pull request for this patch already exists in {owner}/{repo}.")
        client = client_factory()
        try:
            plan = build_plan(patch_id, owner, repo, base_branch, client)
            if not plan["ok"]:
                raise refuse(" ".join(plan["errors"]))
            title, body = _pr_text(plan["_patch"], plan["files"], actor)
            branch = plan["branch"]
            message = f"{_first_line(patch['summary'], 72)}\n\nAI Software Engineer patch {patch_id[:8]}, approved by {actor}."
            created_branch = False
            try:
                client.create_branch(owner, repo, branch, plan["base_sha"])
                created_branch = True
                for path, content in sorted(plan["_updated"].items()):
                    client.put_file(
                        owner,
                        repo,
                        path,
                        branch=branch,
                        content=content,
                        message=message,
                        sha=plan["_existing_sha"].get(path),
                    )
                pull = client.create_pull(
                    owner, repo, head=branch, base=base_branch, title=title, body=body, draft=True
                )
            except GitHubError as exc:
                cleanup = "no branch was created"
                if created_branch:
                    try:
                        client.delete_own_branch(owner, repo, branch)
                        cleanup = f"the partial branch '{branch}' was deleted"
                    except GitHubError:
                        cleanup = f"the partial branch '{branch}' could not be deleted: remove it manually"
                metrics.inc("ai_swe_pull_requests_total", result="failed")
                database.insert_patch_audit(
                    patch_id,
                    action="pull_request",
                    result="failed",
                    actor=actor,
                    diff_sha256=patch["diff_sha256"],
                    detail=f"{owner}/{repo}: {exc}; {cleanup}"[:500],
                )
                raise GitHubError(f"{exc} ({cleanup}).", exc.status_code) from exc
        finally:
            client.close()

        record = database.insert_pull_request(
            patch_id,
            owner=owner,
            repo=repo,
            base_branch=base_branch,
            base_sha=plan["base_sha"],
            branch=branch,
            number=int(pull["number"]),
            url=str(pull["html_url"]),
            draft=bool(pull.get("draft", True)),
            actor=actor,
        )
        metrics.inc("ai_swe_pull_requests_total", result="created")
        database.insert_patch_audit(
            patch_id,
            action="pull_request",
            result="created",
            actor=actor,
            diff_sha256=patch["diff_sha256"],
            detail=f"{owner}/{repo}#{record['number']} from {branch}"[:500],
        )
        return record
    finally:
        _create_lock.release()
