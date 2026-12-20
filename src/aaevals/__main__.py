"""Command line: the scripts a conductor and an evaluation author call.

    python -m aaevals validate [EVALUATION ...]
    python -m aaevals plan EVALUATION --model MODEL
    python -m aaevals next SERIES
    python -m aaevals verdict STATEMENT
    python -m aaevals run EVALUATION --variant LABEL --model MODEL
    python -m aaevals check EVALUATION --variant LABEL --workspace DIRECTORY

All but `validate` print one JSON object. `check` exits with 0 for pass and 1
for fail. `plan` exits with 0 once the series is stored; `next` and `run` exit
with 0 once the run is recorded, whatever it says; `verdict` exits with 0
once the report is written. All exit with 2 when they could not do their work
at all.

`results/` holds the series records the repository keeps. `runs/` holds the
local files of runs -- the subject's files among them -- and is not committed.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

from aaevals.check import PASS, check_workspace
from aaevals.claude_code import ClaudeCode
from aaevals.definition import DefinitionError, load_evaluation
from aaevals.errors import ToolMissingError
from aaevals.report import write_report
from aaevals.run import (
    RECORD_FILE,
    NotBlindError,
    RunRequest,
    conduct_run,
    resolve_evaluation,
    run_directory,
)
from aaevals.series import DEFAULT_REPETITIONS, SeriesError, conduct_next, plan_series
from aaevals.validation import validate_evaluation
from aaevals.verdict import VerdictError, VerdictReport, derive_report

EXIT_OK, EXIT_FAILED, EXIT_ERROR = 0, 1, 2
HARNESSES = {"claude-code": ClaudeCode}


def main(arguments: list[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    return options.run(options)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aaevals", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(required=True)

    validate = commands.add_parser("validate", help="prove that evaluations are complete, blind, and able to judge")
    validate.add_argument("evaluations", nargs="*", type=Path, help="default: every directory in ./evaluations")
    validate.set_defaults(run=_validate)

    plan = commands.add_parser("plan", help="plan a series: the runs of one evaluation for one subject")
    plan.add_argument("evaluation", help="an evaluation's ID or its directory")
    plan.add_argument("--repetitions", type=int, default=DEFAULT_REPETITIONS, help="runs per variant")
    _add_subject_and_limits(plan)
    _add_results(plan)
    plan.set_defaults(run=_plan)

    following = commands.add_parser("next", help="conduct the next planned run of a series")
    following.add_argument("series", help="the series' ID, as `plan` printed it")
    _add_base(following)
    _add_results(following)
    _add_runs(following)
    following.set_defaults(run=_next)

    verdict = commands.add_parser("verdict", help="derive the verdicts of a statement from its series records")
    verdict.add_argument("statement", help="the statement's ID, for example S-001")
    verdict.add_argument("--verdicts", type=Path, default=Path("verdicts"), help="where verdict reports are written")
    _add_results(verdict)
    verdict.set_defaults(run=_verdict)

    run = commands.add_parser("run", help="conduct one blind run and store its record")
    run.add_argument("evaluation", help="an evaluation's ID or its directory")
    run.add_argument("--variant", required=True)
    _add_subject_and_limits(run)
    _add_base(run)
    _add_runs(run)
    run.set_defaults(run=_run)

    check = commands.add_parser("check", help="score the workspace of a run")
    check.add_argument("evaluation", type=Path)
    check.add_argument("--variant", required=True)
    check.add_argument("--workspace", required=True, type=Path)
    check.set_defaults(run=_check)
    return parser


def _add_subject_and_limits(command: argparse.ArgumentParser) -> None:
    command.add_argument("--model", required=True, help="the subject's model, as the harness names it")
    command.add_argument("--harness", default="claude-code", choices=sorted(HARNESSES))
    command.add_argument("--budget", type=float, default=2.0, help="cost cap of one session in USD")
    command.add_argument("--timeout", type=int, default=900, help="time limit of one session in seconds")


def _add_base(command: argparse.ArgumentParser) -> None:
    command.add_argument("--base", type=Path, default=Path(tempfile.gettempdir()), help="where blind workspaces live")


def _add_results(command: argparse.ArgumentParser) -> None:
    command.add_argument("--results", type=Path, default=Path("results"), help="where series records are stored")


def _add_runs(command: argparse.ArgumentParser) -> None:
    command.add_argument("--runs", type=Path, default=Path("runs"), help="where the local files of runs are kept")


def _validate(options: argparse.Namespace) -> int:
    directories = options.evaluations or _all_evaluations(Path("evaluations"))
    if not directories:
        print("no evaluations found in ./evaluations")
        return EXIT_ERROR
    exit_code = EXIT_OK
    for directory in directories:
        try:
            problems = validate_evaluation(directory, directory.resolve().parent.parent / "statements")
        except ToolMissingError as error:
            problems = [f"{directory.name}: {error}"]
        if problems:
            exit_code = EXIT_FAILED
        print("\n".join(problems) if problems else f"{directory.name}: ok")
    return exit_code


def _all_evaluations(directory: Path) -> list[Path]:
    return sorted(path for path in directory.iterdir() if path.is_dir()) if directory.is_dir() else []


def _run(options: argparse.Namespace) -> int:
    try:
        evaluation = resolve_evaluation(options.evaluation)
        request = RunRequest(
            evaluation=evaluation,
            variant=options.variant,
            model=options.model,
            repository=evaluation.directory.resolve().parent.parent,
            runs=options.runs,
            base=options.base,
            budget_usd=options.budget,
            timeout_seconds=options.timeout,
        )
        record = conduct_run(request, HARNESSES[options.harness]())
    except (DefinitionError, ToolMissingError, NotBlindError) as error:
        return _error(error)
    location = run_directory(options.runs, record) / RECORD_FILE
    outcome = record["check"]["outcome"] if record["check"] else None
    print(json.dumps({"run": record["run"], "status": record["status"], "outcome": outcome, "record": str(location)}))
    return EXIT_OK


def _plan(options: argparse.Namespace) -> int:
    try:
        series = plan_series(
            resolve_evaluation(options.evaluation),
            model=options.model,
            harness=options.harness,
            results=options.results,
            repetitions=options.repetitions,
            budget_usd=options.budget,
            timeout_seconds=options.timeout,
        )
    except (DefinitionError, SeriesError) as error:
        return _error(error)
    print(json.dumps({"series": series["series"], "evaluation": series["evaluation"], "runs": len(series["runs"])}))
    return EXIT_OK


def _next(options: argparse.Namespace) -> int:
    try:
        result = conduct_next(
            options.series, results=options.results, runs=options.runs, base=options.base, harnesses=HARNESSES
        )
    except (DefinitionError, ToolMissingError, NotBlindError, SeriesError) as error:
        return _error(error)
    print(json.dumps(result))
    return EXIT_OK


def _verdict(options: argparse.Namespace) -> int:
    try:
        report = derive_report(options.statement, results=options.results)
        location = write_report(report, options.verdicts, options.results)
    except (DefinitionError, VerdictError) as error:
        return _error(error)
    print(json.dumps({"statement": report.statement, "report": str(location), "verdicts": _verdict_lines(report)}))
    return EXIT_OK


def _verdict_lines(report: VerdictReport) -> list[dict]:
    return [
        {
            "evaluation": verdict.evaluation,
            "series": verdict.series,
            "subject": "; ".join(verdict.subjects),
            "verdict": verdict.answer,
            "label": verdict.label,
        }
        for evaluation in report.evaluations
        for verdict in evaluation.verdicts
    ]


def _check(options: argparse.Namespace) -> int:
    try:
        result = check_workspace(load_evaluation(options.evaluation), options.variant, options.workspace)
    except (DefinitionError, ToolMissingError) as error:
        return _error(error)
    print(json.dumps({"outcome": result.outcome, "violations": list(result.violations)}))
    return EXIT_OK if result.outcome == PASS else EXIT_FAILED


def _error(error: Exception) -> int:
    print(json.dumps({"outcome": "error", "message": str(error)}))
    return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
