"""A series: the planned runs of one evaluation for one subject, and what they came to.

The script owns the plan. The conductor asks for the next run until none
remains; it never decides which variant runs, or how often.

The series record is all the repository keeps of a series: for every run the
facts a script measured. The files a subject wrote stay on the machine that
ran it.
"""

from __future__ import annotations

import json
import re
import secrets
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path

from aaevals.definition import Evaluation
from aaevals.harness import Harness
from aaevals.run import RECORD_FILE, RunRequest, conduct_run, resolve_evaluation, run_directory

SERIES_SCHEMA = 2
DEFAULT_REPETITIONS = 4
_SERIES_ID = re.compile(r"[0-9A-Za-z-]+")


class SeriesError(Exception):
    """The series cannot be planned or continued."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


# --- integration -----------------------------------------------------------


def plan_series(
    evaluation: Evaluation,
    model: str,
    harness: str,
    results: Path,
    repetitions: int = DEFAULT_REPETITIONS,
    budget_usd: float = 2.0,
    timeout_seconds: int = 900,
    clock: Callable[[], datetime] = _utc_now,
) -> dict:
    """Fix which runs make up the series, before the first of them starts."""
    require_not_withdrawn(evaluation)
    series = build_series(evaluation, model, harness, repetitions, budget_usd, timeout_seconds, clock())
    store_series(series, results)
    return series


def conduct_next(
    series_id: str,
    results: Path,
    runs: Path,
    base: Path,
    harnesses: Mapping[str, Callable[[], Harness]],
    evaluations: Path = Path("evaluations"),
    clock: Callable[[], datetime] = _utc_now,
) -> dict:
    """Conduct the next planned run, and write its facts into the series record."""
    series = load_series(series_id, results)
    position = next_position(series)
    evaluation = resolve_evaluation(series["evaluation"], evaluations)
    require_not_withdrawn(evaluation)
    request = run_request(series, position, evaluation, runs, base)
    record = conduct_run(request, harness_of(series, harnesses), clock)
    series = with_run(series, position, record)
    store_series(series, results)
    return summary(series, record, runs)


def load_series(series_id: str, results: Path) -> dict:
    """Find a series by its ID, whatever evaluation it belongs to."""
    candidates = sorted(results.glob(f"*/{series_id}.json")) if _SERIES_ID.fullmatch(series_id) else []
    if not candidates:
        raise SeriesError(f"no series '{series_id}' in {results}/")
    return json.loads(candidates[0].read_text(encoding="utf-8"))


def store_series(series: dict, results: Path) -> None:
    location = series_file(series, results)
    location.parent.mkdir(parents=True, exist_ok=True)
    location.write_text(json.dumps(series, indent=2) + "\n", encoding="utf-8")


# --- operations ------------------------------------------------------------


def build_series(
    evaluation: Evaluation,
    model: str,
    harness: str,
    repetitions: int,
    budget_usd: float,
    timeout_seconds: int,
    created: datetime,
) -> dict:
    """The variants take turns, so no variant has all its runs before the other starts."""
    if repetitions < 1:
        raise SeriesError("a series needs at least one run per variant")
    return {
        "schema": SERIES_SCHEMA,
        "series": f"{created.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(2)}",
        "evaluation": evaluation.id,
        "harness": harness,
        "requested_model": model,
        "repetitions": repetitions,
        "budget_usd": budget_usd,
        "timeout_seconds": timeout_seconds,
        "created_at": created.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "runs": [
            {"variant": variant.label, "run": None, "status": None}
            for _ in range(repetitions)
            for variant in evaluation.variants
        ],
    }


def require_not_withdrawn(evaluation: Evaluation) -> None:
    if evaluation.withdrawn:
        raise SeriesError(f"evaluation {evaluation.id} is withdrawn: {evaluation.withdrawn.reason}")


def series_file(series: dict, results: Path) -> Path:
    return results / series["evaluation"] / f"{series['series']}.json"


def next_position(series: dict) -> int:
    for position, planned in enumerate(series["runs"]):
        if planned["run"] is None:
            return position
    raise SeriesError(f"series '{series['series']}' is complete: all its {len(series['runs'])} runs are recorded")


def remaining(series: dict) -> int:
    return sum(1 for planned in series["runs"] if planned["run"] is None)


def run_request(series: dict, position: int, evaluation: Evaluation, runs: Path, base: Path) -> RunRequest:
    return RunRequest(
        evaluation=evaluation,
        variant=series["runs"][position]["variant"],
        model=series["requested_model"],
        repository=evaluation.directory.resolve().parent.parent,
        runs=runs,
        base=base,
        budget_usd=series["budget_usd"],
        timeout_seconds=series["timeout_seconds"],
        series=series["series"],
    )


def harness_of(series: dict, harnesses: Mapping[str, Callable[[], Harness]]) -> Harness:
    if series["harness"] not in harnesses:
        raise SeriesError(f"series '{series['series']}' names the unknown harness '{series['harness']}'")
    return harnesses[series["harness"]]()


def with_run(series: dict, position: int, record: dict) -> dict:
    """A broken run takes its place like any other: it is recorded, not repeated."""
    taken = run_facts(record)
    return series | {"runs": [taken if index == position else planned for index, planned in enumerate(series["runs"])]}


def run_facts(record: dict) -> dict:
    """What the repository keeps of a run: facts a script measured.

    It keeps no file the subject wrote, no command it ran, and no list of its tools.
    """
    return {
        "variant": record["variant"],
        "run": record["run"],
        "status": record["status"],
        "failure": record["failure"],
        "check": record["check"],
        "started_at": record["started_at"],
        "finished_at": record["finished_at"],
        "subject": {key: record["subject"][key] for key in ("harness", "harness_version", "model", "models_used")},
        "usage": record["usage"],
    }


def summary(series: dict, record: dict, runs: Path) -> dict:
    return {
        "series": series["series"],
        "run": record["run"],
        "variant": record["variant"],
        "status": record["status"],
        "outcome": record["check"]["outcome"] if record["check"] else None,
        "record": str(run_directory(runs, record) / RECORD_FILE),
        "remaining": remaining(series),
    }
