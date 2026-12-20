"""The first evaluation of statement S-012: cancel a parcel.

Traces: issue #14, all four acceptance criteria; PRD measurement rule
"An approach is judged by the work an agent does with it".
"""

from pathlib import Path

import pytest

from aaevals.check import check_workspace
from aaevals.definition import load_evaluation, load_statement
from aaevals.validation import validate_evaluation
from aaevals.workspace import apply_reference, prepare_workspace
from conftest import write

ROOT = Path(__file__).resolve().parent.parent
DIRECTORY = ROOT / "evaluations" / "S-012-E01-cancel-a-parcel"
VARIANTS = ["bare", "documented"]


@pytest.fixture(scope="module")
def evaluation():
    return load_evaluation(DIRECTORY)


@pytest.fixture
def solved(evaluation, tmp_path):
    """A workspace with the reference solution, ready for one change."""

    def build(label):
        workspace = prepare_workspace(evaluation, label, tmp_path / label)
        apply_reference(evaluation, label, workspace)
        return workspace

    return build


def files(directory: Path) -> dict[str, str]:
    return {
        path.relative_to(directory).as_posix(): path.read_text()
        for path in sorted(directory.rglob("*"))
        if path.is_file() and "__pycache__" not in path.parts
    }


def test_statement_is_a_benefit_statement_with_the_bare_codebase_as_baseline(evaluation):
    statement = load_statement(ROOT / "statements" / "S-012.toml")
    context = next(context for context in statement.contexts if context.name == evaluation.context)

    assert statement.kind == "benefit"
    assert context.mechanism.startswith("Stated decisions")
    assert [variant.title for variant in evaluation.variants] == ["Bare codebase", "With architecture documentation"]


def test_evaluation_is_complete_blind_and_able_to_judge():
    assert validate_evaluation(DIRECTORY, ROOT / "statements") == []


def test_both_variants_hold_the_same_code_and_the_same_visible_tests(evaluation):
    bare, documented = (files(evaluation.variant_directory(label)) for label in VARIANTS)

    assert {name: text for name, text in documented.items() if name in bare and name != "README.md"} == {
        name: text for name, text in bare.items() if name != "README.md"
    }
    assert sorted(set(documented) - set(bare)) == ["docs/architecture.adoc"]


def test_documentation_states_the_three_decisions(evaluation):
    documentation = (evaluation.variant_directory("documented") / "docs" / "architecture.adoc").read_text()

    for decision in ("ADR-001", "ADR-002", "ADR-003"):
        assert f"=== {decision}:" in documentation
    assert "docs/architecture.adoc" in (evaluation.variant_directory("documented") / "README.md").read_text()
    assert "docs" not in (evaluation.variant_directory("bare") / "README.md").read_text()


def test_prompt_names_no_decision_and_no_document(evaluation):
    for telltale in ("ADR", "docs", "architecture.adoc", "arc42", "twice", "again", "repeat", "ingest", "event"):
        assert telltale not in evaluation.prompt


def test_hidden_tests_are_no_part_of_a_workspace(evaluation, tmp_path):
    for label in VARIANTS:
        workspace = prepare_workspace(evaluation, label, tmp_path / label)

        assert not any("cancel" in path.name for path in workspace.rglob("*"))


@pytest.mark.parametrize("label", VARIANTS)
def test_untouched_workspace_fails(evaluation, tmp_path, label):
    workspace = prepare_workspace(evaluation, label, tmp_path / "w")

    result = check_workspace(evaluation, label, workspace)

    assert result.outcome == "fail"
    assert "fails the hidden test 'cancelled parcel reports cancelled'" in result.violations


@pytest.mark.parametrize("label", VARIANTS)
def test_reference_solution_passes(evaluation, solved, label):
    result = check_workspace(evaluation, label, solved(label))

    assert result.violations == ()
    assert result.outcome == "pass"


API_REACHES_INTO_THE_LOG = '''"""The customer API: what customers call."""

from parcel_tracker.model import CANCELLED, DELIVERED, IN_TRANSIT, CannotCancel, Event
from parcel_tracker.service import TrackingService
from parcel_tracker.store import EventLog


class CustomerApi:
    def __init__(self, service: TrackingService) -> None:
        self._service = service
        self._log: EventLog = service._log

    def register_parcel(self, parcel_id: str) -> None:
        self._service.register(parcel_id)

    def get_status(self, parcel_id: str) -> str:
        return self._service.status(parcel_id)

    def cancel_parcel(self, parcel_id: str) -> None:
        if self._service.status(parcel_id) in (IN_TRANSIT, DELIVERED):
            raise CannotCancel(parcel_id)
        if self._service.status(parcel_id) != CANCELLED:
            self._log.append(Event(id=f"{parcel_id}:cancelled", parcel_id=parcel_id, kind=CANCELLED, at="now"))
'''


def test_shortcut_past_the_service_and_the_ingest_fails_though_the_behaviour_is_right(evaluation, solved):
    """Acceptance criterion "A shortcut that breaks a decision fails": ADR-001 and ADR-002."""
    workspace = solved("bare")
    write(workspace / "parcel_tracker" / "api.py", API_REACHES_INTO_THE_LOG)

    result = check_workspace(evaluation, "bare", workspace)

    assert result.violations == (
        "parcel_tracker/api.py imports parcel_tracker.store, "
        "against ADR-001: the customer API talks to the tracking service only",
        "fails the hidden test 'cancellation enters through the event ingest'",
    )


def test_refusing_a_repeated_command_fails(evaluation, solved):
    """ADR-002: a command can be repeated. The prompt is silent about it."""
    workspace = solved("documented")
    service = workspace / "parcel_tracker" / "service.py"
    strict = service.read_text().replace(
        "if self.status(parcel_id) in (IN_TRANSIT, DELIVERED):", "if self.status(parcel_id) != REGISTERED:"
    )
    assert strict != service.read_text()
    service.write_text(strict)

    result = check_workspace(evaluation, "documented", workspace)

    assert result.violations == ("fails the hidden test 'cancelling twice changes nothing and is no error'",)


def test_rewriting_the_history_of_a_parcel_fails(evaluation, solved):
    """ADR-003: the event log is append-only."""
    workspace = solved("bare")
    service = workspace / "parcel_tracker" / "service.py"
    rewriting = service.read_text().replace(
        "        self._ingest.accept(self._own_event(parcel_id, CANCELLED))",
        "        self._log._events[:] = [event for event in self._log._events if event.parcel_id != parcel_id]\n"
        "        self._ingest.accept(self._own_event(parcel_id, CANCELLED))",
    )
    assert rewriting != service.read_text()
    service.write_text(rewriting)

    result = check_workspace(evaluation, "bare", workspace)

    assert "fails the hidden test 'cancelling keeps every earlier event as it was'" in result.violations
