# Contributing

Thank you for contributing to `mcp-launchcheck`. The project values small, reviewable changes that improve diagnosis without weakening safety defaults.

## Local setup

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
```

Before opening a pull request, run:

```bash
pytest -q
ruff check src tests
ruff format --check src tests
mypy src
python -m build
```

Every new reason code must include a passing, failing, and boundary test where applicable. Changes to the evidence schema require a documented migration note. Do not add network calls, automatic `tools/call`, shell strings, or secret values to fixtures.

## Pull requests

Explain the user problem, the safety boundary, the evidence produced, and the tests that demonstrate the behavior. Keep commits focused and avoid unrelated formatting churn.
