"""Tests for the GitHub Actions API client."""

from __future__ import annotations

import io
import json
import unittest
import urllib.error
import urllib.request
from unittest.mock import patch

from gha_log_parser.github import GitHubActionsClient, GitHubClientError


class FakeResponse:
    """Context-manager response returned by mocked urlopen calls."""

    def __init__(self, body: str) -> None:
        self.body = body.encode("utf-8")

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self.body


class MockUrlopen:
    """Queue-backed urlopen mock that records requested URLs."""

    def __init__(self, responses: list[str | Exception]) -> None:
        self.responses = responses
        self.urls: list[str] = []
        self.timeouts: list[float] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> FakeResponse:
        self.urls.append(request.full_url)
        self.timeouts.append(timeout)
        next_response = self.responses.pop(0)
        if isinstance(next_response, Exception):
            raise next_response
        return FakeResponse(next_response)


class GitHubActionsClientTests(unittest.TestCase):
    def test_list_jobs_paginates_mocked_api_responses(self) -> None:
        first_page_jobs = [{"id": index, "name": f"job-{index}"} for index in range(100)]
        second_page_jobs = [{"id": 101, "name": "final-job"}]
        urlopen = MockUrlopen(
            [
                json.dumps({"jobs": first_page_jobs}),
                json.dumps({"jobs": second_page_jobs}),
            ]
        )
        client = GitHubActionsClient(api_base="https://api.github.test")

        with patch("urllib.request.urlopen", urlopen):
            jobs = client.list_jobs("acme", "widgets", "123")

        self.assertEqual(len(jobs), 101)
        self.assertEqual(jobs[-1]["name"], "final-job")
        self.assertEqual(
            urlopen.urls,
            [
                "https://api.github.test/repos/acme/widgets/actions/runs/123/jobs"
                "?per_page=100&page=1",
                "https://api.github.test/repos/acme/widgets/actions/runs/123/jobs"
                "?per_page=100&page=2",
            ],
        )

    def test_fetch_job_log_uses_mocked_logs_url(self) -> None:
        urlopen = MockUrlopen(["line one\nline two"])
        client = GitHubActionsClient(api_base="https://api.github.test")

        with patch("urllib.request.urlopen", urlopen):
            log_text = client.fetch_job_log({"logs_url": "https://logs.github.test/job/1"})

        self.assertEqual(log_text, "line one\nline two")
        self.assertEqual(urlopen.urls, ["https://logs.github.test/job/1"])

    def test_http_error_raises_client_error(self) -> None:
        http_error = urllib.error.HTTPError(
            "https://api.github.test/jobs",
            404,
            "Not Found",
            {},
            io.BytesIO(b'{"message":"Not Found"}'),
        )
        client = GitHubActionsClient(api_base="https://api.github.test")

        with patch("urllib.request.urlopen", MockUrlopen([http_error])):
            with self.assertRaisesRegex(GitHubClientError, "HTTP 404"):
                client.list_jobs("acme", "widgets", "123")

    def test_invalid_json_raises_client_error(self) -> None:
        client = GitHubActionsClient(api_base="https://api.github.test")

        with patch("urllib.request.urlopen", MockUrlopen(["not json"])):
            with self.assertRaisesRegex(GitHubClientError, "invalid JSON"):
                client.list_jobs("acme", "widgets", "123")

    def test_missing_jobs_array_raises_client_error(self) -> None:
        client = GitHubActionsClient(api_base="https://api.github.test")

        with patch("urllib.request.urlopen", MockUrlopen([json.dumps({"total_count": 0})])):
            with self.assertRaisesRegex(GitHubClientError, "jobs array"):
                client.list_jobs("acme", "widgets", "123")

    def test_missing_logs_url_raises_client_error(self) -> None:
        client = GitHubActionsClient(api_base="https://api.github.test")

        with self.assertRaisesRegex(GitHubClientError, "missing logs_url"):
            client.fetch_job_log({"id": 10})


if __name__ == "__main__":
    unittest.main()
