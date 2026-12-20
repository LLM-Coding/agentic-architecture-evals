"""A series: the planned runs of one evaluation for one subject, and what they came to.

Traces: issue #6, acceptance criteria "Full set of runs" and "A broken run is not a failed check";
PRD measurement rules "Four runs per variant and subject by default", "Runs are isolated",
and "The repository keeps facts, not files".
"""

import json
from datetime import datetime, timezone

import pytest

import aaevals.__main__ as command_line
from aaevals.__main__ import main
from aaevals.definition import DefinitionError, load_evaluation
from aaevals.series import SeriesError, conduct_next, load_series, plan_series
from conftest import SOLVED, FakeHarness

CREATED = datetime(2026, 12, 20, 10, 20, 0, tzinfo=timezone.utc)


@pytest.fixture
def planned(repository, evaluation_directory):
    """A series of two runs per variant, planned and stored."""
    return plan_series(
        load_evaluation(evaluation_directory),
        model="some-model",
        harness="fake",
        results=repository / "results",
        repetitions=2,
        clock=lambda: CREATED,
    )


@pytest.fixture
def conduct(repository, tmp_path_factory, monkeypatch):
    """Conduct the next run of a series with the given subject."""
    monkeypatch.chdir(repository)
    base = tmp_path_factory.mktemp("elsewhere")

    def next_run(series, harness):
        return conduct_next(
            series,
            results=repository / "results",
            runs=repository / "runs",
            base=base,
            harnesses={"fake": lambda: harness},
        )

    return next_run


def test_plan_holds_four_runs_per_variant_by_default(repository, evaluation_directory):
    series = plan_series(
        load_evaluation(evaluation_directory), model="some-model", harness="fake", results=repository / "results"
    )

    variants = [run["variant"] for run in series["runs"]]
    assert variants.count("single") == 4
    assert variants.count("double") == 4


def test_plan_takes_the_variants_in_turn(planned):
    assert [run["variant"] for run in planned["runs"]] == ["single", "double", "single", "double"]


def test_plan_names_evaluation_subject_and_limits(planned):
    assert planned["series"].startswith("20261220T102000Z-")
    assert planned["evaluation"] == "S-900-E01"
    assert planned["requested_model"] == "some-model"
    assert planned["harness"] == "fake"
    assert planned["created_at"] == "2026-12-20T10:20:00Z"
    assert planned["budget_usd"] == 2.0
    assert planned["timeout_seconds"] == 900


def test_plan_is_stored_as_the_series_record(planned, repository):
    stored = repository / "results" / "S-900-E01" / f"{planned['series']}.json"

    assert json.loads(stored.read_text()) == planned
    assert load_series(planned["series"], repository / "results") == planned


def test_nothing_of_a_plan_has_run_yet(planned):
    assert all(run == {"variant": run["variant"], "run": None, "status": None} for run in planned["runs"])


def test_next_conducts_the_first_planned_run(planned, conduct, repository):
    result = conduct(planned["series"], FakeHarness(SOLVED))

    assert result["record"].startswith(str(repository / "runs"))
    record = json.loads((repository / result["record"]).read_text())
    assert record["variant"] == "single"
    assert record["series"] == planned["series"]
    assert result["status"] == "completed"
    assert result["outcome"] == "pass"
    assert result["remaining"] == 3


def test_next_uses_the_model_and_the_limits_of_the_plan(planned, conduct):
    harness = FakeHarness(SOLVED)

    conduct(planned["series"], harness)

    assert harness.request.model == "some-model"
    assert harness.request.budget_usd == 2.0
    assert harness.request.timeout_seconds == 900


def test_series_remembers_what_has_run(planned, conduct, repository):
    result = conduct(planned["series"], FakeHarness(SOLVED))

    series = load_series(planned["series"], repository / "results")
    assert (series["runs"][0]["variant"], series["runs"][0]["run"]) == ("single", result["run"])
    assert series["runs"][0]["status"] == "completed"
    assert series["runs"][1] == {"variant": "double", "run": None, "status": None}


def test_series_record_keeps_the_facts_of_a_run(planned, conduct, repository):
    conduct(planned["series"], FakeHarness(SOLVED))

    run = load_series(planned["series"], repository / "results")["runs"][0]

    assert run["check"] == {"outcome": "pass", "violations": []}
    assert run["failure"] is None
    assert run["subject"] == {
        "harness": "Fake Harness",
        "harness_version": "1.2.3",
        "model": "example-model-1",
        "models_used": ["example-model-1"],
    }
    assert run["usage"]["output_tokens"] == 182
    assert run["started_at"].endswith("Z") and run["finished_at"].endswith("Z")


def test_series_record_keeps_nothing_a_subject_wrote_or_ran(planned, conduct, repository):
    """The repository keeps facts a script measured: no file, no command, no list of tools."""
    conduct(planned["series"], FakeHarness(SOLVED | {"notes.md": "A subject's own words.\n"}))

    stored = repository / "results" / "S-900-E01" / f"{planned['series']}.json"
    run = json.loads(stored.read_text())["runs"][0]

    assert set(run) == {
        "variant", "run", "status", "failure", "check", "started_at", "finished_at", "subject", "usage",
    }  # fmt: skip
    assert "A subject's own words" not in stored.read_text()
    assert "ls " not in stored.read_text()
    assert [path.name for path in (repository / "results").rglob("*") if path.is_file()] == [stored.name]


