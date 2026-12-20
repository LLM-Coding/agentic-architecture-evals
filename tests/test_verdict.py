"""The verdict: the answer to a statement, derived from the series records.

Traces: issue #7, acceptance criteria "Stable difference", "No difference", "Fragile result",
and "Traceable verdict"; issue #8, acceptance criterion "One result per subject model";
PRD measurement rules "Stable or fragile", '"No difference" is a valid verdict',
"A broken run is not a failed check", and "Scripts own the facts".
"""

import json
import re
import shutil
import subprocess
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from aaevals.__main__ import main
from aaevals.definition import load_evaluation
from aaevals.report import render_report
from aaevals.run import RunRequest, conduct_run
from aaevals.verdict import VariantTally, VerdictError, answer_and_label, derive_report
from conftest import HALF_SOLVED, SOLVED, USAGE, FakeHarness, write

SOLVES = FakeHarness(SOLVED)
SOLVES_ONE_FILE = FakeHarness(HALF_SOLVED)
DOES_NOTHING = FakeHarness()
BREAKS = FakeHarness(completed=False)


@pytest.fixture
def report_of(repository):
    def derive(statement="S-900"):
        return derive_report(
            statement,
            statements=repository / "statements",
            evaluations=repository / "evaluations",
            results=repository / "results",
        )

    return derive


@pytest.fixture
def verdict_of(report_of):
    """The one verdict of a statement with one evaluation and one series."""

    def derive():
        (verdict,) = report_of().evaluations[0].verdicts
        return verdict

    return derive


def tally(title: str, passed: int, failed: int) -> VariantTally:
    return VariantTally(
        label=title.lower(), title=title, planned=4, passed=passed, failed=failed, broken=4 - passed - failed,
        mean_tokens=None,
    )  # fmt: skip


# --- the rule ----------------------------------------------------------------


@pytest.mark.parametrize(
    "first, second, answer, label",
    [
        ((4, 0), (0, 4), "A better", "stable"),
        ((0, 4), (4, 0), "B better", "stable"),
        ((4, 0), (4, 0), "no difference", "stable"),
        ((0, 4), (0, 4), "no difference", "stable"),
        ((4, 0), (2, 2), "A better", "fragile"),
        ((1, 3), (3, 1), "B better", "fragile"),
        ((3, 1), (3, 1), "no difference", "fragile"),
        ((3, 0), (0, 4), "A better", "stable"),  # one run of A broke
        ((2, 1), (3, 1), "B better", "fragile"),  # 2 of 3 is less than 3 of 4
    ],
)
def test_rule_for_stable_and_fragile(first, second, answer, label):
    assert answer_and_label((tally("A", *first), tally("B", *second))) == (answer, label)


def test_rule_covers_two_variants_only():
    with pytest.raises(VerdictError, match="two variants"):
        answer_and_label((tally("A", 4, 0), tally("B", 4, 0), tally("C", 4, 0)))


# --- from run records to a verdict ------------------------------------------


def test_one_variant_always_passes_and_the_other_always_fails_is_a_stable_difference(conduct_series, verdict_of):
    conduct_series(SOLVES_ONE_FILE)

    verdict = verdict_of()

    assert verdict.answer == "One file better"
    assert verdict.label == "stable"


def test_all_runs_pass_is_no_difference_and_stable(conduct_series, verdict_of):
    conduct_series(SOLVES)

    verdict = verdict_of()

    assert verdict.answer == "no difference"
    assert verdict.label == "stable"


def test_all_runs_fail_is_no_difference_and_stable(conduct_series, verdict_of):
    conduct_series(DOES_NOTHING)

    verdict = verdict_of()

    assert verdict.answer == "no difference"
    assert verdict.label == "stable"


def test_runs_of_one_variant_disagree_is_fragile(conduct_series, verdict_of):
    conduct_series(SOLVES, SOLVES, SOLVES, DOES_NOTHING)

    verdict = verdict_of()

    assert verdict.answer == "One file better"
    assert verdict.label == "fragile"


