# Changelog

## Unreleased

- Hardened stdio probing so an empty `argv` is reported as invalid configuration instead of reaching `subprocess.run` and raising an uncaught `IndexError`.
- Added regression coverage for CLI exit boundaries, HTTP and stdio probe outcomes, bundle integrity failures, loader validation, and cleanup behavior.

## 0.1.0 — 2026-08-16

- Initial MVP for local-first MCP startup and connectivity diagnostics.
- Added typed YAML configuration, secure stdio and HTTP probes, stable reason codes, redaction, evidence bundles, manifest verification, CLI, tests, documentation, and CI configuration.
- Windows/macOS host-specific adapters, signed attestations, editor integrations, and automatic tool invocation remain unverified and out of scope for this release.
