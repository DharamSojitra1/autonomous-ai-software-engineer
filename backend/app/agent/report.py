"""Investigation report schema and server-side evidence checks."""

from pathlib import PurePosixPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

REPORT_TOOL_NAME = "submit_report"
TITLE_MAX = 200


class Finding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The provider checks tool arguments against this JSON schema and rejects the
    # call on any mismatch. Real runs showed the model writing `description` and a
    # boolean `verified` instead of `title`/`explanation`/`status`, and dropping its
    # verified claim on the retry. Both spellings are accepted here and normalized
    # below; the server-side evidence check still decides what stays verified.
    title: str | None = Field(default=None, max_length=TITLE_MAX)
    explanation: str | None = Field(default=None, max_length=2_000)
    description: str | None = Field(
        default=None, max_length=2_000, description="Alternative name for explanation."
    )
    verified: bool | None = Field(
        default=None, description="Alternative to status: true means 'verified'."
    )
    path: str | None = Field(
        default=None,
        max_length=1024,
        description="Workspace-relative path of the file containing the problem, e.g. 'pkg/module.py'.",
    )
    start_line: int | None = Field(
        default=None, ge=1, description="First line of the problem, from read_file's line numbers."
    )
    end_line: int | None = Field(default=None, ge=1, description="Last line of the problem.")
    status: Literal["verified", "hypothesis"] = Field(
        default="hypothesis",
        description="'verified' only if backed by file content you actually read with a tool.",
    )
    # Models often want to quote what they saw; accepting it avoids rejected reports.
    evidence: str | None = Field(
        default=None,
        max_length=1_000,
        description="Optional short quote of the code that shows the problem.",
    )

    @model_validator(mode="before")
    @classmethod
    def _status_from_verified(cls, data: Any) -> Any:
        # Only when `status` is absent: an explicit status always wins.
        if isinstance(data, dict) and "status" not in data and data.get("verified") is True:
            data = {**data, "status": "verified"}
        return data

    @model_validator(mode="after")
    def _normalize(self) -> "Finding":
        explanation = (self.explanation or self.description or "").strip()
        title = (self.title or "").strip()
        if not explanation and not title:
            raise ValueError("A finding needs a title, an explanation or a description.")
        if not title:
            first = explanation.split("\n", 1)[0].split(". ", 1)[0].strip()
            title = first if len(first) <= TITLE_MAX else first[: TITLE_MAX - 1] + "…"
        self.title = title
        self.explanation = explanation or title
        self.description = None
        self.verified = None
        return self

    def as_dict(self) -> dict[str, Any]:
        """The normalized finding, without the alternative input fields."""
        return self.model_dump(exclude={"description", "verified"})


class InvestigationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=4_000)
    findings: list[Finding] = Field(default_factory=list, max_length=20)
    relevant_files: list[str] = Field(default_factory=list, max_length=30)
    suggested_next_steps: list[str] = Field(default_factory=list, max_length=10)


def report_tool_schema() -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": REPORT_TOOL_NAME,
            "description": (
                "Submit the final investigation report. Call this exactly once when you "
                "have enough evidence, or when asked to stop."
            ),
            "parameters": InvestigationReport.model_json_schema(),
        },
    }


def normalize_path(path: str) -> str:
    cleaned = path.strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return str(PurePosixPath(cleaned)) if cleaned else cleaned


def verify_report(
    report: InvestigationReport,
    *,
    evidence_paths: set[str],
    workspace_files: set[str],
) -> dict[str, Any]:
    """Apply deterministic checks to a model-written report.

    - A finding stays ``verified`` only if its path is a real workspace file whose
      content a tool actually returned during this run; otherwise it is
      downgraded to ``hypothesis``.
    - ``relevant_files`` is limited to files that exist in the workspace.
    """
    evidence = {normalize_path(path) for path in evidence_paths}
    notes: list[str] = []
    findings: list[dict[str, Any]] = []

    for finding in report.findings:
        item = finding.as_dict()
        if item["path"]:
            item["path"] = normalize_path(item["path"])
        if finding.status == "verified" and (
            not item["path"] or item["path"] not in evidence or item["path"] not in workspace_files
        ):
            item["status"] = "hypothesis"
            notes.append(
                f"Finding {finding.title!r} was marked verified without tool evidence "
                "for its file and was downgraded to hypothesis."
            )
        findings.append(item)

    relevant: list[str] = []
    for path in report.relevant_files:
        normalized = normalize_path(path)
        if normalized in workspace_files and normalized not in relevant:
            relevant.append(normalized)
        elif normalized not in workspace_files:
            notes.append(f"Removed {path!r} from relevant files: not a file in this workspace.")

    return {
        "summary": report.summary,
        "findings": findings,
        "relevant_files": relevant,
        "suggested_next_steps": list(report.suggested_next_steps),
        "verification_notes": notes,
    }