def test_equal_pass_rates_of_disagreeing_runs_are_no_difference_but_fragile(conduct_series, verdict_of):
    conduct_series(SOLVES, SOLVES, DOES_NOTHING, DOES_NOTHING)

    verdict = verdict_of()

    assert verdict.answer == "no difference"
    assert verdict.label == "fragile"


def test_verdict_counts_the_runs_of_each_variant(conduct_series, verdict_of):
    conduct_series(SOLVES_ONE_FILE)

    single, double = verdict_of().tallies

    assert (single.title, single.planned, single.passed, single.failed, single.broken) == ("One file", 2, 2, 0, 0)
    assert (double.title, double.planned, double.passed, double.failed, double.broken) == ("Two files", 2, 0, 2, 0)


def test_broken_run_is_counted_but_does_not_enter_the_label(conduct_series, verdict_of):
    conduct_series(BREAKS, SOLVES_ONE_FILE, SOLVES_ONE_FILE, SOLVES_ONE_FILE)

    verdict = verdict_of()

    assert (verdict.tallies[0].passed, verdict.tallies[0].failed, verdict.tallies[0].broken) == (1, 0, 1)
    assert verdict.answer == "One file better"
    assert verdict.label == "stable"


def test_variant_without_a_checked_run_gets_no_verdict(conduct_series, verdict_of):
    conduct_series(BREAKS, SOLVES)

    verdict = verdict_of()

    assert verdict.answer == "no verdict"
    assert verdict.label is None
    assert verdict.note == "no run of One file could be checked"


def test_incomplete_series_gets_no_verdict(conduct_series, verdict_of):
    conduct_series(SOLVES, conducted=3)

    verdict = verdict_of()

    assert verdict.answer == "no verdict"
    assert verdict.label is None
    assert verdict.note == "3 of 4 runs recorded"


def test_verdict_names_date_harness_version_and_model_as_the_records_report_them(conduct_series, verdict_of):
    conduct_series(SOLVES)

    verdict = verdict_of()

    assert verdict.subjects == ("Fake Harness 1.2.3 with example-model-1",)
    assert verdict.dates == ("2026-12-20", "2026-12-20")


def test_verdict_shows_the_mean_tokens_of_a_run_per_variant(conduct_series, verdict_of):
    conduct_series(SOLVES)

    single, double = verdict_of().tallies

    assert single.mean_tokens == double.mean_tokens == 4 + 7260 + 30862 + 182


def test_tokens_of_a_broken_run_do_not_enter_the_mean(conduct_series, verdict_of):
    ran_out_of_budget = FakeHarness(completed=False, usage=replace(USAGE, output_tokens=900_000))
    conduct_series(ran_out_of_budget, SOLVES_ONE_FILE, SOLVES_ONE_FILE, SOLVES_ONE_FILE)

    single, _ = verdict_of().tallies

    assert single.mean_tokens == 4 + 7260 + 30862 + 182


def test_verdict_names_every_run_it_was_derived_from(conduct_series, verdict_of):
    series = conduct_series(SOLVES_ONE_FILE)

    verdict = verdict_of()

    assert verdict.series == series["series"]
    assert [run.run for run in verdict.runs] == [run["run"] for run in series["runs"]]
    assert [(run.variant, run.outcome) for run in verdict.runs] == [
        ("single", "pass"), ("double", "fail"), ("single", "pass"), ("double", "fail"),
    ]  # fmt: skip


def test_every_series_gets_a_verdict_of_its_own(conduct_series, report_of):
    """Traces: issue #8, "One result per subject model"."""
    conduct_series(FakeHarness(SOLVED, model="strong-model-1"))
    conduct_series(FakeHarness(HALF_SOLVED, model="cheap-model-1"))

    strong, cheap = report_of().evaluations[0].verdicts

    assert (strong.subjects, strong.answer, strong.label) == (
        ("Fake Harness 1.2.3 with strong-model-1",), "no difference", "stable",
    )  # fmt: skip
    assert (cheap.subjects, cheap.answer, cheap.label) == (
        ("Fake Harness 1.2.3 with cheap-model-1",), "One file better", "stable",
    )  # fmt: skip


