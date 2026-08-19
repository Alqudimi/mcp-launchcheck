"""Coverage-gap suite for the CLI surface and uncovered probe/bundle/loader branches.

The 0.1.x CLI, HTTP/unreachable process paths, bundle write-failure cleanup, and
loader edge cases had no test coverage. These tests document those contracts
through the public interfaces (typer CliRunner for the CLI, direct calls for
application code) without executing untrusted targets. No network calls, shell
strings, or secret values appear in any fixture, per CONTRIBUTING.md.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest
from pydantic import ValidationError
from typer.testing import CliRunner

from mcp_launchcheck.adapters.probes import probe_http, probe_stdio, validate_static_config
from mcp_launchcheck.application.bundles import BundleError, write_bundle
from mcp_launchcheck.application.check_service import run_check
from mcp_launchcheck.application.config_loader import ConfigLoadError, load_config
from mcp_launchcheck.cli import app
from mcp_launchcheck.domain.models import (
    EnvironmentSnapshot,
    LaunchConfig,
    PolicyConfig,
    ReportConfig,
    RunResult,
    TransportConfig,
)

runner = CliRunner()


def config_text(
    *,
    kind: str = "stdio",
    argv: list[str] | None = None,
    url: str | None = None,
    env_required: list[str] | None = None,
    timeout: float = 5.0,
    allow_exec: bool = False,
    allow_network: bool = True,
    cwd: str = ".",
    redact: list[str] | None = None,
) -> str:
    transport = [f"  kind: {kind}"]
    if argv is not None:
        transport.append(f"  argv: {argv}")
    if url is not None:
        transport.append(f"  url: {url}")
    transport.append(f"  cwd: {cwd}")
    transport.append(f"  env_required: {env_required or []}")
    transport.append(f"  timeout_seconds: {timeout}")
    policy = [
        f"  allow_exec: {str(allow_exec).lower()}",
        f"  allow_network: {str(allow_network).lower()}",
    ]
    if redact is not None:
        policy.append(f"  redact_patterns: {redact}")
    reports = ["  directory: .launchcheck/runs", "  formats: [json]"]
    return (
        "schema_version: 1\n"
        "name: gap-test-server\n"
        "transport:\n" + "\n".join(transport) + "\n"
        "policy:\n" + "\n".join(policy) + "\n"
        "reports:\n" + "\n".join(reports) + "\n"
    )


def write_config(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "launchcheck.yml"
    path.write_text(body, encoding="utf-8")
    return path


def snapshot_for() -> EnvironmentSnapshot:
    return EnvironmentSnapshot(
        platform="linux",
        python="3.12",
        cwd=".",
        executable=os.environ.get("VIRTUAL_ENV", "/usr") + "/bin/python3",
        available_commands={},
        available_environment_names=[],
    )


# ---------------------------------------------------------------- CLI tests


def test_init_writes_starter_config(tmp_path: Path) -> None:
    target = tmp_path / "launchcheck.yml"
    result = runner.invoke(app, ["init", str(target)])
    assert result.exit_code == 0
    assert "created" in result.output
    text = target.read_text(encoding="utf-8")
    assert "allow_exec: false" in text
    assert "examples/fixture_server.py" in text


def test_init_refuses_to_overwrite(tmp_path: Path) -> None:
    target = tmp_path / "launchcheck.yml"
    target.write_text("existing", encoding="utf-8")
    result = runner.invoke(app, ["init", str(target)])
    assert result.exit_code != 0
    assert "already exists" in result.output


def test_check_json_emits_result(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        config_text(argv=["python", "-c", "print('ok')"], allow_exec=True),
    )
    result = runner.invoke(app, ["check", "--config", str(path), "--json"])
    assert result.exit_code == 0
    payload = result.stdout
    assert '"PASS"' in payload or '"FAIL"' in payload
    assert '"checks"' in payload


def test_check_terminal_output_and_failure_exit(tmp_path: Path) -> None:
    missing = "name-" + "x" * 40
    path = write_config(tmp_path, config_text(argv=[missing], allow_exec=True))
    result = runner.invoke(app, ["check", "--config", str(path)])
    assert result.exit_code == 4
    assert "Target:" in result.output
    assert "Status:" in result.output
    assert "COMMAND_NOT_RESOLVED" in result.output or "PROCESS_START_FAILURE" in result.output


def test_check_bad_config_is_rejected(tmp_path: Path) -> None:
    path = write_config(tmp_path, "not-a-mapping\n")
    result = runner.invoke(app, ["check", "--config", str(path)])
    assert result.exit_code != 0
    assert "must be a YAML mapping" in result.output


def test_check_missing_config_is_rejected(tmp_path: Path) -> None:
    result = runner.invoke(app, ["check", "--config", str(tmp_path / "missing.yml")])
    assert result.exit_code != 0
    assert "could not read config" in result.output


def test_verify_prints_verified(tmp_path: Path) -> None:
    bundle = write_bundle(
        tmp_path,
        RunResult(target="sample", status="PASS", checks=[], bundle_path=None),
        snapshot_for(),
        [],
    )
    result = runner.invoke(app, ["verify", str(bundle)])
    assert result.exit_code == 0
    assert result.output.strip() == "VERIFIED"


def test_verify_detects_tampered_bundle(tmp_path: Path) -> None:
    bundle = write_bundle(
        tmp_path,
        RunResult(target="sample", status="PASS", checks=[], bundle_path=None),
        snapshot_for(),
        [],
    )
    (bundle / "result.json").write_bytes(b"tampered content")
    result = runner.invoke(app, ["verify", str(bundle)])
    assert result.exit_code == 4
    assert result.output.strip() == "FAILED"


def test_verify_missing_bundle_is_rejected(tmp_path: Path) -> None:
    result = runner.invoke(app, ["verify", str(tmp_path / "no-such-bundle")])
    assert result.exit_code == 2


def test_verify_no_manifest_is_rejected(tmp_path: Path) -> None:
    empty = tmp_path / "no-manifest"
    empty.mkdir()
    result = runner.invoke(app, ["verify", str(empty)])
    assert result.exit_code == 2
    assert "manifest does not exist" in result.output


def test_check_bundle_path_appears_in_output(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        config_text(argv=["python", "-c", "import sys; sys.exit(0)"], allow_exec=True),
    )
    result = runner.invoke(app, ["check", "--config", str(path)])
    assert result.exit_code == 0
    assert "Bundle:" in result.output


# ------------------------------------------------------ probe gaps


def test_probe_stdio_start_failure(tmp_path: Path) -> None:
    config = LaunchConfig(
        schema_version=1,
        name="start-fail",
        transport=TransportConfig(
            kind="stdio",
            argv=["/definitely-not-present/" + "x" * 20],
            cwd=str(tmp_path),
            env_required=["PATH"],
            timeout_seconds=5.0,
            max_output_bytes=1_048_576,
        ),
        policy=PolicyConfig(allow_exec=True, allow_network=False),
        reports=ReportConfig(directory=str(tmp_path / "runs"), formats=["json"]),
    )
    checks = probe_stdio(config, tmp_path)
    assert any(check.code == "PROCESS_START_FAILURE" for check in checks)


def test_probe_stdio_exit_failure(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        config_text(argv=["python", "-c", "import sys; sys.exit(7)"], allow_exec=True),
    )
    result = run_check(load_config(path), tmp_path)
    assert any(check.code == "PROCESS_EXIT_FAILURE" for check in result.checks)
    exit_failure = next(check for check in result.checks if check.code == "PROCESS_EXIT_FAILURE")
    assert "7" in exit_failure.message


def test_probe_stdio_redaction_on_exit_failure(tmp_path: Path) -> None:
    config = LaunchConfig(
        schema_version=1,
        name="redact-stderr",
        transport=TransportConfig(
            kind="stdio",
            argv=[
                "python",
                "-c",
                "import sys; print('api-key secret-value', file=sys.stderr); sys.exit(1)",
            ],
            cwd=str(tmp_path),
            env_required=["PATH"],
            timeout_seconds=5.0,
            max_output_bytes=1_048_576,
        ),
        policy=PolicyConfig(
            allow_exec=True,
            allow_network=False,
            redact_patterns=["api-key"],
        ),
        reports=ReportConfig(directory=str(tmp_path / "runs"), formats=["json"]),
    )
    checks = probe_stdio(config, tmp_path)
    exit_failure = next(check for check in checks if check.code == "PROCESS_EXIT_FAILURE")
    assert "[REDACTED_LINE]" in exit_failure.message


def test_probe_http_unreachable(tmp_path: Path) -> None:
    config = LaunchConfig(
        schema_version=1,
        name="http-unreachable",
        transport=TransportConfig(
            kind="http",
            url="http://127.0.0.1:1/none",
            cwd=str(tmp_path),
            env_required=[],
            timeout_seconds=0.2,
            max_output_bytes=1_048_576,
        ),
        policy=PolicyConfig(allow_exec=False, allow_network=True),
        reports=ReportConfig(directory=str(tmp_path / "runs"), formats=["json"]),
    )
    checks = probe_http(config)
    assert any(check.code == "HTTP_UNREACHABLE" for check in checks)


def test_probe_http_reachable_server(tmp_path: Path) -> None:
    import http.server
    import socket
    import threading

    free = socket.socket()
    free.bind(("127.0.0.1", 0))
    port = free.getsockname()[1]
    free.close()

    class OkHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):  # keep the test output clean
            return None

    server = http.server.HTTPServer(("127.0.0.1", port), OkHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        config = LaunchConfig(
            schema_version=1,
            name="http-ok",
            transport=TransportConfig(
                kind="http",
                url=f"http://127.0.0.1:{port}/",
                cwd=str(tmp_path),
                env_required=[],
                timeout_seconds=2.0,
                max_output_bytes=1_048_576,
            ),
            policy=PolicyConfig(allow_exec=False, allow_network=True),
            reports=ReportConfig(directory=str(tmp_path / "runs"), formats=["json"]),
        )
        checks = probe_http(config)
        assert any(check.code == "HTTP_REACHABLE" for check in checks)
        reachable = next(check for check in checks if check.code == "HTTP_REACHABLE")
        assert reachable.status.value == "pass"
    finally:
        server.shutdown()


def test_probe_http_url_missing_when_network_allowed(tmp_path: Path) -> None:
    config = LaunchConfig(
        schema_version=1,
        name="http-no-url",
        transport=TransportConfig(
            kind="http",
            url=None,
            cwd=str(tmp_path),
            env_required=[],
            timeout_seconds=2.0,
            max_output_bytes=1_048_576,
        ),
        policy=PolicyConfig(allow_exec=False, allow_network=True),
        reports=ReportConfig(directory=str(tmp_path / "runs"), formats=["json"]),
    )
    checks = probe_http(config)
    assert any(check.code == "HTTP_URL_MISSING" for check in checks)


def test_probe_http_ignores_non_http_transport(tmp_path: Path) -> None:
    config = LaunchConfig(
        schema_version=1,
        name="stdio-probe",
        transport=TransportConfig(
            kind="stdio",
            argv=["true"],
            cwd=str(tmp_path),
            env_required=["PATH"],
            timeout_seconds=2.0,
            max_output_bytes=1_048_576,
        ),
        policy=PolicyConfig(allow_exec=True, allow_network=True),
        reports=ReportConfig(directory=str(tmp_path / "runs"), formats=["json"]),
    )
    assert probe_http(config) == []


def test_probe_stdio_missing_argv_is_validated(tmp_path: Path) -> None:
    """An empty argv must be classified statically instead of crashing the probe.

    A bare empty argv reaching the process probe would raise an uncaught
    IndexError; the validation stage must catch it and emit COMMAND_MISSING
    before any process is started (secure default: no execution happens).
    """
    path = write_config(
        tmp_path,
        config_text(argv=[], allow_exec=True),
    )
    config = load_config(path)
    static = validate_static_config(config, tmp_path)
    assert any(check.code == "COMMAND_MISSING" for check in static)
    assert all(check.code != "PROCESS_START_FAILURE" for check in static)


# --------------------------------------------------- bundles / loader gaps


def test_write_bundle_cleans_up_on_failure(tmp_path: Path) -> None:
    """A write failure inside the bundle must raise BundleError without leaving
    partial files behind in the run directory."""
    with mock.patch.object(Path, "write_bytes", side_effect=OSError("disk full")):
        target = tmp_path / "runs"
        with pytest.raises(BundleError):
            write_bundle(
                target,
                RunResult(target="sample", status="PASS", checks=[], bundle_path=None),
                snapshot_for(),
                [],
            )
    # The atomic writer uses a hidden temporary directory; on failure it must be
    # removed so that an interrupted run leaves no orphaned evidence.
    left_over = [child.name for child in target.glob(".*") if child.is_dir()]
    assert left_over == []
    assert not any(child.name.endswith(".tmp") for child in target.iterdir())


def test_verify_bundle_missing_file_in_manifest(tmp_path: Path) -> None:
    """A manifest entry whose file cannot be read must surface as BundleError.

    The verifier iterates manifest entries in text order; result.json sorts
    before environment.json, so a missing environment.json would first hit the
    missing-file line only when it sorts last. This test asserts the contract
    by replacing the manifest with a single entry pointing at an absent file.
    """
    from mcp_launchcheck.application.bundles import verify_bundle

    bundle = write_bundle(
        tmp_path,
        RunResult(target="sample", status="PASS", checks=[], bundle_path=None),
        snapshot_for(),
        [],
    )
    (bundle / "manifest.sha256").write_text("0" * 64 + "  missing-file.txt\n", encoding="utf-8")
    with pytest.raises(BundleError):
        verify_bundle(bundle)


def test_load_config_yaml_syntax_error(tmp_path: Path) -> None:
    path = tmp_path / "broken.yml"
    path.write_text("list:\n  - [unclosed\n", encoding="utf-8")
    with pytest.raises(ConfigLoadError):
        load_config(path)


def test_load_config_unreadable(tmp_path: Path) -> None:
    path = tmp_path / "locked.yml"
    path.write_text("schema_version: 1\n", encoding="utf-8")
    path.chmod(0o000)
    try:
        with pytest.raises(ConfigLoadError):
            load_config(path)
    finally:
        path.chmod(0o644)


# --------------------------------------------------------- model validators


def test_blank_argv_entry_is_rejected() -> None:
    with pytest.raises(ValidationError):
        TransportConfig(
            kind="stdio",
            argv=["python", "  "],
            cwd=".",
            env_required=["PATH"],
            timeout_seconds=5.0,
            max_output_bytes=1_048_576,
        )


def test_non_http_url_is_rejected() -> None:
    with pytest.raises(ValidationError):
        TransportConfig(
            kind="http",
            url="ftp://example/mcp",
            cwd=".",
            env_required=[],
            timeout_seconds=5.0,
            max_output_bytes=1_048_576,
        )


def test_valid_https_url_is_accepted() -> None:
    config = TransportConfig(
        kind="http",
        url="https://example.com/mcp",
        cwd=".",
        env_required=[],
        timeout_seconds=5.0,
        max_output_bytes=1_048_576,
    )
    assert config.url == "https://example.com/mcp"


# ------------------------------------------------------ remaining gaps


def test_probe_http_sends_header_from_environment(tmp_path: Path) -> None:
    import http.server
    import socket
    import threading

    received_headers: dict[str, str] = {}

    free = socket.socket()
    free.bind(("127.0.0.1", 0))
    port = free.getsockname()[1]
    free.close()

    class HeaderHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            received_headers.update(dict(self.headers))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):  # keep the test output clean
            return None

    server = http.server.HTTPServer(("127.0.0.1", port), HeaderHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        env_key = "LAUNCHCHECK_TEST_HEADER_" + "x" * 4
        with mock.patch.dict(os.environ, {env_key: "probe-header-value"}, clear=False):
            config = LaunchConfig(
                schema_version=1,
                name="http-headers",
                transport=TransportConfig(
                    kind="http",
                    url=f"http://127.0.0.1:{port}/",
                    cwd=str(tmp_path),
                    env_required=[],
                    headers_env={"Authorization": env_key},
                    timeout_seconds=2.0,
                    max_output_bytes=1_048_576,
                ),
                policy=PolicyConfig(allow_exec=False, allow_network=True),
                reports=ReportConfig(directory=str(tmp_path / "runs"), formats=["json"]),
            )
            checks = probe_http(config)
            assert any(check.code == "HTTP_REACHABLE" for check in checks)
            # urllib title-cases headers before sending them over the wire.
            assert received_headers.get("Authorization") == "probe-header-value"
    finally:
        server.shutdown()


def test_redaction_keeps_clean_lines(tmp_path: Path) -> None:
    from mcp_launchcheck.adapters.probes import _redact

    output = _redact(b"normal output line\nalso clean", [])
    assert output == "normal output line\nalso clean"


def test_disabled_policy_still_records_policy_failures(tmp_path: Path) -> None:
    """When the secure defaults block both transports, the run must report
    explicit policy failures instead of an empty result set. The defensive
    NO_PROBE_EXECUTED branch in the service only fires when validation also
    produced no findings, which the static stage prevents for both supported
    transports — this test documents that contract end to end."""
    path = write_config(
        tmp_path,
        config_text(kind="stdio", argv=["true"], allow_exec=False, allow_network=False),
    )
    result = run_check(load_config(path), tmp_path)
    assert any(check.code == "EXECUTION_NOT_ALLOWED" for check in result.checks)
    assert result.status == "FAIL"


def test_load_config_validation_error(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        """schema_version: 2
name: bad
transport:
  kind: http
  url: http://127.0.0.1:9/mcp
