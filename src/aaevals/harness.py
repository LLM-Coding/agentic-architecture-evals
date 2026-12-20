"""The seam between a run and the harness that hosts the subject.

A run hands over a request and gets back plain facts. Nothing of a harness's
own output format crosses this seam.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class SessionRequest:
    workspace: Path
    profile: Path
    prompt: str
    model: str
    budget_usd: float
    timeout_seconds: int


@dataclass(frozen=True)
class Usage:
    """Tokens by category: cache reads and cache writes are priced differently."""

    input_tokens: int
    cache_creation_input_tokens: int
    cache_read_input_tokens: int
    output_tokens: int
    cost_usd: float | None
    turns: int | None
    duration_ms: int | None


@dataclass(frozen=True)
class SessionResult:
    completed: bool
    failure: str | None
    harness: str
    harness_version: str | None
    model: str | None
    models_used: tuple[str, ...]
    usage: Usage | None
    permission_mode: str | None
    denied_actions: tuple[dict, ...]
    active: dict[str, list[str]]


class Harness(Protocol):
    def start_session(self, request: SessionRequest) -> SessionResult:
        """Run the subject in a fresh session and report what the harness says about it."""
        ...
