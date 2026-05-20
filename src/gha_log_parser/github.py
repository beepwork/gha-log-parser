"""Small GitHub Actions API client using the Python standard library."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any


class GitHubClientError(RuntimeError):
    """Raised when the GitHub API cannot return the requested data."""


class GitHubActionsClient:
    """Fetch workflow job metadata and logs from the GitHub REST API."""

    def __init__(
        self,
        api_base: str = "https://api.github.com",
        token: str | None = None,
        timeout: float = 30.0,
    ) -> None:
        self.api_base = api_base.rstrip("/")
        self.token = token
        self.timeout = timeout

    def list_jobs(self, owner: str, repo: str, run_id: str) -> list[dict[str, Any]]:
        """Return workflow jobs for a GitHub Actions run."""
        jobs: list[dict[str, Any]] = []
        page = 1
        while True:
            path = (
                f"/repos/{owner}/{repo}/actions/runs/{run_id}/jobs"
                f"?per_page=100&page={page}"
            )
            page_jobs = self._jobs_from_response(self._get_json(path))
            jobs.extend(page_jobs)
            if len(page_jobs) < 100:
                return jobs
            page += 1

    def fetch_job_log(self, job: dict[str, Any]) -> str:
        """Fetch a job log from the `logs_url` field in a workflow job object."""
        logs_url = job.get("logs_url")
        if not isinstance(logs_url, str) or not logs_url:
            raise GitHubClientError("Workflow job is missing logs_url")
        return self._get_text(logs_url)

    def _get_json(self, path_or_url: str) -> dict[str, Any]:
        text = self._get_text(path_or_url)
        try:
            data = json.loads(text)
        except json.JSONDecodeError as error:
            raise GitHubClientError("GitHub API returned invalid JSON") from error
        if not isinstance(data, dict):
            raise GitHubClientError("GitHub API returned a non-object JSON response")
        return data

    def _jobs_from_response(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        jobs = data.get("jobs")
        if not isinstance(jobs, list):
            raise GitHubClientError("GitHub jobs response did not include a jobs array")

        typed_jobs: list[dict[str, Any]] = []
        for job in jobs:
            if not isinstance(job, dict):
                raise GitHubClientError("GitHub jobs response included a non-object job")
            typed_jobs.append(job)
        return typed_jobs

    def _get_text(self, path_or_url: str) -> str:
        url = self._absolute_url(path_or_url)
        request = urllib.request.Request(url, headers=self._headers())
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise GitHubClientError(
                f"GitHub API request failed with HTTP {error.code}: {detail[:300]}"
            ) from error
        except urllib.error.URLError as error:
            raise GitHubClientError(f"GitHub API request failed: {error.reason}") from error
        return raw.decode("utf-8", errors="replace")

    def _absolute_url(self, path_or_url: str) -> str:
        parsed = urllib.parse.urlparse(path_or_url)
        if parsed.scheme:
            return path_or_url
        return f"{self.api_base}/{path_or_url.lstrip('/')}"

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "gha-log-parser/0.1.0",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers
