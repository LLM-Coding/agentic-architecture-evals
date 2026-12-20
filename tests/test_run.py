"""One run: blind workspace, fresh session, check, run record.

Traces: issue #5, acceptance criteria "One instruction conducts one run" and "The run is blind";
PRD measurement rules "Each run records", "Runs are isolated", "Runs are blind", "Scripts own the facts".

The harness is the only fake: it stands for the subject's session.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

import aaevals.__main__ as command_line
from aaevals.__main__ import main
from aaevals.blind import instruction_files_above
from aaevals.definition import load_evaluation
from aaevals.harness import SessionResult, Usage
from aaevals.run import NotBlindError, RunBrokenError, RunRequest, conduct_run, resolve_evaluation
from conftest import write

STARTED = datetime(2026, 12, 20, 10, 15, 0, tzinfo=timezone.utc)
USAGE = Usage(
    input_tokens=4,
    cache_creation_input_tokens=7260,
    cache_read_input_tokens=30862,
    output_tokens=182,
    cost_usd=0.0019,
    turns=2,
    duration_ms=2018,
)


class FakeHarness:
    """A subject that edits the workspace as told, and remembers what it was given."""

    def __init__(self, edits: dict[str, str] | None = None, completed: bool = True):
        self.edits = edits or {}
        self.completed = completed
        self.request = None
        self.seen = {}

    def start_session(self, request):
        self.request = request
        self.seen = {
            "workspace_files": sorted(path.name for path in request.workspace.iterdir()),
            "area_entries": sorted(path.name for path in request.workspace.parent.iterdir()),
            "profile_entries": list(request.profile.iterdir()),
            "instruction_files_above": instruction_files_above(request.workspace),
        }
        for name, text in self.edits.items():
            write(request.workspace / name, text)
        return SessionResult(
            completed=self.completed,
            failure=None if self.completed else "the session ended with error_during_execution",
            harness="Fake Harness",
            harness_version="1.2.3",
            model="example-model-1",
            models_used=("example-model-1",),
            usage=USAGE,
            permission_mode="acceptEdits",
            denied_actions=({"tool": "Bash", "input": {"command": "ls .."}},),
            active={"tools": ["Edit"], "mcp_servers": [], "skills": [], "plugins": []},
        )


SOLVED = {
    "handbook.md": "# Handbook\n\nThe house has a green door.\n",
    "manual.md": "# Manual\n\nPaint the green door every year.\n",
}


@pytest.fixture
def request_for(repository, evaluation_directory, tmp_path_factory):
    def build(variant="double", base=None):
        return RunRequest(
            evaluation=load_evaluation(evaluation_directory),
            variant=variant,
            model="some-model",
            base=base or tmp_path_factory.mktemp("elsewhere"),
            runs=repository / "runs",
            repository=repository,
        )

    return build


def test_run_of_a_subject_that_solves_the_task_is_recorded_as_pass(request_for):
    record = conduct_run(request_for(), FakeHarness(SOLVED), clock=lambda: STARTED)

    assert record["check"] == {"outcome": "pass", "violations": []}


def test_run_of_a_subject_that_does_nothing_is_recorded_as_fail(request_for):
    record = conduct_run(request_for(), FakeHarness(), clock=lambda: STARTED)

    assert record["check"]["outcome"] == "fail"
    assert record["check"]["violations"]


def test_record_names_what_was_run(request_for):
    record = conduct_run(request_for(), FakeHarness(SOLVED), clock=lambda: STARTED)

    assert record["schema"] == 1
    assert record["evaluation"] == "S-900-E01"
    assert record["statement"] == "S-900"
    assert record["variant"] == "double"
    assert record["started_at"] == "2026-12-20T10:15:00Z"
    assert record["finished_at"] == "2026-12-20T10:15:00Z"
    assert record["run"].startswith("20261220T101500Z-")


def test_record_takes_model_version_and_tokens_from_the_harness(request_for):
    record = conduct_run(request_for(), FakeHarness(SOLVED), clock=lambda: STARTED)

    assert record["subject"] == {
        "harness": "Fake Harness",
        "harness_version": "1.2.3",
        "model": "example-model-1",
        "models_used": ["example-model-1"],
        "requested_model": "some-model",
    }
    assert record["usage"] == {
        "input_tokens": 4,
        "cache_creation_input_tokens": 7260,
        "cache_read_input_tokens": 30862,
        "output_tokens": 182,
        "cost_usd": 0.0019,
        "turns": 2,
        "duration_ms": 2018,
    }
    assert record["session"] == {
        "permission_mode": "acceptEdits",
        "permission_denials": 1,
        "denied_actions": [{"tool": "Bash", "input": {"command": "ls .."}}],
        "active": {"tools": ["Edit"], "mcp_servers": [], "skills": [], "plugins": []},
    }


def test_record_and_the_subjects_files_are_stored_in_the_repository(request_for, repository):
    record = conduct_run(request_for(), FakeHarness(SOLVED), clock=lambda: STARTED)

    directory = repository / "runs" / "S-900-E01" / record["run"]
    assert json.loads((directory / "record.json").read_text()) == record
    assert (directory / "output" / "manual.md").read_text() == SOLVED["manual.md"]


def test_subject_gets_the_task_the_model_and_only_the_variants_files(request_for):
    harness = FakeHarness(SOLVED)

    conduct_run(request_for(), harness, clock=lambda: STARTED)

    assert harness.request.prompt == "The door is now green instead of red. Update the documentation."
    assert harness.request.model == "some-model"
    assert harness.seen["workspace_files"] == ["handbook.md", "manual.md"]


def test_run_is_blind(request_for, repository):
    harness = FakeHarness(SOLVED)

    record = conduct_run(request_for(), harness, clock=lambda: STARTED)

    workspace = harness.request.workspace
    assert repository not in workspace.parents
    assert harness.seen["area_entries"] == sorted([workspace.name, harness.request.profile.name])
    assert harness.seen["profile_entries"] == []
    assert harness.seen["instruction_files_above"] == []
    assert record["blind"] == {
        "workspace_outside_repository": True,
        "own_parent_directory": True,
        "no_instruction_file_above": True,
        "no_claude_md_in_workspace": True,
        "empty_profile": True,
    }


def test_nothing_of_the_run_stays_outside_the_repository(request_for):
    request, harness = request_for(), FakeHarness(SOLVED)

    conduct_run(request, harness, clock=lambda: STARTED)

    assert list(request.base.iterdir()) == []


def test_run_refuses_to_start_below_an_instruction_file(request_for, tmp_path_factory):
    below = tmp_path_factory.mktemp("below")
    write(below / "AGENTS.md", "Be kind.\n")
    request, harness = request_for(base=below / "deeper"), FakeHarness(SOLVED)

    with pytest.raises(NotBlindError, match="an instruction file lies above the workspace"):
        conduct_run(request, harness, clock=lambda: STARTED)

    assert harness.request is None


def test_run_refuses_to_start_inside_the_repository(request_for, repository):
    request, harness = request_for(base=repository / "scratch"), FakeHarness(SOLVED)

    with pytest.raises(NotBlindError, match="the workspace lies inside the repository"):
        conduct_run(request, harness, clock=lambda: STARTED)

    assert harness.request is None
    assert not (repository / "scratch").exists()


def test_run_refuses_a_variant_that_ships_claude_md(request_for, evaluation_directory):
    write(evaluation_directory / "variants" / "double" / "CLAUDE.md", "Shadows AGENTS.md.\n")
    harness = FakeHarness(SOLVED)

    with pytest.raises(NotBlindError, match="CLAUDE.md"):
        conduct_run(request_for(), harness, clock=lambda: STARTED)

    assert harness.request is None


def test_broken_session_yields_no_record(request_for, repository):
    request = request_for()

    with pytest.raises(RunBrokenError, match="error_during_execution"):
        conduct_run(request, FakeHarness(completed=False), clock=lambda: STARTED)

    assert not (repository / "runs").exists()
    assert list(request.base.iterdir()) == []


def test_evaluation_is_found_by_its_id_or_its_directory(repository, evaluation_directory, monkeypatch):
    monkeypatch.chdir(repository)

    assert resolve_evaluation("S-900-E01").directory.name == "S-900-E01-change-the-colour"
    assert resolve_evaluation(str(evaluation_directory)).id == "S-900-E01"


def test_command_line_conducts_one_run_and_prints_where_the_record_is(
    repository, tmp_path_factory, monkeypatch, capsys
):
    monkeypatch.chdir(repository)
    monkeypatch.setitem(command_line.HARNESSES, "claude-code", lambda: FakeHarness(SOLVED))
    base = tmp_path_factory.mktemp("elsewhere")

    exit_code = main(["run", "S-900-E01", "--variant", "double", "--model", "some-model", "--base", str(base)])

    printed = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert printed["outcome"] == "pass"
    assert json.loads(Path(printed["record"]).read_text())["run"] == printed["run"]


def test_command_line_reports_a_run_that_cannot_be_blind(repository, monkeypatch, capsys):
    monkeypatch.chdir(repository)
    monkeypatch.setitem(command_line.HARNESSES, "claude-code", lambda: FakeHarness(SOLVED))

    exit_code = main(["run", "S-900-E01", "--variant", "double", "--model", "some-model", "--base", "scratch"])

    assert exit_code == 2
    assert "the workspace lies inside the repository" in json.loads(capsys.readouterr().out)["message"]