def test_files_of_a_run_stay_outside_the_results(planned, conduct, repository):
    result = conduct(planned["series"], FakeHarness(SOLVED))

    local = repository / "runs" / "S-900-E01" / result["run"]

    assert (local / "record.json").is_file()
    assert (local / "output" / "handbook.md").is_file()


def test_full_series_leaves_as_many_records_per_variant_as_planned(planned, conduct, repository):
    harness = FakeHarness(SOLVED)

    results = [conduct(planned["series"], harness) for _ in planned["runs"]]

    records = [json.loads(path.read_text()) for path in (repository / "runs" / "S-900-E01").glob("*/record.json")]
    assert [result["remaining"] for result in results] == [3, 2, 1, 0]
    assert sorted(record["variant"] for record in records) == ["double", "double", "single", "single"]
    assert {record["series"] for record in records} == {planned["series"]}


def test_every_run_has_a_session_and_a_workspace_of_its_own(planned, conduct):
    harness = FakeHarness(SOLVED)

    for _ in planned["runs"]:
        conduct(planned["series"], harness)

    workspaces = [request.workspace for request in harness.requests]
    profiles = [request.profile for request in harness.requests]
    assert len(set(workspaces)) == len(set(profiles)) == 4
    assert len({workspace.parent for workspace in workspaces}) == 4


def test_broken_run_is_recorded_as_broken_not_as_fail(planned, conduct, repository):
    result = conduct(planned["series"], FakeHarness(completed=False))

    record = json.loads((repository / result["record"]).read_text())
    assert record["status"] == "broken"
    assert record["failure"] == "the session ended with error_during_execution"
    assert record["check"] is None
    assert result["status"] == "broken"
    assert result["outcome"] is None


def test_broken_run_takes_its_place_in_the_series(planned, conduct, repository):
    result = conduct(planned["series"], FakeHarness(completed=False))

    run = load_series(planned["series"], repository / "results")["runs"][0]
    assert (run["variant"], run["run"], run["status"]) == ("single", result["run"], "broken")
    assert run["failure"] == "the session ended with error_during_execution"
    assert run["check"] is None
    assert result["remaining"] == 3


WITHDRAWN = """
[withdrawn]
on = "2026-12-20"
reason = "The check failed a sound solution for its wording."
"""


def test_withdrawn_evaluation_gets_no_new_series(repository, evaluation_directory):
    definition = evaluation_directory / "evaluation.toml"
    definition.write_text(definition.read_text() + WITHDRAWN)

    with pytest.raises(SeriesError, match="S-900-E01 is withdrawn: The check failed"):
        plan_series(
            load_evaluation(evaluation_directory), model="some-model", harness="fake", results=repository / "results"
        )


def test_withdrawn_evaluation_gets_no_further_run(planned, conduct, evaluation_directory):
    definition = evaluation_directory / "evaluation.toml"
    definition.write_text(definition.read_text() + WITHDRAWN)
    harness = FakeHarness(SOLVED)

    with pytest.raises(SeriesError, match="is withdrawn"):
        conduct(planned["series"], harness)

    assert harness.requests == []


def test_withdrawal_needs_a_day_and_a_reason(evaluation_directory):
    definition = evaluation_directory / "evaluation.toml"
    definition.write_text(definition.read_text() + '\n[withdrawn]\non = "2026-12-20"\n')

    with pytest.raises(DefinitionError, match=r"\[withdrawn\] needs 'reason'"):
        load_evaluation(evaluation_directory)


def test_complete_series_has_no_next_run(planned, conduct):
    harness = FakeHarness(SOLVED)
    for _ in planned["runs"]:
        conduct(planned["series"], harness)

    with pytest.raises(SeriesError, match="is complete"):
        conduct(planned["series"], harness)

    assert len(harness.requests) == 4


def test_unknown_series_is_an_error(conduct):
    with pytest.raises(SeriesError, match="no series 'nowhere'"):
        conduct("nowhere", FakeHarness(SOLVED))


def test_command_line_plans_a_series(repository, monkeypatch, capsys):
    monkeypatch.chdir(repository)

    exit_code = main(["plan", "S-900-E01", "--model", "some-model", "--repetitions", "3"])

    printed = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert printed["runs"] == 6
    assert load_series(printed["series"], repository / "results")["requested_model"] == "some-model"


def test_command_line_conducts_the_next_run_of_a_series(repository, tmp_path_factory, monkeypatch, capsys):
    monkeypatch.chdir(repository)
    monkeypatch.setitem(command_line.HARNESSES, "claude-code", lambda: FakeHarness(SOLVED))
    main(["plan", "S-900-E01", "--model", "some-model"])
    series = json.loads(capsys.readouterr().out)["series"]

    exit_code = main(["next", series, "--base", str(tmp_path_factory.mktemp("elsewhere"))])

    printed = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert printed["status"] == "completed"
    assert printed["outcome"] == "pass"
    assert printed["remaining"] == 7


def test_command_line_reports_a_series_it_cannot_continue(repository, monkeypatch, capsys):
    monkeypatch.chdir(repository)

    exit_code = main(["next", "nowhere"])

    assert exit_code == 2
    assert json.loads(capsys.readouterr().out) == {"outcome": "error", "message": "no series 'nowhere' in results/"}
