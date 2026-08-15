from __future__ import annotations

from pathlib import Path

from ..adapters.probes import (
    environment_snapshot,
    probe_http,
    probe_stdio,
    validate_static_config,
)
from ..domain.models import CheckResult, CheckStatus, LaunchConfig, RunResult, Severity
from .bundles import write_bundle


def run_check(config: LaunchConfig, root: Path) -> RunResult:
    checks: list[CheckResult] = []
    checks.extend(validate_static_config(config, root))
    checks.extend(probe_stdio(config, root))
    checks.extend(probe_http(config))
    if not checks:
        checks.append(
            CheckResult(
                code="NO_PROBE_EXECUTED",
                status=CheckStatus.FAIL,
                severity=Severity.ERROR,
                phase="application",
                message="no probe was executed for the selected transport and policy",
                remediation="Review transport kind and explicitly enable the required safe policy.",
            )
        )
    failed = any(check.status is CheckStatus.FAIL for check in checks)
    result = RunResult(
        status="FAIL" if failed else "PASS",
        target=config.name,
        checks=checks,
    )
    report_directory = (root / config.reports.directory).resolve()
    bundle = write_bundle(
        report_directory,
        result,
        environment_snapshot(config),
        [check.message for check in checks],
    )
    return result.model_copy(update={"bundle_path": bundle})
