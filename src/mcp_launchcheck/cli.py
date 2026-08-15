from __future__ import annotations

import json
from pathlib import Path

import typer

from .application.bundles import BundleError, verify_bundle
from .application.check_service import run_check
from .application.config_loader import ConfigLoadError, load_config
from .domain.models import RunResult

app = typer.Typer(help="Safe preflight diagnostics for MCP servers.")


@app.command()
def init(path: Path = typer.Argument(Path("launchcheck.yml"))) -> None:
    """Write a minimal safe starter configuration."""
    if path.exists():
        raise typer.BadParameter(f"file already exists: {path}")
    path.write_text(
        """schema_version: 1
name: sample-server
transport:
  kind: stdio
  argv: [python, examples/fixture_server.py]
  cwd: .
  env_required: [PATH]
  timeout_seconds: 5
  max_output_bytes: 1048576
policy:
  allow_exec: false
  allow_network: false
reports:
  directory: .launchcheck/runs
  formats: [terminal, json]
""",
        encoding="utf-8",
    )
    typer.echo(f"created {path}")


@app.command()
def check(
    config: Path = typer.Option(Path("launchcheck.yml"), "--config", "-c"),
    root: Path = typer.Option(Path("."), "--root"),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Run bounded preflight checks and write a local evidence bundle."""
    try:
        loaded = load_config(config)
        result = run_check(loaded, root.resolve())
    except (ConfigLoadError, BundleError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    if as_json:
        typer.echo(json.dumps(result.model_dump(mode="json", exclude_none=True), indent=2))
        return
    _print_terminal(result)
    raise typer.Exit(code=0 if result.status == "PASS" else 4)


@app.command()
def verify(bundle: Path = typer.Argument(...)) -> None:
    """Verify every file listed by an evidence manifest."""
    try:
        valid = verify_bundle(bundle)
    except BundleError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=2) from exc
    typer.echo("VERIFIED" if valid else "FAILED")
    raise typer.Exit(code=0 if valid else 4)


def _print_terminal(result: RunResult) -> None:
    typer.echo(f"Target: {result.target}")
    typer.echo(f"Status: {result.status}")
    for check in result.checks:
        typer.echo(f"[{check.status.value.upper()}] {check.code} — {check.message}")
        if check.remediation:
            typer.echo(f"  remediation: {check.remediation}")
    if result.bundle_path:
        typer.echo(f"Bundle: {result.bundle_path}")


if __name__ == "__main__":
    app()
