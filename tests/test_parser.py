"""Tests for workflow URL and log parsing."""

from __future__ import annotations

import json
import unittest
from typing import Any

from gha_log_parser.parser import analyze_workflow_run, parse_failure_log, parse_run_url


class FakeClient:
    """Fake GitHub client for workflow analysis tests."""

    def __init__(self, jobs: list[dict[str, Any]], logs: dict[int, str]) -> None:
        self.jobs = jobs
        self.logs = logs
        self.requested: tuple[str, str, str] | None = None

    def list_jobs(self, owner: str, repo: str, run_id: str) -> list[dict[str, Any]]:
        self.requested = (owner, repo, run_id)
        return self.jobs

    def fetch_job_log(self, job: dict[str, Any]) -> str:
        return self.logs[int(job["id"])]


class ParserTests(unittest.TestCase):
    def test_parse_run_url(self) -> None:
        reference = parse_run_url("https://github.com/acme/widgets/actions/runs/12345")

        self.assertEqual(reference.owner, "acme")
        self.assertEqual(reference.repo, "widgets")
        self.assertEqual(reference.run_id, "12345")

    def test_parse_pytest_failure(self) -> None:
        summary = parse_failure_log(
            """
            2026-05-20T00:00:00Z tests/test_app.py::test_login FAILED
            FAILED tests/test_app.py::test_login - AssertionError: expected 200
            tests/test_app.py:42: AssertionError: expected 200
            """
        )

        self.assertEqual(summary["suggested_fix_category"], "test_failure")
        self.assertIn("FAILED tests/test_app.py::test_login", summary["error_message"])
        self.assertIn("tests/test_app.py:42", summary["stack_trace"])

    def test_parse_jest_failure(self) -> None:
        summary = parse_failure_log(
            """
            FAIL src/user.test.ts
            expect(received).toEqual(expected)
            Expected: 201
            Received: 500
            at Object.<anonymous> (src/user.test.ts:18:22)
            Test suite failed to run
            """
        )

        self.assertEqual(summary["suggested_fix_category"], "test_failure")
        self.assertIn("expect(received)", summary["error_message"])

    def test_parse_typescript_build_error(self) -> None:
        summary = parse_failure_log(
            """
            tsc --noEmit
            src/api.ts:12:8 - error TS2322: Type 'string' is not assignable to type 'number'.
            Found 1 error.
            """
        )

        self.assertEqual(summary["suggested_fix_category"], "build_error")
        self.assertIn("error TS2322", summary["error_message"])

    def test_parse_lint_error(self) -> None:
        summary = parse_failure_log(
            """
            npm run lint
            ESLint: 1 error and 0 warnings
            src/index.ts:9:1 error Missing semicolon semi
            Lint failed
            """
        )

        self.assertEqual(summary["suggested_fix_category"], "lint_error")
        self.assertIn("ESLint", summary["error_message"])

    def test_analyze_workflow_run_uses_failing_step(self) -> None:
        reference = parse_run_url("https://github.com/acme/widgets/actions/runs/987")
        client = FakeClient(
            jobs=[
                {
                    "id": 10,
                    "name": "test",
                    "status": "completed",
                    "conclusion": "failure",
                    "steps": [
                        {"name": "Install", "conclusion": "success"},
                        {"name": "Run tests", "conclusion": "failure"},
                    ],
                }
            ],
            logs={10: "FAILED tests/test_api.py::test_user - AssertionError: boom"},
        )

        summary = analyze_workflow_run(reference, client)

        self.assertEqual(client.requested, ("acme", "widgets", "987"))
        self.assertEqual(summary["failing_step_name"], "Run tests")
        self.assertEqual(summary["suggested_fix_category"], "test_failure")

    def test_analyze_workflow_run_handles_no_failed_jobs(self) -> None:
        reference = parse_run_url("https://github.com/acme/widgets/actions/runs/987")
        client = FakeClient(
            jobs=[
                {
                    "id": 10,
                    "name": "test",
                    "status": "completed",
                    "conclusion": "success",
                    "steps": [{"name": "Run tests", "conclusion": "success"}],
                }
            ],
            logs={},
        )

        summary = analyze_workflow_run(reference, client)

        self.assertEqual(summary["error_message"], "No failed workflow job found")
        self.assertEqual(summary["suggested_fix_category"], "unknown")

    def test_cli_payload_is_json_serializable(self) -> None:
        summary = parse_failure_log("Build failed with error TS1005: ';' expected")

        encoded = json.dumps(summary)

        self.assertIn("build_error", encoded)


if __name__ == "__main__":
    unittest.main()