""",
    )
    with pytest.raises(ConfigLoadError):
        load_config(path)


# ----------------------------------------------------------- residual gaps


def test_probe_http_records_error_status_codes(tmp_path: Path) -> None:
    """An HTTP error response (4xx/5xx) must be recorded with its exact status.

    Status codes below 500 still count as reachable endpoints (the MCP host may
    return 404 for the root path while serving the endpoint elsewhere); server
    errors are classified as transport failures.
    """
    from urllib.error import HTTPError

    http_error = HTTPError(
        url="http://127.0.0.1:9/mcp",
        code=503,
        msg="Service Unavailable",
        hdrs=None,
        fp=None,
    )

    from mcp_launchcheck.adapters import probes

    with mock.patch.object(probes, "urlopen", side_effect=http_error):
        config = LaunchConfig(
            schema_version=1,
            name="http-server-error",
            transport=TransportConfig(
                kind="http",
                url="http://127.0.0.1:9/mcp",
                cwd=str(tmp_path),
                env_required=[],
                timeout_seconds=2.0,
                max_output_bytes=1_048_576,
            ),
            policy=PolicyConfig(allow_exec=False, allow_network=True),
            reports=ReportConfig(directory=str(tmp_path / "runs"), formats=["json"]),
        )
        checks = probes.probe_http(config)
        reachable = next(check for check in checks if check.code == "HTTP_REACHABLE")
        assert reachable.status.value == "fail"
        assert "503" in reachable.message


def test_cli_module_entrypoint_invokes_app() -> None:
    """The module-level entrypoint must launch the typer application."""
    completed = subprocess.run(
        [sys.executable, "-m", "mcp_launchcheck.cli", "--help"],
        capture_output=True,
        check=True,
        text=True,
    )
    assert "Safe" in completed.stdout or "launchcheck" in completed.stdout.lower()
