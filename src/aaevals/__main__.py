"""Command line: the scripts a conductor and an evaluation author call.

    python -m aaevals validate [EVALUATION ...]
    python -m aaevals run EVALUATION --variant LABEL --model MODEL
    python -m aaevals check EVALUATION --variant LABEL --workspace DIRECTORY

`run` and `check` print one JSON object. `check` exits with 0 for pass and 1
for fail; `run` exits with 0 once a run record is stored, whatever the check
says. Both exit with 2 when they could not do their work at all.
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
from aaevals.run import (
    RECORD_FILE,
    NotBlindError,
    RunBrokenError,
    RunRequest,
    conduct_run,
    resolve_evaluation,
    run_directory,
)
from aaevals.validation import validate_evaluation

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

    run = commands.add_parser("run", help="conduct one blind run and store its record")
    run.add_argument("evaluation", help="an evaluation's ID or its directory")
    run.add_argument("--variant", required=True)
    run.add_argument("--model", required=True, help="the subject's model, as the harness names it")
    run.add_argument("--harness", default="claude-code", choices=sorted(HARNESSES))
    run.add_argument("--base", type=Path, default=Path(tempfile.gettempdir()), help="where blind workspaces live")
    run.add_argument("--runs", type=Path, default=Path("runs"), help="where run records are stored")
    run.add_argument("--budget", type=float, default=2.0, help="cost cap of the session in USD")
    run.add_argument("--timeout", type=int, default=900, help="time limit of the session in seconds")
    run.set_defaults(run=_run)

    check = commands.add_parser("check", help="score the workspace of a run")
    check.add_argument("evaluation", type=Path)
    check.add_argument("--variant", required=True)
    check.add_argument("--workspace", required=True, type=Path)
    check.set_defaults(run=_check)
    return parser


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
    except (DefinitionError, ToolMissingError, NotBlindError, RunBrokenError) as error:
        return _error(error)
    location = run_directory(options.runs, record) / RECORD_FILE
    print(json.dumps({"run": record["run"], "outcome": record["check"]["outcome"], "record": str(location)}))
    return EXIT_OK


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
