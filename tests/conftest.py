"""Shared test helpers: build a small evaluation on disk."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from aaevals.blind import instruction_files_above
from aaevals.definition import load_evaluation
from aaevals.harness import SessionResult, Usage
from aaevals.series import conduct_next, load_series, plan_series

STATEMENT = """\
id = "S-900"
category = "Format"
kind = "comparison"
title = "One file vs. two files"
practice = "Keep a fact in one file instead of two."

[[contexts]]
name = "Handbook"
mechanism = "One file needs one edit; two files need two."
"""

EVALUATION = """\
id = "S-900-E01"
statement = "S-900"
context = "Handbook"
title = "Change the colour"

[task]
prompt = "The door is now green instead of red. Update the documentation."

[variants.single]
title = "One file"
documents = ["handbook.md"]

[variants.double]
title = "Two files"
documents = ["handbook.md", "manual.md"]

[check]
kind = "facts"
must_contain = ['\\bgreen door\\b']
must_not_contain = ['\\bred door\\b']
"""


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A repository with one statement and one valid evaluation."""
    write(tmp_path / "statements" / "S-900.toml", STATEMENT)
    evaluation = tmp_path / "evaluations" / "S-900-E01-change-the-colour"
    write(evaluation / "evaluation.toml", EVALUATION)
    write(evaluation / "variants" / "single" / "handbook.md", "# Handbook\n\nThe house has a red door.\n")
    write(evaluation / "variants" / "double" / "handbook.md", "# Handbook\n\nThe house has a red door.\n")
    write(evaluation / "variants" / "double" / "manual.md", "# Manual\n\nPaint the red door every year.\n")
    write(evaluation / "reference" / "single" / "handbook.md", "# Handbook\n\nThe house has a green door.\n")
    write(evaluation / "reference" / "double" / "handbook.md", "# Handbook\n\nThe house has a green door.\n")
    write(evaluation / "reference" / "double" / "manual.md", "# Manual\n\nPaint the green door every year.\n")
    return tmp_path


@pytest.fixture
def evaluation_directory(repository: Path) -> Path:
    return repository / "evaluations" / "S-900-E01-change-the-colour"


USAGE = Usage(
    input_tokens=4,
    cache_creation_input_tokens=7260,
    cache_read_input_tokens=30862,
    output_tokens=182,
    cost_usd=0.0019,
    turns=2,
    duration_ms=2018,
)

SOLVED = {
    "handbook.md": "# Handbook\n\nThe house has a green door.\n",
    "manual.md": "# Manual\n\nPaint the green door every year.\n",
}

# Enough for the variant with one file, too little for the variant with two.
HALF_SOLVED = {"handbook.md": SOLVED["handbook.md"]}


class FakeHarness:
    """A subject that edits the workspace as told, and remembers what it was given.

    It is the only fake in the tests: it stands for the subject's session.
    Like a real subject it was once denied a look at its parent directory.
    """

    def __init__(
        self,
        edits: dict[str, str] | None = None,
        completed: bool = True,
        model: str = "example-model-1",
        usage: Usage = USAGE,
    ):
        self.edits = edits or {}
        self.completed = completed
        self.model = model
        self.usage = usage
        self.requests = []
        self.seen = {}

    @property
    def request(self):
        return self.requests[-1] if self.requests else None

    def start_session(self, request):
        self.requests.append(request)
        self.seen = {
            "workspace_files": sorted(path.name for path in request.workspace.iterdir()),
            "area_entries": sorted(path.name for path in request.workspace.parent.iterdir()),
            "profile_entries": list(request.profile.iterdir()),
            "instruction_files_above": instruction_files_above(request.workspace),
        }
        for name, text in self.edits.items():
            write(request.workspace / name, text.replace("{workspace}", str(request.workspace)))
        return SessionResult(
            completed=self.completed,
            failure=None if self.completed else "the session ended with error_during_execution",
            harness="Fake Harness",
            harness_version="1.2.3",
            model=self.model,
            models_used=(self.model,),
            usage=self.usage,
            permission_mode="acceptEdits",
            denied_actions=({"tool": "Bash", "input": {"command": f"ls {request.workspace.parent}"}},),
            active={"tools": ["Edit"], "mcp_servers": [], "skills": [], "plugins": []},
        )


def ticking_clock(start: datetime = datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)):
    """A clock that moves one minute with every look, so every run gets a time of its own."""
    moments = iter(start + timedelta(minutes=minute) for minute in range(10_000))
    return lambda: next(moments)


@pytest.fixture
def conduct_series(repository, evaluation_directory, tmp_path_factory, monkeypatch):
    """Plan a series and conduct its runs; the given subjects take the runs in turn.

    The variants take turns too: "single", "double", "single", "double", ...
    """
    monkeypatch.chdir(repository)
    base = tmp_path_factory.mktemp("elsewhere")
    clock = ticking_clock()
    results, runs = repository / "results", repository / "runs"

    def conduct(*subjects: FakeHarness, repetitions: int = 2, conducted: int | None = None) -> dict:
        series = plan_series(
            load_evaluation(evaluation_directory),
            model="some-model",
            harness="fake",
            results=results,
            repetitions=repetitions,
            clock=clock,
        )
        for position in range(len(series["runs"]) if conducted is None else conducted):
            subject = subjects[position % len(subjects)]
            conduct_next(
                series["series"], results=results, runs=runs, base=base, harnesses={"fake": lambda: subject}, clock=clock
            )
        return load_series(series["series"], results)

    return conduct
