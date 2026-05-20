"""Command-line interface for parsing GitHub Actions failures."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Sequence

from gha_log_parser.github import GitHubActionsClient, GitHubClientError
from gha_log_parser.parser import WorkflowRunReference, analyze_workflow_run, parse_run_url


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="gha-log-parser",
        description="Extract a structured failure summary from a GitHub Actions run URL.",
    )
    parser.add_argument("run_url", help="GitHub Actions run URL")
    parser.add_argument(
        "--token",
        default=os.getenv("GITHUB_TOKEN"),
        help="GitHub API token. Defaults to GITHUB_TOKEN.",
    )
    parser.add_argument(
        "--api-base",
        default="https://api.github.com",
        help="GitHub API base URL. Defaults to public GitHub.",
    )
    parser.add_argument(
        "--pretty",
        action="store_true",
        help="Pretty-print JSON output.",
    )
    return parser


def run(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    args = build_parser().parse_args(argv)

    try:
        reference = parse_run_url(args.run_url)
        client = GitHubActionsClient(api_base=args.api_base, token=args.token)
        summary = analyze_workflow_run(reference, client)
    except (ValueError, GitHubClientError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    payload = _summary_payload(reference, summary)
    indent = 2 if args.pretty else None
    print(json.dumps(payload, indent=indent, sort_keys=bool(indent)))
    return 0


def _summary_payload(reference: WorkflowRunReference, summary: dict[str, str]) -> dict[str, str]:
    """Combine URL metadata and parsed failure details for JSON output."""
    payload = {
        "run_url": reference.url,
        "repository": f"{reference.owner}/{reference.repo}",
        "run_id": reference.run_id,
    }
    payload.update(summary)
    return payload


def main() -> None:
    """Console script entry point."""
    raise SystemExit(run())


if __name__ == "__main__":
    main()
