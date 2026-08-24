# mcp-launchcheck

**Diagnose MCP startup before it becomes a mystery.**

`mcp-launchcheck` is a safe, local-first CLI for diagnosing Model Context Protocol server startup and connectivity failures across real developer environments. It checks command resolution, working directories, environment boundaries, bounded process startup, HTTP reachability, and produces a redacted evidence bundle that can be verified or attached to a bug report. MCP initialize-handshake probing is planned but is not yet part of the verified 0.1.x implementation.

> It does not replace MCP Inspector, the official conformance suite, or a sandbox. It answers the earlier question: **can this target start and connect in this host environment, and can I prove what failed without leaking secrets?**

## Why it exists

MCP failures often look like protocol failures while the actual cause is an environment boundary: a command resolves in a terminal but not in the host process, a WSL workspace points at a Windows configuration, an endpoint is unreachable, or a required environment variable is absent. `mcp-launchcheck` makes those boundaries explicit and emits stable reason codes instead of a single opaque error.

## Quick start

The project requires Python 3.11 or newer.

```bash
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev]'
launchcheck init launchcheck.yml
launchcheck check --config launchcheck.yml --json
```

The secure default refuses to execute a stdio target. For a trusted local fixture only, set `policy.allow_exec: true`. Never use this option as a substitute for a sandbox when the target is untrusted.

## Configuration

```yaml
schema_version: 1
name: sample-server
transport:
  kind: stdio
  argv: [python, examples/fixture_server.py]
  cwd: .
  env_required: [PATH]
  timeout_seconds: 5
  max_output_bytes: 1048576
policy:
  allow_exec: true
  allow_network: false
reports:
  directory: .launchcheck/runs
  formats: [terminal, json]
```

For HTTP, use `transport.kind: http`, set `transport.url`, and opt in with `policy.allow_network: true`. Put header names in `headers_env`; never put token values in YAML. Each referenced environment variable must be present before probing; otherwise the run reports `AUTH_ENV_MISSING` and does not send the request.

## Output and exit codes

Each run creates `result.json`, `environment.json`, `notes.txt`, and `manifest.sha256` under `.launchcheck/runs/<run-id>`. The manifest is a local integrity check, not a cryptographic signature or non-repudiation proof.

| Exit code | Meaning |
|---:|---|
| 0 | All required checks passed |
| 2 | Invalid input or evidence bundle |
| 3 | Unsafe policy denied an operation |
| 4 | Target launch or transport failed |
| 5 | Unexpected internal failure |

Common reason codes include `COMMAND_NOT_RESOLVED`, `ENVIRONMENT_NAME_MISSING`, `AUTH_ENV_MISSING`, `INVALID_WORKING_DIRECTORY`, `PROCESS_TIMEOUT`, `PROCESS_EXIT_FAILURE`, `HTTP_UNREACHABLE`, and `BUNDLE_DIGEST_MISMATCH`.

## Security boundaries

The CLI passes arguments as an argv list with `shell=False`, limits execution time and captured output, restricts working directories to the selected root, redacts secret-like lines before persistence, and does not automatically invoke MCP tools with side effects. It is **not a sandbox**. Use a disposable container or VM for untrusted code.

Please read [SECURITY.md](SECURITY.md) before reporting a vulnerability and [docs/design.md](docs/design.md) for the threat model and architectural decisions.

## Development

```bash
python -m pytest -q
ruff check src tests
ruff format --check src tests
mypy src
python -m build
```

The project is intentionally a modular monolith. Domain models and reason codes remain independent of the CLI; adapters are bounded around subprocess, filesystem, and HTTP behavior. See [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution path.

## Project status

`mcp-launchcheck` is an early MVP. Linux and local fixture workflows are the first verified target. Windows/macOS host-specific adapters, signed attestations, and integrations with editor hosts are not yet verified.

## License

MIT. See [LICENSE](LICENSE).