def test_run_outside_a_series_counts_for_no_verdict(conduct_series, verdict_of, repository, evaluation_directory, tmp_path_factory):
    conduct_series(SOLVES)
    lone_run = RunRequest(
        evaluation=load_evaluation(evaluation_directory),
        variant="double",
        model="some-model",
        base=tmp_path_factory.mktemp("lone"),
        runs=repository / "runs",
        repository=repository,
    )
    conduct_run(lone_run, DOES_NOTHING, clock=lambda: datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc))

    verdict = verdict_of()

    assert (verdict.answer, verdict.label) == ("no difference", "stable")
    assert len(verdict.runs) == 4


def test_verdict_needs_no_file_of_a_run(conduct_series, verdict_of, repository):
    """The series record is all the repository keeps, so it is all a verdict may need."""
    conduct_series(SOLVES_ONE_FILE)
    shutil.rmtree(repository / "runs")

    verdict = verdict_of()

    assert (verdict.answer, verdict.label) == ("One file better", "stable")


def test_series_record_of_an_older_schema_is_refused(repository, report_of):
    old = {"schema": 1, "series": "20261220T100000Z-0000", "evaluation": "S-900-E01", "runs": []}
    write(repository / "results" / "S-900-E01" / "20261220T100000Z-0000.json", json.dumps(old))

    with pytest.raises(VerdictError, match="schema 1"):
        report_of()


WITHDRAWN = """
[withdrawn]
on = "2026-12-20"
reason = "The check failed a sound solution for its wording."
"""


def test_withdrawn_evaluation_keeps_its_series_but_gets_no_verdict(conduct_series, verdict_of, evaluation_directory):
    """Traces: PRD measurement rule "A faulty evaluation is withdrawn in the open"."""
    conduct_series(SOLVES_ONE_FILE)
    definition = evaluation_directory / "evaluation.toml"
    definition.write_text(definition.read_text() + WITHDRAWN)

    verdict = verdict_of()

    assert (verdict.answer, verdict.label) == ("no verdict", None)
    assert verdict.note == "evaluation withdrawn on 2026-12-20"
    assert (verdict.tallies[0].passed, verdict.tallies[1].failed) == (2, 2)
    assert len(verdict.runs) == 4


def test_report_says_that_an_evaluation_is_withdrawn_and_why(conduct_series, repository, evaluation_directory, capsys):
    conduct_series(SOLVES_ONE_FILE)
    definition = evaluation_directory / "evaluation.toml"
    definition.write_text(definition.read_text() + WITHDRAWN)
    main(["verdict", "S-900"])

    text = (repository / "verdicts" / "S-900.adoc").read_text()

    assert "Withdrawn on 2026-12-20:: The check failed a sound solution for its wording." in text
    assert "|no verdict: evaluation withdrawn on 2026-12-20" in text
    assert "One file 2 of 2" in text


def test_report_names_statement_evaluation_context_and_mechanism(conduct_series, report_of):
    conduct_series(SOLVES)

    report = report_of()

    assert (report.statement, report.title) == ("S-900", "One file vs. two files")
    assert report.practice == "Keep a fact in one file instead of two."
    (evaluation,) = report.evaluations
    assert (evaluation.evaluation, evaluation.title) == ("S-900-E01", "Change the colour")
    assert (evaluation.context, evaluation.mechanism) == ("Handbook", "One file needs one edit; two files need two.")


def test_statement_without_a_series_has_no_report(repository, report_of):
    with pytest.raises(VerdictError, match="no series for statement S-900"):
        report_of()


def test_statement_without_an_evaluation_has_no_report(repository, report_of):
    write(repository / "statements" / "S-901.toml", (repository / "statements" / "S-900.toml").read_text().replace("S-900", "S-901"))

    with pytest.raises(VerdictError, match="no evaluation for statement S-901"):
        report_of("S-901")


# --- the report as a document -----------------------------------------------


