from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcp_launchcheck.application.bundles import verify_bundle, write_bundle
from mcp_launchcheck.application.check_service import run_check
from mcp_launchcheck.application.config_loader import ConfigLoadError, load_config
from mcp_launchcheck.domain.models import EnvironmentSnapshot, RunResult


def config_text(*, allow_exec: bool = False, command: str = "definitely-missing") -> str:
    return f"""schema_version: 1
name: test-server
transport:
  kind: stdio
  argv: [{command}]
  cwd: .
  env_required: [PATH, DEFINITELY_MISSING]
policy:
  allow_exec: {str(allow_exec).lower()}
reports:
  directory: .launchcheck/runs
  formats: [json]
"""


def test_invalid_root_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "bad.yml"
    path.write_text("- not-a-mapping\n", encoding="utf-8")
    with pytest.raises(ConfigLoadError):
        load_config(path)


def test_missing_command_and_environment_are_reported(tmp_path: Path) -> None:
    config_path = tmp_path / "launchcheck.yml"
    config_path.write_text(config_text(), encoding="utf-8")
    result = run_check(load_config(config_path), tmp_path)
    codes = {check.code for check in result.checks}
    assert result.status == "FAIL"
    assert "EXECUTION_NOT_ALLOWED" in codes
    assert "COMMAND_NOT_RESOLVED" in codes
    assert "ENVIRONMENT_NAME_MISSING" in codes
    assert result.bundle_path is not None
    assert verify_bundle(result.bundle_path)


def test_allowed_clean_process_passes(tmp_path: Path) -> None:
    config_path = tmp_path / "launchcheck.yml"
    config_path.write_text(config_text(allow_exec=True, command="python"), encoding="utf-8")
    result = run_check(load_config(config_path), tmp_path)
    assert result.status == "FAIL"  # the deliberate missing env name still fails
    assert any(check.code == "PROCESS_START_OK" for check in result.checks)


def test_bundle_tampering_is_detected(tmp_path: Path) -> None:
    result = RunResult(status="PASS", target="fixture", checks=[])
    environment = EnvironmentSnapshot(
        platform="test",
        python="3.12",
        cwd=".",
        executable="python",
        available_commands={},
        available_environment_names=[],
    )
    bundle = write_bundle(tmp_path, result, environment, ["TOKEN=do-not-write"])
    assert verify_bundle(bundle)
    (bundle / "notes.txt").write_text("tampered\n", encoding="utf-8")
    assert not verify_bundle(bundle)
    assert "do-not-write" not in (bundle / "notes.txt").read_text(encoding="utf-8")
    json.loads((bundle / "result.json").read_text(encoding="utf-8"))


def test_empty_manifest_is_rejected(tmp_path: Path) -> None:
    result = RunResult(status="PASS", target="fixture", checks=[])
    environment = EnvironmentSnapshot(
        platform="test",
        python="3.12",
        cwd=".",
        executable="python",
        available_commands={},
        available_environment_names=[],
    )
    bundle = write_bundle(tmp_path, result, environment, [])
    (bundle / "manifest.sha256").write_text("", encoding="utf-8")

    assert not verify_bundle(bundle)
