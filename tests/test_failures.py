from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from mcp_launchcheck.adapters.probes import validate_http_target
from mcp_launchcheck.application.check_service import run_check
from mcp_launchcheck.application.config_loader import load_config


def write_config(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "launchcheck.yml"
    path.write_text(body, encoding="utf-8")
    return path


def test_timeout_is_classified(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        """schema_version: 1
name: timeout
transport:
  kind: stdio
  argv: [python, -c, 'import time; time.sleep(2)']
  cwd: .
  timeout_seconds: 0.1
policy:
  allow_exec: true
""",
    )
    result = run_check(load_config(path), tmp_path)
    assert any(check.code == "PROCESS_TIMEOUT" for check in result.checks)


def test_path_escape_is_rejected(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        """schema_version: 1
name: escape
transport:
  kind: stdio
  argv: [python]
  cwd: ../
policy:
  allow_exec: true
""",
    )
    result = run_check(load_config(path), tmp_path)
    assert any(check.code == "INVALID_WORKING_DIRECTORY" for check in result.checks)


def test_http_target_rejects_private_resolved_address() -> None:
    with patch("mcp_launchcheck.adapters.probes.socket.getaddrinfo") as getaddrinfo:
        getaddrinfo.return_value = [(2, 1, 6, "", ("10.0.0.8", 80))]
        assert validate_http_target("http://service.internal/mcp") is not None


def test_http_target_rejects_unresolvable_hostname() -> None:
    with patch(
        "mcp_launchcheck.adapters.probes.socket.getaddrinfo",
        side_effect=OSError("temporary failure"),
    ):
        assert validate_http_target("https://example.invalid/mcp") == (
            "HTTP target hostname could not be resolved"
        )


def test_http_target_accepts_public_resolved_address() -> None:
    with patch("mcp_launchcheck.adapters.probes.socket.getaddrinfo") as getaddrinfo:
        getaddrinfo.return_value = [(2, 1, 6, "", ("93.184.216.34", 80))]
        assert validate_http_target("https://example.com/mcp") is None


def test_network_is_denied_by_default(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        """schema_version: 1
name: network
transport:
  kind: http
  url: http://127.0.0.1:9/mcp
policy:
  allow_network: false
""",
    )
    result = run_check(load_config(path), tmp_path)
    assert any(check.code == "NETWORK_NOT_ALLOWED" for check in result.checks)
