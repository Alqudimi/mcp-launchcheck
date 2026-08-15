# Security Policy

## Scope

`mcp-launchcheck` executes explicitly configured local commands when `policy.allow_exec` is enabled. It is not a sandbox and must not be used to run untrusted code without a disposable container or VM.

## Reporting

Please do not disclose a suspected vulnerability in a public issue. Open a private security report through GitHub Security Advisories when enabled, or contact the maintainer through the repository profile with a minimal reproduction and affected version.

## Security invariants

The project aims to preserve these invariants: argv-only process execution with `shell=False`, no secret values in evidence, bounded output and timeouts, root-contained paths, no automatic MCP tool side effects, and no network upload by default.
