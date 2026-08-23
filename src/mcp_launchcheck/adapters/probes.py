from __future__ import annotations

import ipaddress
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from ..domain.models import (
    CheckResult,
    CheckStatus,
    EnvironmentSnapshot,
    LaunchConfig,
    Severity,
)


def environment_snapshot(config: LaunchConfig) -> EnvironmentSnapshot:
    commands = set(config.transport.argv[:1])
    available = {command: shutil.which(command) is not None for command in commands if command}
    return EnvironmentSnapshot(
        platform=platform.platform(),
        python=sys.version.split()[0],
        cwd=str(Path.cwd()),
        executable=sys.executable,
        available_commands=available,
        available_environment_names=sorted(os.environ),
    )


def validate_static_config(config: LaunchConfig, root: Path) -> list[CheckResult]:
    checks: list[CheckResult] = []
    transport = config.transport
    if transport.kind.value == "stdio":
        if not transport.argv:
            checks.append(
                CheckResult(
                    code="COMMAND_MISSING",
                    status=CheckStatus.FAIL,
                    severity=Severity.ERROR,
                    phase="validate",
                    message="stdio transport requires a non-empty argv list",
                    remediation="Set transport.argv to an executable and explicit arguments.",
                )
            )
        elif not config.policy.allow_exec:
            checks.append(
                CheckResult(
                    code="EXECUTION_NOT_ALLOWED",
                    status=CheckStatus.FAIL,
                    severity=Severity.ERROR,
                    phase="policy",
                    message="stdio execution is disabled by secure default",
                    remediation="Set policy.allow_exec: true only for a trusted local target.",
                )
            )

        cwd = (root / transport.cwd).resolve()
        if not cwd.is_dir() or not _inside(cwd, root.resolve()):
            checks.append(
                CheckResult(
                    code="INVALID_WORKING_DIRECTORY",
                    status=CheckStatus.FAIL,
                    severity=Severity.ERROR,
                    phase="validate",
                    message="working directory is missing or outside the configuration root",
                    remediation="Choose an existing directory inside the checkout root.",
                )
            )

        executable = transport.argv[0] if transport.argv else ""
        if executable and shutil.which(executable) is None and not Path(executable).is_file():
            checks.append(
                CheckResult(
                    code="COMMAND_NOT_RESOLVED",
                    status=CheckStatus.FAIL,
                    severity=Severity.ERROR,
                    phase="resolve",
                    message=f"{executable!r} is not resolvable in the current host environment",
                    evidence_refs=["environment.command_lookup"],
                    remediation="Use an executable available to the MCP host or an absolute path.",
                )
            )

    for name in transport.env_required:
        if name not in os.environ:
            checks.append(
                CheckResult(
                    code="ENVIRONMENT_NAME_MISSING",
                    status=CheckStatus.FAIL,
                    severity=Severity.ERROR,
                    phase="environment",
                    message=f"required environment variable {name!r} is not set",
                    evidence_refs=["environment.variable_names"],
                    remediation=f"Define {name} in the same environment used by the MCP host.",
                )
            )

    if transport.kind.value == "http" and not config.policy.allow_network:
        checks.append(
            CheckResult(
                code="NETWORK_NOT_ALLOWED",
                status=CheckStatus.FAIL,
                severity=Severity.ERROR,
                phase="policy",
                message="HTTP probing is disabled by secure default",
                remediation="Set policy.allow_network: true for a trusted endpoint.",
            )
        )

    return checks


