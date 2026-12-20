"""The check: score the workspace of a run without human help."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from aaevals.definition import Evaluation
from aaevals.facts import fact_violations
from aaevals.rendering import RenderError, render_text

PASS = "pass"
FAIL = "fail"


@dataclass(frozen=True)
class CheckResult:
    outcome: str
    violations: tuple[str, ...]


def check_workspace(evaluation: Evaluation, variant_label: str, workspace: Path) -> CheckResult:
    """Render the variant's documents in the workspace and match the facts.

    A document the subject deleted or broke is a violation, not an error:
    the run happened, and its result is wrong.
    """
    variant = evaluation.variant(variant_label)
    texts, unreadable = _render_documents(variant.documents, workspace)
    violations = unreadable + fact_violations(texts, evaluation.check)
    return CheckResult(outcome=FAIL if violations else PASS, violations=tuple(violations))


def _render_documents(documents: tuple[str, ...], workspace: Path) -> tuple[dict[str, str], list[str]]:
    texts: dict[str, str] = {}
    unreadable: list[str] = []
    for document in documents:
        path = workspace / document
        if not path.is_file():
            unreadable.append(f"{document}: missing")
            continue
        try:
            texts[document] = render_text(path)
        except RenderError as error:
            unreadable.append(str(error))
    return texts, unreadable
