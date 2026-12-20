"""Blind runs: nothing around a workspace may tell the subject what is tested.

The rules come from spike 001: Claude Code loads instruction files from every
parent directory and from the profile, and a CLAUDE.md silences an AGENTS.md.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from pathlib import Path

# What Claude Code loads from the directories above a workspace.
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", ".claude/AGENTS.md", ".claude/CLAUDE.md")
# What silences an AGENTS.md wherever it lies in a workspace.
SHADOWING_FILES = ("CLAUDE.md", "CLAUDE.local.md")


@dataclass(frozen=True)
class RunArea:
    """One run's parent directory, with the subject's workspace and its empty profile."""

    directory: Path
    workspace: Path
    profile: Path


def create_run_area(base: Path) -> RunArea:
    """Make a parent directory of its own for one run; the workspace is left for the variant's files."""
    directory = base.resolve() / _neutral_name()
    profile = directory / _neutral_name()
    profile.mkdir(parents=True)
    return RunArea(directory=directory, workspace=directory / _neutral_name(), profile=profile)


def _neutral_name() -> str:
    return secrets.token_hex(4)


def instruction_files_above(directory: Path) -> list[Path]:
    return [
        parent / name
        for parent in directory.resolve().parents
        for name in INSTRUCTION_FILES
        if (parent / name).is_file()
    ]


def shadowing_files_in(workspace: Path) -> list[Path]:
    return sorted(path for name in SHADOWING_FILES for path in workspace.rglob(name))


def blind_problems(area: RunArea, repository: Path) -> list[str]:
    """Return every reason why a session in this area would not be blind."""
    problems = []
    if repository.resolve() in area.workspace.resolve().parents:
        problems.append("the workspace lies inside the repository")
    problems += [
        f"an instruction file lies above the workspace: {path}" for path in instruction_files_above(area.workspace)
    ]
    problems += [
        f"the workspace holds {path.relative_to(area.workspace).as_posix()}, which silences AGENTS.md"
        for path in shadowing_files_in(area.workspace)
    ]
    if any(area.profile.iterdir()):
        problems.append("the profile is not empty")
    return problems