def probe_stdio(config: LaunchConfig, root: Path) -> list[CheckResult]:
    if config.transport.kind.value != "stdio" or not config.policy.allow_exec:
        return []
    cwd = (root / config.transport.cwd).resolve()
    try:
        completed = subprocess.run(
            config.transport.argv,
            cwd=cwd,
            env=_safe_environment(config),
            shell=False,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=config.transport.timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return [
            CheckResult(
                code="PROCESS_TIMEOUT",
                status=CheckStatus.FAIL,
                severity=Severity.ERROR,
                phase="process",
                message="target did not exit within the configured timeout",
                remediation="Check startup dependencies and increase timeout only when justified.",
            )
        ]
    except OSError as exc:
        return [
            CheckResult(
                code="PROCESS_START_FAILURE",
                status=CheckStatus.FAIL,
                severity=Severity.ERROR,
                phase="process",
                message=f"target could not be started: {exc.__class__.__name__}",
                remediation="Run the exact argv in the same host environment and inspect paths.",
            )
        ]

    stderr = _redact(completed.stderr, config.policy.redact_patterns)
    if completed.returncode != 0:
        return [
            CheckResult(
                code="PROCESS_EXIT_FAILURE",
                status=CheckStatus.FAIL,
                severity=Severity.ERROR,
                phase="process",
                message=f"target exited with code {completed.returncode}; stderr={stderr[:500]!r}",
                evidence_refs=["process.stderr.redacted"],
                remediation=(
                    "Inspect the redacted stderr and run the command in the host environment."
                ),
            )
        ]
    return [
        CheckResult(
            code="PROCESS_START_OK",
            status=CheckStatus.PASS,
            severity=Severity.INFO,
            phase="process",
            message="target process started and exited cleanly",
        )
    ]


def probe_http(config: LaunchConfig) -> list[CheckResult]:
    if config.transport.kind.value != "http" or not config.policy.allow_network:
        return []
    if not config.transport.url:
        return [
            CheckResult(
                code="HTTP_URL_MISSING",
                status=CheckStatus.FAIL,
                severity=Severity.ERROR,
                phase="transport",
                message="HTTP transport requires a URL",
                remediation="Set transport.url to the MCP endpoint.",
            )
        ]
    headers = {
        key: os.environ[name]
        for key, name in config.transport.headers_env.items()
        if name in os.environ
    }
    target_error = validate_http_target(config.transport.url)
    if target_error:
        return [
            CheckResult(
                code="HTTP_TARGET_BLOCKED",
                status=CheckStatus.FAIL,
                severity=Severity.ERROR,
                phase="transport",
                message=target_error,
                remediation=(
                    "Use a public HTTP(S) endpoint or explicitly review the target network policy."
                ),
            )
        ]

    request = Request(config.transport.url, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=config.transport.timeout_seconds) as response:
            status = response.status
    except HTTPError as exc:
        status = exc.code
    except (URLError, TimeoutError):
        return [
            CheckResult(
                code="HTTP_UNREACHABLE",
                status=CheckStatus.FAIL,
                severity=Severity.ERROR,
                phase="transport",
                message="HTTP endpoint could not be reached within the timeout",
                remediation="Check URL, DNS, network policy, and endpoint availability.",
            )
        ]
    return [
        CheckResult(
            code="HTTP_REACHABLE",
            status=CheckStatus.PASS if status < 500 else CheckStatus.FAIL,
            severity=Severity.INFO if status < 500 else Severity.ERROR,
            phase="transport",
            message=f"HTTP endpoint responded with status {status}",
        )
    ]


def validate_http_target(url: str) -> str | None:
    """Reject HTTP targets that could turn the diagnostic into an SSRF proxy."""
    from urllib.parse import urlparse

    parsed = urlparse(url)
    hostname = parsed.hostname
    if not hostname:
        return "HTTP target has no hostname"
    try:
        addresses = {
            info[4][0]
            for info in socket.getaddrinfo(hostname, parsed.port, type=socket.SOCK_STREAM)
        }
    except (OSError, ValueError):
        return "HTTP target hostname could not be resolved"
    if not addresses:
        return "HTTP target hostname resolved to no addresses"
    for address in addresses:
        try:
            ip = ipaddress.ip_address(address)
        except ValueError:
            return "HTTP target resolved to an invalid address"
        if not ip.is_global:
            return f"HTTP target resolves to non-public address: {address}"
    return None


def _safe_environment(config: LaunchConfig) -> dict[str, str]:
    allowed = set(config.transport.env_required)
    allowed.update({"PATH", "HOME", "USER", "LANG", "PYTHONPATH", "VIRTUAL_ENV"})
    return {key: value for key, value in os.environ.items() if key in allowed}


def _redact(value: bytes, patterns: list[str]) -> str:
    text = value.decode("utf-8", errors="replace")
    lines: list[str] = []
    upper_patterns = [pattern.upper() for pattern in patterns]
    for line in text.splitlines():
        if any(pattern in line.upper() for pattern in upper_patterns):
            lines.append("[REDACTED_LINE]")
        else:
            lines.append(line)
    return "\n".join(lines)


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False
