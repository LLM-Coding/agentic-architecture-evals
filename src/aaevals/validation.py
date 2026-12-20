"""Validation: an evaluation proves that it is complete, blind, and able to judge."""

from __future__ import annotations

import tempfile
from pathlib import Path

from aaevals.check import PASS, check_workspace, hidden_tests
from aaevals.definition import DefinitionError, Evaluation, ProjectCheck, load_evaluation, load_statement
from aaevals.workspace import apply_reference, prepare_workspace


def validate_evaluation(directory: Path, statements_directory: Path) -> list[str]:
    """Return every problem found; an empty list means the evaluation is ready to run."""
    try:
        evaluation = load_evaluation(directory)
    except DefinitionError as error:
        return [str(error)]
    problems = (
        _statement_problems(evaluation, statements_directory)
        + _variant_problems(evaluation)
        + _name_problems(evaluation)
        + _check_problems(evaluation)
    )
    return [f"{evaluation.id}: {problem}" for problem in problems]


def _statement_problems(evaluation: Evaluation, statements_directory: Path) -> list[str]:
    path = statements_directory / f"{evaluation.statement}.toml"
    if not path.is_file():
        return [f"statement {evaluation.statement} is not in the catalog"]
    try:
        statement = load_statement(path)
    except DefinitionError as error:
        return [str(error)]
    if evaluation.context not in [context.name for context in statement.contexts]:
        return [f"statement {evaluation.statement} names no context '{evaluation.context}'"]
    return []


def _variant_problems(evaluation: Evaluation) -> list[str]:
    problems = [] if len(evaluation.variants) >= 2 else ["needs at least two variants"]
    for variant in evaluation.variants:
        homes = (evaluation.variant_directory(variant.label), evaluation.reference_directory(variant.label))
        problems += [
            f"variant '{variant.label}' lacks document {document}"
            for document in variant.documents
            if not any((home / document).is_file() for home in homes)
        ]
    return problems


def _name_problems(evaluation: Evaluation) -> list[str]:
    """No file or directory name in a workspace may reveal the evaluation, the statement, or a variant."""
    telltales = sorted(
        [evaluation.id, evaluation.statement, *(variant.label for variant in evaluation.variants)],
        key=len,
        reverse=True,
    )
    problems = []
    for variant in evaluation.variants:
        directory = evaluation.variant_directory(variant.label)
        for path in sorted(directory.rglob("*")):
            telltale = _revealed(path.name, telltales)
            if telltale:
                problems.append(f"{path.relative_to(evaluation.directory).as_posix()} reveals '{telltale}'")
    return problems


def _revealed(name: str, telltales: list[str]) -> str | None:
    return next((telltale for telltale in telltales if telltale.lower() in name.lower()), None)


def _check_problems(evaluation: Evaluation) -> list[str]:
    """The check must fail an untouched workspace and pass the reference solution."""
    if isinstance(evaluation.check, ProjectCheck):
        try:
            hidden_tests(evaluation)
        except DefinitionError as error:
            return [str(error).removeprefix(f"{evaluation.id}: ")]
    problems = []
    for variant in evaluation.variants:
        if not evaluation.variant_directory(variant.label).is_dir():
            problems.append(f"variant '{variant.label}' has no files")
            continue
        with tempfile.TemporaryDirectory() as scratch:
            problems += _check_problems_of_variant(evaluation, variant.label, Path(scratch) / "w")
    return problems


def _check_problems_of_variant(evaluation: Evaluation, label: str, workspace: Path) -> list[str]:
    prepare_workspace(evaluation, label, workspace)
    if check_workspace(evaluation, label, workspace).outcome == PASS:
        return [f"variant '{label}': the check passes an untouched workspace"]
    if not evaluation.reference_directory(label).is_dir():
        return [f"variant '{label}' has no reference solution"]
    apply_reference(evaluation, label, workspace)
    result = check_workspace(evaluation, label, workspace)
    if result.outcome != PASS:
        return [f"variant '{label}': the reference solution fails the check: {'; '.join(result.violations)}"]
    return []
