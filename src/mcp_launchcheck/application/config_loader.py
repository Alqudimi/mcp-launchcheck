from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from ..domain.models import LaunchConfig


class ConfigLoadError(ValueError):
    """Raised when a launchcheck configuration cannot be loaded safely."""


def load_config(path: Path) -> LaunchConfig:
    """Load and validate one YAML configuration at the system boundary."""
    try:
        raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigLoadError(f"could not read config: {path}") from exc
    except yaml.YAMLError as exc:
        raise ConfigLoadError(f"invalid YAML: {path}") from exc

    if not isinstance(raw, dict):
        raise ConfigLoadError("configuration root must be a YAML mapping")

    try:
        return LaunchConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigLoadError(f"invalid configuration: {exc}") from exc
