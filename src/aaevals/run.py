"""One run: a subject works on one variant in a session and a workspace of its own.

A run leaves its record and the subject's files on the machine that ran it,
for a look when a result surprises. They are not published: the repository
keeps the facts of a run in the record of its series.
"""

from __future__ import annotations

import json
import secrets
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from aaevals.blind import RunArea, blind_problems, create_run_area
from aaevals.check import CheckResult, check_workspace
from aaevals.definition import DefinitionError, Evaluation, load_evaluation
from aaevals.harness import Harness, SessionRequest, SessionResult
from aaevals.privacy import redact, redact_files
from aaevals.workspace import prepare_workspace

RECORD_SCHEMA = 2
RECORD_FILE = "record.json"
OUTPUT_DIRECTORY = "output"

# A run whose session ran to its end is completed, and only then is it checked.
# A broken run has no check result: it is neither a pass nor a fail.
COMPLETED, BROKEN = "completed", "broken"


class NotBlindError(Exception):
    """The run was not started, because its session would not have been blind."""


@dataclass(frozen=True)
class RunRequest:
    evaluation: Evaluation
    variant: str
    model: str
    repository: Path
    runs: Path
    base: Path = field(default_factory=lambda: Path(tempfile.gettempdir()))
    budget_usd: float = 2.0
    timeout_seconds: int = 900
    series: str | None = None


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


# --- integration -----------------------------------------------------------


def conduct_run(request: RunRequest, harness: Harness, clock: Callable[[], datetime] = _utc_now) -> dict:
    """Prepare a blind workspace, let the subject work, check the result, and store the run record."""
    started = clock()
    _require_outside(request.base, request.repository)
    area = create_run_area(request.base)
    try:
        prepare_workspace(request.evaluation, request.variant, area.workspace)
        _require_blind(area, request.repository)
        session = harness.start_session(_session_request(request, area))
        check = _check_if_completed(request, area, session)
        private = private_paths(request, area)
        record = redact(build_record(request, _run_id(started), started, clock(), session, check), private)
        store_run(run_directory(request.runs, record), record, area.workspace, private)
        return record
    finally:
        shutil.rmtree(area.directory, ignore_errors=True)


def resolve_evaluation(reference: str, evaluations: Path = Path("evaluations")) -> Evaluation:
    """Find an evaluation by its directory or by its ID."""
    if (Path(reference) / "evaluation.toml").is_file():
        return load_evaluation(Path(reference))
    candidates = sorted(evaluations.glob(f"{reference}*")) if evaluations.is_dir() else []
    for evaluation in (load_evaluation(directory) for directory in candidates if directory.is_dir()):
        if evaluation.id == reference:
            return evaluation
    raise DefinitionError(f"no evaluation '{reference}' in {evaluations}/")


def store_run(directory: Path, record: dict, workspace: Path, private: dict[str, str]) -> None:
    """Keep the record and the subject's files on this machine, for a look when a result surprises."""
    directory.mkdir(parents=True)
    shutil.copytree(workspace, directory / OUTPUT_DIRECTORY)
    redact_files(directory / OUTPUT_DIRECTORY, private)
    (directory / RECORD_FILE).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def _require_outside(base: Path, repository: Path) -> None:
    """Refuse before a single directory is made inside the repository."""
    if repository.resolve() in (base.resolve(), *base.resolve().parents):
        raise NotBlindError("the run would not be blind: the workspace lies inside the repository")


def _require_blind(area: RunArea, repository: Path) -> None:
    problems = blind_problems(area, repository)
    if problems:
        raise NotBlindError("the run would not be blind: " + "; ".join(problems))


def _check_if_completed(request: RunRequest, area: RunArea, session: SessionResult) -> CheckResult | None:
    """What a broken session left behind says nothing about the variant, so it is not checked."""
    return check_workspace(request.evaluation, request.variant, area.workspace) if session.completed else None


# --- operations ------------------------------------------------------------


def private_paths(request: RunRequest, area: RunArea) -> dict[str, str]:
    """Paths that could name the person who ran the evaluation, each with its placeholder."""
    placeholders = {
        area.workspace: "<workspace>",
        area.directory: "<run-area>",
        request.base: "<base>",
        request.repository: "<repository>",
        Path.home(): "<home>",
    }
    return {
        str(form): placeholder
        for path, placeholder in placeholders.items()
        for form in (path, path.resolve())
        if len(str(form)) > 1
    }


def run_directory(runs: Path, record: dict) -> Path:
    return runs / record["evaluation"] / record["run"]


def build_record(
    request: RunRequest,
    run_id: str,
    started: datetime,
    finished: datetime,
    session: SessionResult,
    check: CheckResult | None,
) -> dict:
    """Every fact comes from a script or from the harness, none from an agent's own words."""
    return {
        "schema": RECORD_SCHEMA,
        "run": run_id,
        "series": request.series,
        "status": COMPLETED if session.completed else BROKEN,
        "failure": None if session.completed else session.failure or "the session did not complete",
        "evaluation": request.evaluation.id,
        "statement": request.evaluation.statement,
        "variant": request.variant,
        "started_at": _timestamp(started),
        "finished_at": _timestamp(finished),
        "check": {"outcome": check.outcome, "violations": list(check.violations)} if check else None,
        "subject": {
            "harness": session.harness,
            "harness_version": session.harness_version,
            "model": session.model,
            "models_used": list(session.models_used),
            "requested_model": request.model,
        },
        "usage": asdict(session.usage) if session.usage else None,
        "session": {
            "permission_mode": session.permission_mode,
            "permission_denials": len(session.denied_actions),
            "denied_actions": list(session.denied_actions),
            "active": session.active,
        },
        # conduct_run refuses to start a session unless all of these hold.
        "blind": {
            "workspace_outside_repository": True,
            "own_parent_directory": True,
            "no_instruction_file_above": True,
            "no_claude_md_in_workspace": True,
            "empty_profile": True,
        },
    }


def _session_request(request: RunRequest, area: RunArea) -> SessionRequest:
    return SessionRequest(
        workspace=area.workspace,
        profile=area.profile,
        prompt=request.evaluation.prompt,
        model=request.model,
        budget_usd=request.budget_usd,
        timeout_seconds=request.timeout_seconds,
    )


def _run_id(started: datetime) -> str:
    return f"{started.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(2)}"


def _timestamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
