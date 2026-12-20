"""A series: the planned runs of one evaluation for one subject.

The script owns the plan. The conductor asks for the next run until none
remains; it never decides which variant runs, or how often.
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

SERIES_SCHEMA = 1
SERIES_DIRECTORY = "series"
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
    runs: Path,
    repetitions: int = DEFAULT_REPETITIONS,
    budget_usd: float = 2.0,
    timeout_seconds: int = 900,
    clock: Callable[[], datetime] = _utc_now,
) -> dict:
    """Fix which runs make up the series, before the first of them starts."""
    series = build_series(evaluation, model, harness, repetitions, budget_usd, timeout_seconds, clock())
    store_series(series, runs)
    return series


def conduct_next(
    series_id: str,
    runs: Path,
    base: Path,
    harnesses: Mapping[str, Callable[[], Harness]],
    evaluations: Path = Path("evaluations"),
    clock: Callable[[], datetime] = _utc_now,
) -> dict:
    """Conduct the next planned run, and note in the series that its place is taken."""
    series = load_series(series_id, runs)
    position = next_position(series)
    evaluation = resolve_evaluation(series["evaluation"], evaluations)
    request = run_request(series, position, evaluation, runs, base)
    record = conduct_run(request, harness_of(series, harnesses), clock)
    series = with_run(series, position, record)
    store_series(series, runs)
    return summary(series, record, runs)


def load_series(series_id: str, runs: Path) -> dict:
    """Find a series by its ID, whatever evaluation it belongs to."""
    candidates = sorted(runs.glob(f"*/{SERIES_DIRECTORY}/{series_id}.json")) if _SERIES_ID.fullmatch(series_id) else []
    if not candidates:
        raise SeriesError(f"no series '{series_id}' in {runs}/")
    return json.loads(candidates[0].read_text(encoding="utf-8"))


def store_series(series: dict, runs: Path) -> None:
    location = series_file(series, runs)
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


def series_file(series: dict, runs: Path) -> Path:
    return runs / series["evaluation"] / SERIES_DIRECTORY / f"{series['series']}.json"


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
    taken = {"variant": record["variant"], "run": record["run"], "status": record["status"]}
    return series | {"runs": [taken if index == position else planned for index, planned in enumerate(series["runs"])]}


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
