"""The check: score the workspace of a run without human help."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from aaevals.definition import DefinitionError, Evaluation, FactCheck, PageCheck, ProjectCheck
from aaevals.facts import fact_violations
from aaevals.page import outline
from aaevals.pagecheck import page_violations
from aaevals.projectcheck import project_violations
from aaevals.rendering import Rendered, RenderError, html_to_text, render

PASS = "pass"
FAIL = "fail"


@dataclass(frozen=True)
class CheckResult:
    outcome: str
    violations: tuple[str, ...]


def check_workspace(evaluation: Evaluation, variant_label: str, workspace: Path) -> CheckResult:
    """Hold the workspace against the check of the evaluation.

    What the subject did not write, deleted, or broke is a violation, not an
    error: the run happened, and its result is wrong.
    """
    variant = evaluation.variant(variant_label)
    if isinstance(evaluation.check, ProjectCheck):
        violations = project_violations(workspace, hidden_tests(evaluation), evaluation.check)
    else:
        rendered, unreadable = _render_documents(variant.documents, workspace)
        violations = unreadable + check_violations(rendered, evaluation.check)
    return CheckResult(outcome=FAIL if violations else PASS, violations=tuple(violations))


def hidden_tests(evaluation: Evaluation) -> Path:
    """The tests of a project check. They lie beside the definition, outside every workspace."""
    directory = evaluation.directory / evaluation.check.tests
    if not directory.is_dir():
        raise DefinitionError(f"{evaluation.id}: the hidden tests {evaluation.check.tests}/ are missing")
    return directory


def check_violations(rendered: dict[str, Rendered], check: FactCheck | PageCheck) -> list[str]:
    texts = {document: html_to_text(page.markup) for document, page in rendered.items()}
    if isinstance(check, FactCheck):
        return fact_violations(texts, check)
    return [
        violation
        for document, page in rendered.items()
        for violation in page_violations(document, outline(page.markup), texts[document], page.warnings, check)
    ]


def _render_documents(documents: tuple[str, ...], workspace: Path) -> tuple[dict[str, Rendered], list[str]]:
    texts: dict[str, Rendered] = {}
    unreadable: list[str] = []
    for document in documents:
        path = workspace / document
        if not path.is_file():
            unreadable.append(f"{document}: missing")
            continue
        try:
            texts[document] = render(path)
        except RenderError as error:
            unreadable.append(str(error))
    return texts, unreadable
