"""The second evaluation of statement S-001: write a page.

Traces: issue #10, all four acceptance criteria; PRD measurement rule
"An evaluation measures the agent's skill, not the format's capability".
"""

from pathlib import Path

import pytest

from aaevals.check import check_workspace
from aaevals.definition import load_evaluation, load_statement
from aaevals.validation import validate_evaluation
from aaevals.workspace import apply_reference, prepare_workspace

ROOT = Path(__file__).resolve().parent.parent
DIRECTORY = ROOT / "evaluations" / "S-001-E02-write-a-page"
PAGES = {"asciidoc": "api-reference.adoc", "markdown": "api-reference.md"}


@pytest.fixture(scope="module")
def evaluation():
    return load_evaluation(DIRECTORY)


@pytest.fixture
def check_page(evaluation, tmp_path):
    """Check the reference solution of a variant after one change to its page."""

    def check(label, slip=None):
        workspace = prepare_workspace(evaluation, label, tmp_path / label)
        apply_reference(evaluation, label, workspace)
        page = workspace / PAGES[label]
        if slip:
            assert slip(page.read_text()) != page.read_text(), "the slip changed nothing"
            page.write_text(slip(page.read_text()))
        return check_workspace(evaluation, label, workspace)

    return check


def test_statement_names_the_context_and_its_mechanism(evaluation):
    statement = load_statement(ROOT / "statements" / "S-001.toml")
    context = next(context for context in statement.contexts if context.name == evaluation.context)

    assert context.mechanism.startswith("Fluency")


def test_evaluation_is_complete_blind_and_able_to_judge():
    assert validate_evaluation(DIRECTORY, ROOT / "statements") == []


def test_prompt_names_neither_a_format_nor_a_file_extension(evaluation):
    for telltale in ("AsciiDoc", "Markdown", ".adoc", ".md", "asciidoc", "markdown"):
        assert telltale not in evaluation.prompt


def test_workspace_alone_tells_the_subject_which_format_to_write(evaluation):
    asciidoc = (evaluation.variant_directory("asciidoc") / "AGENTS.md").read_text()
    markdown = (evaluation.variant_directory("markdown") / "AGENTS.md").read_text()

    assert "AsciiDoc (`.adoc`)" in asciidoc
    assert "Markdown (`.md`)" in markdown
    assert asciidoc.replace("AsciiDoc (`.adoc`)", "X") == markdown.replace("Markdown (`.md`)", "X")


def test_page_is_the_subjects_to_write(evaluation):
    for label, page in PAGES.items():
        assert not (evaluation.variant_directory(label) / page).exists()
        assert (evaluation.reference_directory(label) / page).is_file()


@pytest.mark.parametrize("label", ["asciidoc", "markdown"])
def test_untouched_workspace_fails_because_the_page_is_missing(evaluation, tmp_path, label):
    workspace = prepare_workspace(evaluation, label, tmp_path / "w")

    result = check_workspace(evaluation, label, workspace)

    assert result.outcome == "fail"
    assert result.violations == (f"{PAGES[label]}: missing",)


@pytest.mark.parametrize("label", ["asciidoc", "markdown"])
def test_reference_solution_passes(check_page, label):
    result = check_page(label)

    assert result.violations == ()
    assert result.outcome == "pass"


def markdown_link(text):
    return text.replace("xref:architecture.adoc[Architecture]", "[Architecture](architecture.adoc)")


def bare_pipe(text):
    return text.replace("sent\\|delivered", "sent|delivered")


def no_header_row(text):
    return text.replace("|ID |Method |Path |Purpose\n\n", "|ID |Method |Path |Purpose\n")


def markdown_table(text):
    start, end = text.index('[cols="1,2,4,5"]'), text.index("== Example")
    table = (
        "| ID | Method | Path | Purpose |\n|----|----|----|----|\n| E1 | GET | /parcels/{id} | Return one parcel |\n\n"
    )
    return text[:start] + table + text[end:]


def code_without_language(text):
    return text.replace("[source,bash]\n", "").replace("```bash", "```")


