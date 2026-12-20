"""Command line: the scripts a conductor and an evaluation author call.

    python -m aaevals validate [EVALUATION ...]
    python -m aaevals check EVALUATION --variant LABEL --workspace DIRECTORY

`check` prints one JSON object and exits with 0 for pass, 1 for fail,
and 2 when it could not check at all.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aaevals.check import PASS, check_workspace
from aaevals.definition import DefinitionError, load_evaluation
from aaevals.rendering import ToolMissingError
from aaevals.validation import validate_evaluation

EXIT_OK, EXIT_FAILED, EXIT_ERROR = 0, 1, 2


def main(arguments: list[str] | None = None) -> int:
    options = _parser().parse_args(arguments)
    return options.run(options)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="aaevals", description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(required=True)

    validate = commands.add_parser("validate", help="prove that evaluations are complete, blind, and able to judge")
    validate.add_argument("evaluations", nargs="*", type=Path, help="default: every directory in ./evaluations")
    validate.set_defaults(run=_validate)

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


def _check(options: argparse.Namespace) -> int:
    try:
        result = check_workspace(load_evaluation(options.evaluation), options.variant, options.workspace)
    except (DefinitionError, ToolMissingError) as error:
        print(json.dumps({"outcome": "error", "message": str(error)}))
        return EXIT_ERROR
    print(json.dumps({"outcome": result.outcome, "violations": list(result.violations)}))
    return EXIT_OK if result.outcome == PASS else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
