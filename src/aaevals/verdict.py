"""The verdict: the answer to a statement, derived from the run records.

A series is one evaluation for one subject, so every series gets a verdict of
its own. The rule for the label is the PRD's; this module applies it and adds
nothing. A verdict depends on the records alone: the same records give the
same verdict, whenever it is derived.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from aaevals.check import FAIL, PASS
from aaevals.definition import DEFINITION_FILE, DefinitionError, Evaluation, Statement, load_evaluation, load_statement
from aaevals.run import BROKEN, COMPLETED, RECORD_FILE
from aaevals.series import SERIES_DIRECTORY

STABLE, FRAGILE = "stable", "fragile"
NO_DIFFERENCE, NO_VERDICT = "no difference", "no verdict"
_STATEMENT_ID = re.compile(r"[0-9A-Za-z-]+")


class VerdictError(Exception):
    """No verdict can be derived."""


@dataclass(frozen=True)
class VariantTally:
    """What the runs of one variant in one series came to."""

    label: str
    title: str
    planned: int
    passed: int
    failed: int
    broken: int
    mean_tokens: int | None

    @property
    def checked(self) -> int:
        return self.passed + self.failed


@dataclass(frozen=True)
class RunReference:
    run: str
    variant: str
    status: str
    outcome: str | None
    failure: str | None


@dataclass(frozen=True)
class Verdict:
    """The answer of one series: one evaluation, one subject."""

    series: str
    evaluation: str
    subjects: tuple[str, ...]
    dates: tuple[str, str] | None
    answer: str
    label: str | None
    note: str | None
    tallies: tuple[VariantTally, ...]
    runs: tuple[RunReference, ...]


@dataclass(frozen=True)
class EvaluationVerdicts:
    evaluation: str
    title: str
    context: str
    mechanism: str
    verdicts: tuple[Verdict, ...]


@dataclass(frozen=True)
class VerdictReport:
    statement: str
    title: str
    practice: str
    evaluations: tuple[EvaluationVerdicts, ...]


# --- integration: files in, verdicts out ------------------------------------


def derive_report(
    statement_id: str,
    statements: Path = Path("statements"),
    evaluations: Path = Path("evaluations"),
    runs: Path = Path("runs"),
) -> VerdictReport:
    """Derive a verdict for every series of every evaluation of the statement."""
    statement = _load_statement(statement_id, statements)
    tested = _evaluations_of(statement, evaluations)
    report = build_report(statement, tuple(_evaluation_verdicts(statement, evaluation, runs) for evaluation in tested))
    return _require_a_verdict(report, runs)


def _load_statement(statement_id: str, statements: Path) -> Statement:
    if not _STATEMENT_ID.fullmatch(statement_id):
        raise DefinitionError(f"'{statement_id}' is no statement ID")
    return load_statement(statements / f"{statement_id}.toml")


def _evaluations_of(statement: Statement, evaluations: Path) -> list[Evaluation]:
    directories = sorted(evaluations.iterdir()) if evaluations.is_dir() else []
    loaded = [load_evaluation(directory) for directory in directories if (directory / DEFINITION_FILE).is_file()]
    tested = [evaluation for evaluation in loaded if evaluation.statement == statement.id]
    if not tested:
        raise VerdictError(f"no evaluation for statement {statement.id} in {evaluations}/")
    return tested


def _evaluation_verdicts(statement: Statement, evaluation: Evaluation, runs: Path) -> EvaluationVerdicts:
    plans = sorted((runs / evaluation.id / SERIES_DIRECTORY).glob("*.json"))
    all_series = [json.loads(plan.read_text(encoding="utf-8")) for plan in plans]
    verdicts = tuple(verdict_of_series(evaluation, series, _records_of(series, runs)) for series in all_series)
    return build_evaluation_verdicts(statement, evaluation, verdicts)


def _records_of(series: dict, runs: Path) -> list[dict]:
    """The records of the runs a series names; a run outside every series is never read."""
    recorded = [planned["run"] for planned in series["runs"] if planned["run"] is not None]
    return [_load_record(runs / series["evaluation"] / run / RECORD_FILE, series["series"]) for run in recorded]


def _load_record(location: Path, series_id: str) -> dict:
    if not location.is_file():
        raise VerdictError(f"series '{series_id}' names run '{location.parent.name}', but its record is missing")
    return json.loads(location.read_text(encoding="utf-8"))


def _require_a_verdict(report: VerdictReport, runs: Path) -> VerdictReport:
    if not any(evaluation.verdicts for evaluation in report.evaluations):
        raise VerdictError(f"no series for statement {report.statement} in {runs}/: conduct an evaluation first")
    return report


# --- operations: plain data in, verdicts out --------------------------------


def build_report(statement: Statement, evaluations: tuple[EvaluationVerdicts, ...]) -> VerdictReport:
    return VerdictReport(
        statement=statement.id, title=statement.title, practice=statement.practice, evaluations=evaluations
    )


def build_evaluation_verdicts(
    statement: Statement, evaluation: Evaluation, verdicts: tuple[Verdict, ...]
) -> EvaluationVerdicts:
    mechanisms = {context.name: context.mechanism for context in statement.contexts}
    return EvaluationVerdicts(
        evaluation=evaluation.id,
        title=evaluation.title,
        context=evaluation.context,
        mechanism=mechanisms.get(evaluation.context, ""),
        verdicts=verdicts,
    )


def verdict_of_series(evaluation: Evaluation, series: dict, records: list[dict]) -> Verdict:
    """Apply the rule to a complete series; say why where it cannot be applied."""
    tallies = tuple(tally(variant.label, variant.title, series, records) for variant in evaluation.variants)
    answer, label, note = _answer_label_note(tallies, recorded=len(records), planned=len(series["runs"]))
    return Verdict(
        series=series["series"],
        evaluation=evaluation.id,
        subjects=subjects(series, records),
        dates=dates(records),
        answer=answer,
        label=label,
        note=note,
        tallies=tallies,
        runs=tuple(_reference(record) for record in records),
    )


def _answer_label_note(
    tallies: tuple[VariantTally, ...], recorded: int, planned: int
) -> tuple[str, str | None, str | None]:
    if recorded < planned:
        return NO_VERDICT, None, f"{recorded} of {planned} runs recorded"
    unchecked = [tally.title for tally in tallies if tally.checked == 0]
    if unchecked:
        return NO_VERDICT, None, f"no run of {unchecked[0]} could be checked"
    return *answer_and_label(tallies), None


def answer_and_label(tallies: tuple[VariantTally, ...]) -> tuple[str, str]:
    """The PRD's rule. Stable: the runs of each variant agree among themselves. Fragile: everything else.

    Broken runs have no check result, so they do not enter the rule.
    """
    if len(tallies) != 2:
        raise VerdictError(f"the rule for a verdict covers two variants, not {len(tallies)}")
    if any(tally.checked == 0 for tally in tallies):
        raise VerdictError("a variant without a checked run has no verdict")
    first, second = tallies
    label = STABLE if all(tally.passed == 0 or tally.failed == 0 for tally in tallies) else FRAGILE
    share_first, share_second = Fraction(first.passed, first.checked), Fraction(second.passed, second.checked)
    if share_first == share_second:
        return NO_DIFFERENCE, label
    return f"{(first if share_first > share_second else second).title} better", label


def tally(label: str, title: str, series: dict, records: list[dict]) -> VariantTally:
    own = [record for record in records if record["variant"] == label]
    outcomes = [record["check"]["outcome"] for record in own if record["check"]]
    return VariantTally(
        label=label,
        title=title,
        planned=sum(1 for planned in series["runs"] if planned["variant"] == label),
        passed=outcomes.count(PASS),
        failed=outcomes.count(FAIL),
        broken=sum(1 for record in own if record["status"] == BROKEN),
        mean_tokens=mean_tokens(own),
    )


def mean_tokens(records: list[dict]) -> int | None:
    """All tokens of a completed run's session: input, cache writes, cache reads, and output."""
    kinds = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
    totals = [
        sum(record["usage"][kind] for kind in kinds)
        for record in records
        if record["status"] == COMPLETED and record["usage"]
    ]
    return round(sum(totals) / len(totals)) if totals else None


def subjects(series: dict, records: list[dict]) -> tuple[str, ...]:
    """Who ran, as the harness reported it -- not as it was requested."""
    reported = [record["subject"] for record in records if record["subject"]["model"]]
    named = [
        " ".join(filter(None, (subject["harness"], subject["harness_version"]))) + f" with {subject['model']}"
        for subject in reported
    ]
    return tuple(dict.fromkeys(named)) or (f"{series['harness']} with {series['requested_model']}, as requested",)


def dates(records: list[dict]) -> tuple[str, str] | None:
    if not records:
        return None
    return min(record["started_at"] for record in records)[:10], max(record["finished_at"] for record in records)[:10]


def _reference(record: dict) -> RunReference:
    return RunReference(
        run=record["run"],
        variant=record["variant"],
        status=record["status"],
        outcome=record["check"]["outcome"] if record["check"] else None,
        failure=record["failure"],
    )
