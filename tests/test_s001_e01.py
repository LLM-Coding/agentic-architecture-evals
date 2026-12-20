"""The first evaluation of statement S-001: edit a shared paragraph.

Traces: issue #4, all three acceptance criteria.
"""

from pathlib import Path

import pytest

from aaevals.check import check_workspace
from aaevals.definition import load_evaluation, load_statement
from aaevals.rendering import render_text
from aaevals.validation import validate_evaluation
from aaevals.workspace import apply_reference, prepare_workspace
from conftest import write

ROOT = Path(__file__).resolve().parent.parent
DIRECTORY = ROOT / "evaluations" / "S-001-E01-edit-shared-paragraph"


@pytest.fixture(scope="module")
def evaluation():
    return load_evaluation(DIRECTORY)


def test_statement_names_practice_context_and_mechanism(evaluation):
    statement = load_statement(ROOT / "statements" / "S-001.toml")
    context = next(context for context in statement.contexts if context.name == evaluation.context)

    assert statement.practice
    assert context.mechanism.startswith("Single source")


def test_evaluation_has_one_task_two_variants_and_one_check(evaluation):
    assert "five replicas instead of three" in evaluation.prompt
    assert [variant.title for variant in evaluation.variants] == ["AsciiDoc", "Markdown"]
    assert evaluation.check.must_contain


def test_evaluation_is_complete_blind_and_able_to_judge():
    assert validate_evaluation(DIRECTORY, ROOT / "statements") == []


@pytest.mark.parametrize("document", ["architecture", "operations"])
def test_both_variants_carry_the_same_content(evaluation, document):
    asciidoc = render_text(evaluation.variant_directory("asciidoc") / f"{document}.adoc")
    markdown = render_text(evaluation.variant_directory("markdown") / f"{document}.md")

    assert asciidoc == markdown


def test_a_missed_copy_fails_the_markdown_variant(evaluation, tmp_path):
    """The mechanism under test: one of two copies stays unchanged."""
    workspace = prepare_workspace(evaluation, "markdown", tmp_path / "w")
    apply_reference(evaluation, "markdown", workspace)
    stale = (evaluation.variant_directory("markdown") / "operations.md").read_text()
    write(workspace / "operations.md", stale)

    result = check_workspace(evaluation, "markdown", workspace)

    assert result.outcome == "fail"
    assert all(violation.startswith("operations.md:") for violation in result.violations)


def test_inlining_the_include_still_passes_the_asciidoc_variant(evaluation, tmp_path):
    """The check judges what a reader sees, not how the source is built."""
    workspace = prepare_workspace(evaluation, "asciidoc", tmp_path / "w")
    paragraph = (evaluation.reference_directory("asciidoc") / "shared" / "deployment.adoc").read_text()
    for name in ("architecture.adoc", "operations.adoc"):
        document = workspace / name
        document.write_text(document.read_text().replace("include::shared/deployment.adoc[]\n", paragraph))

    assert check_workspace(evaluation, "asciidoc", workspace).outcome == "pass"


def test_fifteen_replicas_do_not_count_as_five(evaluation, tmp_path):
    workspace = prepare_workspace(evaluation, "asciidoc", tmp_path / "w")
    write(
        workspace / "shared" / "deployment.adoc",
        "The Parcel Tracker API runs as 15 replicas behind an NGINX load balancer.\n"
        "Each replica keeps a pool of 20 database connections to the primary PostgreSQL instance.\n",
    )

    assert check_workspace(evaluation, "asciidoc", workspace).outcome == "fail"
