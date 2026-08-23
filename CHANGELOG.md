# Changelog

## Unreleased

- Enforce the configured `transport.max_output_bytes` budget for stdio probes across stdout and stderr, terminate noisy targets, and report `OUTPUT_LIMIT_EXCEEDED` with bounded evidence.

## 0.1.0 — 2026-08-16

- Initial MVP for local-first MCP startup and connectivity diagnostics.
- Added typed YAML configuration, secure stdio and HTTP probes, stable reason codes, redaction, evidence bundles, manifest verification, CLI, tests, documentation, and CI configuration.
- Windows/macOS host-specific adapters, signed attestations, editor integrations, and automatic tool invocation remain unverified and out of scope for this release.
