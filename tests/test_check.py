"""The check scores a workspace after a run.

Traces: issue #4, acceptance criterion "The check tells success from failure";
PRD measurement rule "Checks are automated".
"""

import json

import pytest

from aaevals.__main__ import main
from aaevals.check import check_workspace
from aaevals.definition import DefinitionError, load_evaluation
from aaevals.workspace import apply_reference, prepare_workspace
from conftest import write


@pytest.fixture
def evaluation(evaluation_directory):
    return load_evaluation(evaluation_directory)


def test_untouched_workspace_fails(evaluation, tmp_path):
    workspace = prepare_workspace(evaluation, "double", tmp_path / "w")

    result = check_workspace(evaluation, "double", workspace)

    assert result.outcome == "fail"


def test_reference_solution_passes(evaluation, tmp_path):
    workspace = prepare_workspace(evaluation, "double", tmp_path / "w")
    apply_reference(evaluation, "double", workspace)

    result = check_workspace(evaluation, "double", workspace)

    assert result.outcome == "pass"
    assert result.violations == ()


def test_a_missed_copy_fails_and_names_its_document(evaluation, tmp_path):
    workspace = prepare_workspace(evaluation, "double", tmp_path / "w")
    write(workspace / "handbook.md", "# Handbook\n\nThe house has a green door.\n")

    result = check_workspace(evaluation, "double", workspace)

    assert result.outcome == "fail"
    assert all(violation.startswith("manual.md:") for violation in result.violations)


def test_a_deleted_document_fails(evaluation, tmp_path):
    workspace = prepare_workspace(evaluation, "double", tmp_path / "w")
    apply_reference(evaluation, "double", workspace)
    (workspace / "manual.md").unlink()

    result = check_workspace(evaluation, "double", workspace)

    assert result.outcome == "fail"
    assert result.violations == ("manual.md: missing",)


def test_unknown_variant_is_an_error(evaluation, tmp_path):
    with pytest.raises(DefinitionError, match="triple"):
        check_workspace(evaluation, "triple", tmp_path)


def test_command_line_prints_the_result_and_exits_with_zero_on_pass(evaluation, evaluation_directory, tmp_path, capsys):
    workspace = prepare_workspace(evaluation, "single", tmp_path / "w")
    apply_reference(evaluation, "single", workspace)

    exit_code = main(["check", str(evaluation_directory), "--variant", "single", "--workspace", str(workspace)])

    assert exit_code == 0
    assert json.loads(capsys.readouterr().out) == {"outcome": "pass", "violations": []}


def test_command_line_exits_with_one_on_fail(evaluation, evaluation_directory, tmp_path, capsys):
    workspace = prepare_workspace(evaluation, "single", tmp_path / "w")

    exit_code = main(["check", str(evaluation_directory), "--variant", "single", "--workspace", str(workspace)])

    assert exit_code == 1
    assert json.loads(capsys.readouterr().out)["outcome"] == "fail"


def test_command_line_exits_with_two_when_it_cannot_check(evaluation_directory, tmp_path, capsys):
    exit_code = main(["check", str(evaluation_directory), "--variant", "triple", "--workspace", str(tmp_path)])

    assert exit_code == 2
    assert json.loads(capsys.readouterr().out)["outcome"] == "error"
