# GitHub Actions Log Parser

`gha-log-parser` reads a GitHub Actions run URL, fetches failing job logs through the GitHub API, and prints a JSON summary for CI triage.

## Installation

```bash
python3 -m pip install .
```

For private repositories or higher rate limits, set a GitHub token:

```bash
export GITHUB_TOKEN=<github-token>
```

## Usage

```bash
gha-log-parser https://github.com/octo-org/example/actions/runs/123456789
```

Pretty-print the JSON output:

```bash
gha-log-parser --pretty https://github.com/octo-org/example/actions/runs/123456789
```

Example output:

```json
{
  "run_url": "https://github.com/octo-org/example/actions/runs/123456789",
  "repository": "octo-org/example",
  "run_id": "123456789",
  "failing_step_name": "Run tests",
  "error_message": "FAILED tests/test_app.py::test_login - AssertionError: expected 200",
  "stack_trace": "tests/test_app.py:42: AssertionError: expected 200",
  "suggested_fix_category": "test_failure"
}
```

## Supported Failure Categories

- `test_failure`: pytest, Jest, and common assertion failure output
- `build_error`: TypeScript/compiler/build failures
- `lint_error`: ESLint, pylint, ruff, flake8, and style-check output
- `unknown`: fallback when the log does not match a known pattern

## Development

Create a local environment and install the package in editable mode:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e . pylint
```

Run the unit tests:

```bash
.venv/bin/python -m unittest discover -s tests
```

Run pylint:

```bash
PYLINTHOME=.pylint-cache .venv/bin/python -m pylint src/gha_log_parser tests
```

The test suite uses mocked GitHub API responses and in-memory clients, so it does not
need network access or a real GitHub token.