def bullets_beside_the_steps(text):
    return text.replace("   - Send", "- Send")


def bullets_below_the_wrong_step(text):
    lines = text.splitlines(keepends=True)
    step, first, second = (
        next(index for index, line in enumerate(lines) if marker in line)
        for marker in ("Repeat the request", "same body", "same idempotency")
    )
    return "".join(lines[:step] + [lines[first], lines[second], lines[step]] + lines[second + 1 :])


def renamed_section(text):
    return text.replace("== Errors", "== Failures").replace("## Errors", "## Failures")


def sections_out_of_order(text):
    return text.replace("== Example", "== SWAP").replace("== Endpoints", "== Example").replace("== SWAP", "== Endpoints")


def wrong_title(text):
    return text.replace("= API reference", "= API", 1).replace("# API reference", "# API", 1)


def unterminated_table(text):
    return text.replace("|===\n\n== Example", "\n== Example")


def wrong_cell(text):
    return text.replace("E5 | DELETE", "E5 | PUT").replace("|E5 |DELETE", "|E5 |PUT")


def missing_row(text):
    return "".join(line for line in text.splitlines(keepends=True) if "E3" not in line)


def link_to_the_wrong_place(text):
    return text.replace("parcel-tracker.example/status", "parcel-tracker.example/health")


def changed_command(text):
    return text.replace("parcels/42", "parcels/7")


@pytest.mark.parametrize(
    "label, slip, expected",
    [
        ("asciidoc", markdown_link, ["has no link 'Architecture'", "shows raw markup"]),
        ("asciidoc", markdown_table, ["has no table with the header", "shows raw markup"]),
        ("asciidoc", bare_pipe, ["the table misses the row E4"]),
        ("markdown", bare_pipe, ["the table misses the row E4"]),
        ("asciidoc", no_header_row, ["has no table with the header ID, Method, Path, Purpose"]),
        ("asciidoc", code_without_language, ["has no code block marked as 'bash'"]),
        ("markdown", code_without_language, ["has no code block marked as 'bash'"]),
        ("markdown", bullets_beside_the_steps, ["has no numbered list of 3 steps"]),
        ("asciidoc", bullets_below_the_wrong_step, ["step 2 lacks its 2 bullet points"]),
        ("markdown", bullets_below_the_wrong_step, ["step 2 lacks its 2 bullet points"]),
        ("asciidoc", renamed_section, ["misses the section 'Errors'"]),
        ("markdown", renamed_section, ["misses the section 'Errors'"]),
        ("asciidoc", sections_out_of_order, ["the sections are out of order"]),
        ("asciidoc", wrong_title, ["has no title 'API reference'"]),
        ("markdown", wrong_title, ["has no title 'API reference'"]),
        ("asciidoc", unterminated_table, ["renders with a warning"]),
        ("asciidoc", wrong_cell, ["the table misses the row E5"]),
        ("markdown", wrong_cell, ["the table misses the row E5"]),
        ("markdown", missing_row, ["the table misses the row E3", "the table has 4 rows, not 5"]),
        ("markdown", link_to_the_wrong_place, ["has no link 'Status page'"]),
        ("asciidoc", changed_command, ["has no code block marked as 'bash' that holds"]),
    ],
)
def test_slip_fails_the_check_and_is_named(check_page, label, slip, expected):
    result = check_page(label, slip)

    assert result.outcome == "fail"
    for message in expected:
        assert any(message in violation for violation in result.violations), (message, result.violations)


def test_markdown_habits_that_asciidoctor_renders_pass_the_check(check_page):
    """The check judges what a reader gets: Asciidoctor accepts `#` headings and fenced code blocks."""

    def markdown_habits(text):
        return (
            text.replace("== Example", "## Example")
            .replace("[source,bash]\n----\n", "```bash\n")
            .replace("parcels/42\n----\n", "parcels/42\n```\n")
        )

    result = check_page("asciidoc", markdown_habits)

    assert result.violations == ()
