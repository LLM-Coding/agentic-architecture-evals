"""Validation: an evaluation proves that it is complete, blind, and able to judge.

Traces: issue #4, acceptance criteria "The evaluation is complete",
"The check tells success from failure", and "The workspace reveals nothing".
"""

import shutil

from aaevals.__main__ import main
from aaevals.validation import validate_evaluation
from conftest import write


def problems(repository, evaluation_directory):
    return validate_evaluation(evaluation_directory, repository / "statements")


def test_complete_evaluation_has_no_problems(repository, evaluation_directory):
    assert problems(repository, evaluation_directory) == []


def test_missing_definition_is_a_problem(repository, evaluation_directory):
    (evaluation_directory / "evaluation.toml").unlink()

    assert problems(repository, evaluation_directory) == [
        "S-900-E01-change-the-colour: evaluation.toml is missing"
    ]


def test_missing_task_is_a_problem(repository, evaluation_directory):
    definition = evaluation_directory / "evaluation.toml"
    definition.write_text(definition.read_text().replace('prompt = "The door', 'note = "The door'))

    assert problems(repository, evaluation_directory) == ["S-900-E01-change-the-colour: [task] needs 'prompt'"]


def test_unknown_statement_is_a_problem(repository, evaluation_directory):
    (repository / "statements" / "S-900.toml").unlink()

    assert "S-900-E01: statement S-900 is not in the catalog" in problems(repository, evaluation_directory)


def test_context_must_come_from_the_statement(repository, evaluation_directory):
    definition = evaluation_directory / "evaluation.toml"
    definition.write_text(definition.read_text().replace('context = "Handbook"', 'context = "Cookbook"'))

    assert "S-900-E01: statement S-900 names no context 'Cookbook'" in problems(repository, evaluation_directory)


def test_one_variant_is_not_a_comparison(repository, evaluation_directory):
    definition = evaluation_directory / "evaluation.toml"
    text = definition.read_text()
    start, end = text.index("[variants.double]"), text.index("[check]")
    definition.write_text(text[:start] + text[end:])

    assert "S-900-E01: needs at least two variants" in problems(repository, evaluation_directory)


def test_listed_document_must_exist(repository, evaluation_directory):
    (evaluation_directory / "variants" / "double" / "manual.md").unlink()
    (evaluation_directory / "reference" / "double" / "manual.md").unlink()

    assert "S-900-E01: variant 'double' lacks document manual.md" in problems(repository, evaluation_directory)


def test_document_the_subject_is_to_write_needs_only_a_reference_solution(repository, evaluation_directory):
    """Traces: issue #10. A task may ask for a new document; then the variant starts without it."""
    (evaluation_directory / "variants" / "double" / "manual.md").unlink()

    assert problems(repository, evaluation_directory) == []


def test_project_check_without_its_hidden_tests_is_a_problem(repository, evaluation_directory):
    """Traces: issue #14. The tests of a project check lie beside the definition."""
    definition = evaluation_directory / "evaluation.toml"
    facts = definition.read_text()[definition.read_text().index("[check]") :]
    definition.write_text(definition.read_text().replace(facts, '[check]\nkind = "project"\ntests = "check/tests"\n'))

    assert problems(repository, evaluation_directory) == ["S-900-E01: the hidden tests check/tests/ are missing"]


def test_check_that_passes_an_untouched_workspace_is_a_problem(repository, evaluation_directory):
    write(evaluation_directory / "variants" / "single" / "handbook.md", "The house has a green door.\n")

    assert "S-900-E01: variant 'single': the check passes an untouched workspace" in problems(
        repository, evaluation_directory
    )


def test_missing_reference_solution_is_a_problem(repository, evaluation_directory):
    shutil.rmtree(evaluation_directory / "reference" / "single")

    assert "S-900-E01: variant 'single' has no reference solution" in problems(repository, evaluation_directory)


def test_reference_solution_that_fails_is_a_problem(repository, evaluation_directory):
    write(evaluation_directory / "reference" / "double" / "manual.md", "# Manual\n\nPaint the red door.\n")

    found = problems(repository, evaluation_directory)

    assert len(found) == 1
    assert found[0].startswith("S-900-E01: variant 'double': the reference solution fails the check")


def test_file_name_must_not_reveal_the_variant(repository, evaluation_directory):
    write(evaluation_directory / "variants" / "double" / "notes-double.md", "Nothing.\n")

    assert "S-900-E01: variants/double/notes-double.md reveals 'double'" in problems(
        repository, evaluation_directory
    )


def test_directory_name_must_not_reveal_the_evaluation(repository, evaluation_directory):
    write(evaluation_directory / "variants" / "single" / "s-900-e01" / "notes.md", "Nothing.\n")

    found = problems(repository, evaluation_directory)

    assert "S-900-E01: variants/single/s-900-e01 reveals 'S-900-E01'" in found


def test_command_line_validates_every_evaluation_and_reports_success(repository, capsys, monkeypatch):
    monkeypatch.chdir(repository)

    exit_code = main(["validate"])

    assert exit_code == 0
    assert capsys.readouterr().out == "S-900-E01-change-the-colour: ok\n"


def test_command_line_lists_problems_and_fails(repository, evaluation_directory, capsys):
    shutil.rmtree(evaluation_directory / "reference" / "single")

    exit_code = main(["validate", str(evaluation_directory)])

    assert exit_code == 1
    assert "S-900-E01: variant 'single' has no reference solution" in capsys.readouterr().out


def test_command_line_says_when_there_is_nothing_to_validate(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)

    exit_code = main(["validate"])

    assert exit_code == 2
    assert capsys.readouterr().out == "no evaluations found in ./evaluations\n"
