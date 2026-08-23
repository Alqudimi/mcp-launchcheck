from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from mcp_launchcheck.adapters import probes
from mcp_launchcheck.application.bundles import BundleError, verify_bundle, write_bundle
from mcp_launchcheck.application.check_service import run_check
from mcp_launchcheck.application.config_loader import ConfigLoadError, load_config
from mcp_launchcheck.cli import app
from mcp_launchcheck.domain.models import EnvironmentSnapshot, RunResult

runner = CliRunner()


def write_config(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "launchcheck.yml"
    path.write_text(body, encoding="utf-8")
    return path


def stdio_config(*, argv: str = "[python]", allow_exec: bool = True) -> str:
    return f"""schema_version: 1
name: fixture
transport:
  kind: stdio
  argv: {argv}
  cwd: .
policy:
  allow_exec: {str(allow_exec).lower()}
"""


def http_config(*, url: str = "http://example.test/mcp", allow_network: bool = True) -> str:
    return f"""schema_version: 1
name: endpoint
transport:
  kind: http
  url: {url}
  headers_env:
    Authorization: MCP_TOKEN
policy:
  allow_network: {str(allow_network).lower()}
"""


def test_init_writes_starter_config(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", str(tmp_path / "launchcheck.yml")])
    assert result.exit_code == 0
    assert "created" in result.stdout
    assert "allow_exec: false" in (tmp_path / "launchcheck.yml").read_text()


def test_init_refuses_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "launchcheck.yml"
    path.write_text("existing", encoding="utf-8")
    result = runner.invoke(app, ["init", str(path)])
    assert result.exit_code == 2
    assert "already exists" in result.output


def test_init_reports_missing_parent(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", str(tmp_path / "missing" / "launchcheck.yml")])
    assert result.exit_code == 1
    assert "FileNotFoundError" in result.exception.__class__.__name__


def test_check_json_returns_machine_readable_result(tmp_path: Path) -> None:
    config = write_config(tmp_path, stdio_config(allow_exec=False))
    result = runner.invoke(
        app, ["check", "--config", str(config), "--root", str(tmp_path), "--json"]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "FAIL"
    assert any(check["code"] == "EXECUTION_NOT_ALLOWED" for check in payload["checks"])


def test_check_terminal_returns_failure_exit_code(tmp_path: Path) -> None:
    config = write_config(tmp_path, stdio_config(allow_exec=False))
    result = runner.invoke(app, ["check", "--config", str(config), "--root", str(tmp_path)])
    assert result.exit_code == 4
    assert "Status: FAIL" in result.stdout


def test_check_invalid_config_returns_input_error(tmp_path: Path) -> None:
    config = write_config(tmp_path, "schema_version: [broken")
    result = runner.invoke(app, ["check", "--config", str(config), "--root", str(tmp_path)])
    assert result.exit_code == 2
    assert "invalid YAML" in result.output


def test_verify_cli_reports_valid_bundle(tmp_path: Path) -> None:
    result = RunResult(status="PASS", target="fixture", checks=[])
    environment = EnvironmentSnapshot(
        platform="test",
        python="3.12",
        cwd=".",
        executable="python",
        available_commands={},
        available_environment_names=[],
    )
    bundle = write_bundle(tmp_path / "runs", result, environment, [])
    verified = runner.invoke(app, ["verify", str(bundle)])
    assert verified.exit_code == 0
    assert verified.stdout.strip() == "VERIFIED"


def test_verify_cli_reports_tampered_bundle(tmp_path: Path) -> None:
    result = RunResult(status="PASS", target="fixture", checks=[])
    environment = EnvironmentSnapshot(
        platform="test",
        python="3.12",
        cwd=".",
        executable="python",
        available_commands={},
        available_environment_names=[],
    )
    bundle = write_bundle(tmp_path / "runs", result, environment, [])
    (bundle / "notes.txt").write_text("changed", encoding="utf-8")
    verified = runner.invoke(app, ["verify", str(bundle)])
    assert verified.exit_code == 4
    assert verified.stdout.strip() == "FAILED"


def test_verify_cli_reports_missing_manifest(tmp_path: Path) -> None:
    result = runner.invoke(app, ["verify", str(tmp_path / "missing")])
    assert result.exit_code == 2
    assert "manifest does not exist" in result.output


def test_process_start_failure_is_classified(tmp_path: Path) -> None:
    config = write_config(tmp_path, stdio_config(argv="[/definitely/missing/executable]"))
    result = run_check(load_config(config), tmp_path)
    assert any(check.code == "PROCESS_START_FAILURE" for check in result.checks)


def test_process_exit_failure_redacts_stderr(tmp_path: Path) -> None:
    config = write_config(
        tmp_path,
        stdio_config(
            argv="[python, -c, 'import sys; print(\"TOKEN=secret\", file=sys.stderr); sys.exit(3)']"
        ),
    )
    result = run_check(load_config(config), tmp_path)
    failure = next(check for check in result.checks if check.code == "PROCESS_EXIT_FAILURE")
    assert "REDACTED_LINE" in failure.message
    assert "secret" not in failure.message


def test_http_url_missing_is_classified(tmp_path: Path) -> None:
    config = write_config(tmp_path, http_config(url="null"))
    result = run_check(load_config(config), tmp_path)
    assert any(check.code == "HTTP_URL_MISSING" for check in result.checks)


def test_http_unreachable_is_classified(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = write_config(tmp_path, http_config())
    monkeypatch.setattr(
        probes, "urlopen", lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError())
    )
    result = run_check(load_config(config), tmp_path)
    assert any(check.code == "HTTP_UNREACHABLE" for check in result.checks)


def test_http_reachable_uses_environment_header(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = write_config(tmp_path, http_config())
    monkeypatch.setenv("MCP_TOKEN", "top-secret")
    seen: dict[str, object] = {}

    class Response:
        status = 200

        def __enter__(self) -> Response:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def fake_urlopen(request: object, **kwargs: object) -> Response:
        seen["request"] = request
        seen["timeout"] = kwargs["timeout"]
        return Response()

    monkeypatch.setattr(probes, "urlopen", fake_urlopen)
    result = run_check(load_config(config), tmp_path)
    assert any(check.code == "HTTP_REACHABLE" for check in result.checks)
    assert seen["timeout"] == 5.0
    assert seen["request"].header_items()[0][1] == "top-secret"  # type: ignore[union-attr]


def test_http_error_status_is_reachable_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from urllib.error import HTTPError

    config = write_config(tmp_path, http_config())
    error = HTTPError("http://example.test/mcp", 401, "unauthorized", {}, None)
    monkeypatch.setattr(probes, "urlopen", lambda *args, **kwargs: (_ for _ in ()).throw(error))
    result = run_check(load_config(config), tmp_path)
    check = next(check for check in result.checks if check.code == "HTTP_REACHABLE")
    assert check.status.value == "pass"
    assert "401" in check.message


def test_http_server_error_is_failure_with_status(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = write_config(tmp_path, http_config())

    class Response:
        status = 503

        def __enter__(self) -> Response:
            return self

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr(probes, "urlopen", lambda *args, **kwargs: Response())
    result = run_check(load_config(config), tmp_path)
    check = next(check for check in result.checks if check.code == "HTTP_REACHABLE")
    assert check.status.value == "fail"
    assert "503" in check.message


def test_empty_argv_is_rejected_without_probe(tmp_path: Path) -> None:
    config = write_config(tmp_path, stdio_config(argv="[]"))
    result = run_check(load_config(config), tmp_path)
    assert any(check.code == "COMMAND_MISSING" for check in result.checks)


def test_write_bundle_cleans_temporary_directory_on_write_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result = RunResult(status="PASS", target="fixture", checks=[])
    environment = EnvironmentSnapshot(
        platform="test",
        python="3.12",
        cwd=".",
        executable="python",
        available_commands={},
        available_environment_names=[],
    )
    original = Path.write_bytes
    calls = 0

    def fail_once(path: Path, content: bytes) -> int:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("disk full")
        return original(path, content)

    monkeypatch.setattr(Path, "write_bytes", fail_once)
    with pytest.raises(BundleError, match="could not write"):
        write_bundle(tmp_path / "runs", result, environment, [])
    assert list((tmp_path / "runs").glob(".*.tmp")) == []


def test_bundle_keeps_nonsecret_notes(tmp_path: Path) -> None:
    result = RunResult(status="PASS", target="fixture", checks=[])
    environment = EnvironmentSnapshot(
        platform="test",
        python="3.12",
        cwd=".",
        executable="python",
        available_commands={},
        available_environment_names=[],
    )
    bundle = write_bundle(tmp_path / "runs", result, environment, ["ordinary note"])
    assert verify_bundle(bundle)
    assert (bundle / "notes.txt").read_text(encoding="utf-8") == "ordinary note\n"


def test_verify_bundle_rejects_manifest_reference_to_missing_file(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "manifest.sha256").write_text("0  missing.json\n", encoding="utf-8")
    with pytest.raises(BundleError, match="invalid manifest"):
        verify_bundle(bundle)


def test_yaml_syntax_error_is_wrapped(tmp_path: Path) -> None:
    with pytest.raises(ConfigLoadError, match="invalid YAML"):
        load_config(write_config(tmp_path, "name: ["))


def test_blank_argv_entry_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigLoadError, match="invalid configuration"):
        load_config(write_config(tmp_path, stdio_config(argv="[python, '']")))


def test_non_http_url_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigLoadError, match="invalid configuration"):
        load_config(write_config(tmp_path, http_config(url="ftp://example.test")))


def test_unreadable_config_is_wrapped(tmp_path: Path) -> None:
    with pytest.raises(ConfigLoadError, match="could not read config"):
        load_config(tmp_path / "missing.yml")
