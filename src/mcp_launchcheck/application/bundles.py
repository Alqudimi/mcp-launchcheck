from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from ..domain.models import EnvironmentSnapshot, RunResult

_BUNDLE_FILES = frozenset({"environment.json", "notes.txt", "result.json"})


class BundleError(ValueError):
    """Raised when an evidence bundle cannot be written or verified."""


def write_bundle(
    directory: Path,
    result: RunResult,
    environment: EnvironmentSnapshot,
    raw_notes: list[str],
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    run_id = f"{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:8]}"
    temporary = directory / f".{run_id}.tmp"
    final = directory / run_id
    temporary.mkdir(parents=False, exist_ok=False)
    try:
        files = {
            "result.json": _json_bytes(result.model_dump(mode="json", exclude_none=True)),
            "environment.json": _json_bytes(environment.model_dump(mode="json")),
            "notes.txt": _redact_notes(raw_notes),
        }
        for name, content in files.items():
            (temporary / name).write_bytes(content)
        manifest = "".join(
            f"{hashlib.sha256(files[name]).hexdigest()}  {name}\n" for name in sorted(files)
        ).encode()
        (temporary / "manifest.sha256").write_bytes(manifest)
        temporary.replace(final)
        return final
    except OSError as exc:
        for child in temporary.glob("*"):
            child.unlink(missing_ok=True)
        temporary.rmdir()
        raise BundleError("could not write evidence bundle") from exc


def verify_bundle(path: Path) -> bool:
    manifest = path / "manifest.sha256"
    if not manifest.is_file():
        raise BundleError(f"manifest does not exist: {manifest}")
    try:
        entries: dict[str, str] = {}
        for line in manifest.read_text(encoding="utf-8").splitlines():
            digest, name = line.split("  ", maxsplit=1)
            if name not in _BUNDLE_FILES or name in entries:
                return False
            if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
                return False
            entries[name] = digest

        if set(entries) != _BUNDLE_FILES:
            return False

        for name, digest in entries.items():
            actual = hashlib.sha256((path / name).read_bytes()).hexdigest()
            if actual != digest:
                return False
    except (OSError, ValueError) as exc:
        raise BundleError(f"invalid manifest: {manifest}") from exc
    return True


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()


def _redact_notes(notes: list[str]) -> bytes:
    output: list[str] = []
    secret_assignment = re.compile(r"(?i)(token|key|secret|password|authorization)\s*[=:].*")
    for note in notes:
        output.append("[REDACTED_LINE]" if secret_assignment.search(note) else note)
    return ("\n".join(output) + "\n").encode()