@pytest.fixture
def written_report(conduct_series, repository, capsys):
    """The report of a statement with one stable difference, written by the command line."""
    conduct_series(SOLVES_ONE_FILE)
    assert main(["verdict", "S-900"]) == 0
    capsys.readouterr()
    return repository / "verdicts" / "S-900.adoc"


def test_report_says_what_the_verdict_says(written_report):
    text = written_report.read_text()

    assert "= Verdict S-900: One file vs. two files" in text
    assert "S-900-E01" in text and "Change the colour" in text
    assert "One file needs one edit; two files need two." in text
    assert "|Fake Harness 1.2.3 with example-model-1" in text
    assert "|One file better" in text
    assert "|stable" in text
    assert "One file 2 of 2" in text and "Two files 0 of 2" in text
    assert "38,308" in text
    assert "|2026-12-20" in text


def test_report_links_to_the_series_record_and_to_no_file_of_a_run(written_report, repository):
    text = written_report.read_text()
    (target,) = re.findall(r"link:([^\[]+)\[", text)

    assert target.startswith("../results/S-900-E01/")
    assert (written_report.parent / target).is_file()
    assert "record.json" not in text and "/output" not in text


def test_report_lists_the_outcome_of_every_run(written_report):
    text = written_report.read_text()

    assert "** One file: pass, pass\n" in text
    assert "** Two files: fail, fail\n" in text


def test_report_names_a_broken_run_with_its_reason(conduct_series, repository, capsys):
    conduct_series(BREAKS, SOLVES_ONE_FILE, SOLVES_ONE_FILE, SOLVES_ONE_FILE)
    main(["verdict", "S-900"])

    text = (repository / "verdicts" / "S-900.adoc").read_text()

    assert "One file 1 of 1, 1 broken" in text
    assert "** One file: broken (the session ended with error_during_execution), pass\n" in text


def test_report_says_why_a_series_has_no_verdict(conduct_series, repository, capsys):
    conduct_series(SOLVES, conducted=3)
    main(["verdict", "S-900"])

    text = (repository / "verdicts" / "S-900.adoc").read_text()

    assert "|no verdict: 3 of 4 runs recorded" in text


def test_report_is_the_same_whenever_it_is_generated(written_report, report_of):
    first = written_report.read_text()

    main(["verdict", "S-900"])

    assert written_report.read_text() == first
    assert render_report(report_of(), results_link="../results") == first


def test_report_renders_without_a_warning(written_report):
    asciidoctor = shutil.which("asciidoctor")
    assert asciidoctor, "asciidoctor is not installed"

    rendered = subprocess.run(
        [asciidoctor, "--failure-level", "WARN", "-o", "-", str(written_report)], capture_output=True, text=True
    )

    assert rendered.returncode == 0, rendered.stderr
    assert rendered.stderr == ""
    assert "<table" in rendered.stdout


# --- command line ------------------------------------------------------------


def test_command_line_writes_the_report_and_prints_the_verdicts(conduct_series, repository, capsys):
    series = conduct_series(SOLVES_ONE_FILE)

    exit_code = main(["verdict", "S-900"])

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out) == {
        "statement": "S-900",
        "report": "verdicts/S-900.adoc",
        "verdicts": [
            {
                "evaluation": "S-900-E01",
                "series": series["series"],
                "subject": "Fake Harness 1.2.3 with example-model-1",
                "verdict": "One file better",
                "label": "stable",
            }
        ],
    }
    assert (repository / "verdicts" / "S-900.adoc").is_file()


def test_command_line_reports_a_statement_it_cannot_judge(repository, monkeypatch, capsys):
    monkeypatch.chdir(repository)

    exit_code = main(["verdict", "S-900"])

    assert exit_code == 2
    assert "no series for statement S-900" in json.loads(capsys.readouterr().out)["message"]
    assert not (repository / "verdicts").exists()


def test_command_line_reports_an_unknown_statement(repository, monkeypatch, capsys):
    monkeypatch.chdir(repository)

    exit_code = main(["verdict", "S-123"])

    assert exit_code == 2
    assert json.loads(capsys.readouterr().out)["outcome"] == "error"
