"""Privacy: no path that could name a person reaches a run record."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path


def redact(value, private: Mapping[str, str]):
    """Replace every private path in every text of a record by its placeholder."""
    if isinstance(value, str):
        return _redact_text(value, private)
    if isinstance(value, dict):
        return {key: redact(item, private) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item, private) for item in value]
    return value


def redact_files(directory: Path, private: Mapping[str, str]) -> None:
    """Do the same for every text file below a directory."""
    for path in (path for path in directory.rglob("*") if path.is_file()):
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        redacted = _redact_text(text, private)
        if redacted != text:
            path.write_text(redacted, encoding="utf-8")


def _redact_text(text: str, private: Mapping[str, str]) -> str:
    for path in sorted(private, key=len, reverse=True):
        text = text.replace(path, private[path])
    return text
