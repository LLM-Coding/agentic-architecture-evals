"""The page a reader sees: its outline, taken from the rendered document.

Traces: issue #10, acceptance criterion "The check judges the rendered page".
"""

from pathlib import Path

import pytest

from aaevals.definition import DefinitionError, PageCheck, parse_evaluation
from aaevals.page import CodeBlock, Table, outline
from aaevals.rendering import render
from conftest import write

MARKDOWN = """\
# Title

## First

| A | B |
|---|---|
| 1 | `x\\|y` |

```bash
echo hi
```

1. one
2. two
   - sub a
   - sub b

[Home](https://example.org/) and [Other](other.md)
"""

ASCIIDOC = """\
= Title

== First

|===
|A |B

|1 |`x\\|y`
|===

[source,bash]
----
echo hi
----

. one
. two
* sub a
* sub b

https://example.org/[Home] and xref:other.adoc[Other]
"""


@pytest.fixture(params=[("page.md", MARKDOWN), ("page.adoc", ASCIIDOC)], ids=["markdown", "asciidoc"])
def page(request, tmp_path):
    """The same small page in both formats: its outline must be the same."""
    name, source = request.param
    return outline(render(write(tmp_path / name, source)).markup)


def test_outline_names_title_and_sections(page):
    assert page.headings == ((1, "Title"), (2, "First"))


def test_outline_reads_a_table_cell_by_cell(page):
    assert page.tables == (Table(header=("A", "B"), rows=(("1", "x|y"),)),)


def test_outline_reads_a_code_block_with_its_language(page):
    assert page.code_blocks == (CodeBlock(language="bash", text="echo hi"),)


def test_outline_reads_a_list_with_the_list_below_an_item(page):
    (steps,) = page.lists

    assert steps.ordered
    assert [item.text for item in steps.items] == ["one", "two"]
    assert steps.items[0].lists == ()
    (below,) = steps.items[1].lists
    assert not below.ordered
    assert [item.text for item in below.items] == ["sub a", "sub b"]


def test_outline_reads_links_with_text_and_target(page):
    home, other = page.links

    assert (home.text, home.target) == ("Home", "https://example.org/")
    assert other.text == "Other"
    assert other.target in ("other.md", "other.html")


def test_asciidoc_table_without_a_header_row_has_no_header(tmp_path):
    page = outline(render(write(tmp_path / "page.adoc", "|===\n|A |B\n|1 |2\n|===\n")).markup)

    assert page.tables == (Table(header=(), rows=(("A", "B"), ("1", "2"))),)


def test_code_block_without_a_language_has_none(tmp_path):
    page = outline(render(write(tmp_path / "page.md", "```\necho hi\n```\n")).markup)

    assert page.code_blocks == (CodeBlock(language=None, text="echo hi"),)


def test_rendering_reports_the_warnings_of_asciidoctor(tmp_path):
    rendered = render(write(tmp_path / "page.adoc", "= Title\n\n|===\n|A |B\n"))

    assert len(rendered.warnings) == 1
    assert "unterminated table block" in rendered.warnings[0]


def test_rendering_a_sound_document_reports_no_warning(tmp_path):
    assert render(write(tmp_path / "page.adoc", ASCIIDOC)).warnings == ()
    assert render(write(tmp_path / "page.md", MARKDOWN)).warnings == ()


# --- the definition of a page check -------------------------------------------


def definition(check: dict) -> dict:
    return {
        "id": "S-900-E02",
        "statement": "S-900",
        "context": "Handbook",
        "title": "Write a page",
        "task": {"prompt": "Write a page."},
        "variants": {"one": {"title": "One", "documents": ["page.md"]}},
        "check": {"kind": "page", "title": "Title", "sections": ["First"]} | check,
    }


def test_page_check_needs_only_title_and_sections():
    check = parse_evaluation(definition({}), Path("x")).check

    assert isinstance(check, PageCheck)
    assert (check.title, check.sections) == ("Title", ("First",))
    assert (check.table_header, check.table_rows, check.code_text, check.steps, check.links) == ((), (), None, (), ())


def test_page_check_reads_table_code_steps_and_links():
    check = parse_evaluation(
        definition(
            {
                "table": {"header": ["A", "B"], "rows": [["1", "2"]]},
                "code": {"language": "bash", "text": "echo hi"},
                "steps": {"items": ["one", "two"], "bullets": [[], ["sub"]]},
                "links": [{"text": "Home", "target": "https://example\\.org/"}],
                "must_not_show": ["\\]\\("],
            }
        ),
        Path("x"),
    ).check

    assert (check.table_header, check.table_rows) == (("A", "B"), (("1", "2"),))
    assert (check.code_language, check.code_text) == ("bash", "echo hi")
    assert (check.steps, check.bullets) == (("one", "two"), ((), ("sub",)))
    assert (check.links[0].text, check.links[0].target) == ("Home", "https://example\\.org/")
    assert check.must_not_show == ("\\]\\(",)


@pytest.mark.parametrize(
    "check, message",
    [
        ({"table": {"header": ["A", "B"], "rows": [["1"]]}}, "a row of 1 cells under a header of 2"),
        ({"links": [{"text": "Home", "target": "("}]}, "is no regular expression"),
        ({"steps": {"items": ["one"], "bullets": [[], []]}}, "bullets for 2 steps, but 1 steps"),
        ({"must_not_show": ["["]}, "is no regular expression"),
        ({"sections": "First"}, "needs 'sections' as a list of texts"),
    ],
)
def test_malformed_page_check_is_refused(check, message):
    with pytest.raises(DefinitionError, match=message):
        parse_evaluation(definition(check), Path("x"))
