"""Parsing and classification logic for GitHub Actions failures."""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass
from typing import Any, Protocol


class ActionsClient(Protocol):
    """Client interface used by workflow analysis."""

    def list_jobs(self, owner: str, repo: str, run_id: str) -> list[dict[str, Any]]:
        """Return jobs for a workflow run."""

    def fetch_job_log(self, job: dict[str, Any]) -> str:
        """Return the text log for a workflow job."""


@dataclass(frozen=True)
class WorkflowRunReference:
    """Parsed GitHub Actions run URL."""

    owner: str
    repo: str
    run_id: str
    url: str


def parse_run_url(url: str) -> WorkflowRunReference:
    """Parse a GitHub Actions run URL into owner, repo, and run id fields."""
    parsed = urllib.parse.urlparse(url)
    if parsed.netloc.lower() != "github.com":
        raise ValueError("expected a github.com workflow run URL")

    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 5 or parts[2] != "actions" or parts[3] != "runs":
        raise ValueError("expected URL shape: https://github.com/OWNER/REPO/actions/runs/RUN_ID")

    owner, repo, run_id = parts[0], parts[1], parts[4]
    if not run_id.isdigit():
        raise ValueError("workflow run id must be numeric")
    return WorkflowRunReference(owner=owner, repo=repo, run_id=run_id, url=url)


def analyze_workflow_run(
    reference: WorkflowRunReference, client: ActionsClient
) -> dict[str, str]:
    """Fetch failing jobs for a run and return the best failure summary."""
    jobs = client.list_jobs(reference.owner, reference.repo, reference.run_id)
    failing_jobs = [job for job in jobs if _job_failed(job)]
    if not failing_jobs:
        return _empty_summary("No failed workflow job found")

    first_job = failing_jobs[0]
    log_text = client.fetch_job_log(first_job)
    failing_step = _failing_step_name(first_job) or str(first_job.get("name") or "unknown")
    summary = parse_failure_log(log_text)
    summary["failing_step_name"] = failing_step
    return summary


def parse_failure_log(log_text: str) -> dict[str, str]:
    """Extract an error message, stack trace, and fix category from a job log."""
    lines = _clean_log_lines(log_text)
    if not lines:
        return _empty_summary("No log output found")

    category = classify_failure(lines)
    error_line = _find_error_line(lines, category)
    trace = _extract_stack_trace(lines, error_line)
    return {
        "failing_step_name": "unknown",
        "error_message": error_line or lines[-1],
        "stack_trace": trace,
        "suggested_fix_category": category,
    }


def classify_failure(lines: list[str]) -> str:
    """Classify a failure into test, build, lint, or unknown."""
    text = "\n".join(lines).lower()

    test_markers = (
        "failed tests/",
        "assertionerror",
        "jest",
        "expect(received)",
        "test suite failed",
        "tests failed",
        "pytest",
    )
    if any(marker in text for marker in test_markers):
        return "test_failure"

    build_markers = (
        "tsc",
        "typescript",
        "error ts",
        "compilation failed",
        "failed to compile",
        "build failed",
        "webpack",
        "vite",
    )
    if any(marker in text for marker in build_markers):
        return "build_error"

    lint_markers = (
        "eslint",
        "pylint",
        "ruff",
        "flake8",
        "lint failed",
        "linting",
        "prettier",
        "black would reformat",
    )
    if any(marker in text for marker in lint_markers):
        return "lint_error"

    return "unknown"


def _job_failed(job: dict[str, Any]) -> bool:
    conclusion = str(job.get("conclusion") or "").lower()
    status = str(job.get("status") or "").lower()
    failed_conclusions = {"failure", "timed_out", "cancelled", "action_required"}
    return conclusion in failed_conclusions or status == "failure"


def _failing_step_name(job: dict[str, Any]) -> str | None:
    steps = job.get("steps")
    if not isinstance(steps, list):
        return None
    for step in steps:
        if isinstance(step, dict) and str(step.get("conclusion") or "").lower() == "failure":
            name = step.get("name")
            return str(name) if name else None
    return None


def _clean_log_lines(log_text: str) -> list[str]:
    lines: list[str] = []
    for raw_line in log_text.splitlines():
        line = _strip_actions_prefix(raw_line).strip()
        if line:
            lines.append(line)
    return lines


def _strip_actions_prefix(line: str) -> str:
    without_timestamp = re.sub(r"^\d{4}-\d{2}-\d{2}T[^Z]+Z\s+", "", line)
    return re.sub(r"^##\[[^\]]+\]", "", without_timestamp)


def _find_error_line(lines: list[str], category: str) -> str:
    patterns_by_category = {
        "test_failure": [
            r"^FAILED\s+.+",
            r".*AssertionError:.*",
            r".*expect\(received\).*",
            r".*Test suite failed.*",
        ],
        "build_error": [
            r".*error TS\d+:.*",
            r".*Failed to compile.*",
            r".*Compilation failed.*",
            r".*Build failed.*",
        ],
        "lint_error": [
            r".*(eslint|pylint|ruff|flake8).*error.*",
            r".*Lint failed.*",
            r".*black would reformat.*",
        ],
    }
    for pattern in patterns_by_category.get(category, []):
        match = _first_matching_line(lines, pattern)
        if match:
            return match

    generic = _first_matching_line(lines, r".*(error|failed|exception).*")
    return generic or ""


def _first_matching_line(lines: list[str], pattern: str) -> str:
    regex = re.compile(pattern, re.IGNORECASE)
    for line in lines:
        if regex.match(line):
            return line
    return ""


def _extract_stack_trace(lines: list[str], error_line: str) -> str:
    if not error_line:
        return ""
    try:
        error_index = lines.index(error_line)
    except ValueError:
        error_index = 0

    start = max(0, error_index - 6)
    end = min(len(lines), error_index + 8)
    trace_lines = [
        line
        for line in lines[start:end]
        if _looks_trace_like(line) or line == error_line
    ]
    if not trace_lines:
        trace_lines = lines[start:end]
    return "\n".join(trace_lines[:12])


def _looks_trace_like(line: str) -> bool:
    trace_patterns = (
        r".*File \"[^\"]+\", line \d+.*",
        r".+:\d+(:\d+)?.*",
        r"\s*at .+\(.+:\d+:\d+\).*",
        r"\s*\^+",
        r".*(Error|Exception|AssertionError):.*",
        r"^FAILED\s+.+",
    )
    return any(re.match(pattern, line) for pattern in trace_patterns)


def _empty_summary(message: str) -> dict[str, str]:
    return {
        "failing_step_name": "unknown",
        "error_message": message,
        "stack_trace": "",
        "suggested_fix_category": "unknown",
    }
