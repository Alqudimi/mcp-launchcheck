from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TransportKind(StrEnum):
    STDIO = "stdio"
    HTTP = "http"


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class CheckStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    SKIP = "skip"


class TransportConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: TransportKind
    argv: list[str] = Field(default_factory=list)
    url: str | None = None
    cwd: str = "."
    env_required: list[str] = Field(default_factory=list, alias="env_required")
    headers_env: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: float = Field(default=5.0, gt=0, le=60)
    max_output_bytes: int = Field(default=1_048_576, gt=0, le=10_485_760)

    @field_validator("argv")
    @classmethod
    def validate_argv(cls, value: list[str]) -> list[str]:
        if any(not item.strip() for item in value):
            raise ValueError("argv entries must not be empty")
        return value

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith(("http://", "https://")):
            raise ValueError("url must start with http:// or https://")
        return value


class PolicyConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allow_exec: bool = False
    allow_network: bool = False
    redact_patterns: list[str] = Field(
        default_factory=lambda: ["TOKEN", "KEY", "SECRET", "PASSWORD", "AUTH"]
    )


class ReportConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    directory: str = ".launchcheck/runs"
    formats: list[Literal["terminal", "json", "sarif"]] = Field(default_factory=list)


class LaunchConfig(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    schema_version: int = Field(default=1, ge=1, le=1)
    name: str = Field(min_length=1, max_length=120)
    transport: TransportConfig
    policy: PolicyConfig = Field(default_factory=PolicyConfig)
    reports: ReportConfig = Field(default_factory=ReportConfig)


class CheckResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    status: CheckStatus
    severity: Severity
    phase: str
    message: str
    evidence_refs: list[str] = Field(default_factory=list)
    remediation: str | None = None


class RunResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    status: Literal["PASS", "FAIL"]
    target: str
    checks: list[CheckResult]
    bundle_path: Path | None = None


class EnvironmentSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: str
    python: str
    cwd: str
    executable: str
    available_commands: dict[str, bool]
    available_environment_names: list[str]
