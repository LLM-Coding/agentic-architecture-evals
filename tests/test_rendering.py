"""Rendering: a document becomes the text a reader sees.

Traces: issue #4, analysis decision 2 "Render before matching".
"""

import pytest

from aaevals.rendering import RenderError, html_to_text, render_text
from conftest import write


def test_html_to_text_drops_tags_and_entities_and_collapses_whitespace():
    assert html_to_text("<p>Tom &amp;\n  Jerry</p>\n<p>run</p>") == "Tom & Jerry run"


def test_markdown_markup_does_not_split_a_fact(tmp_path):
    document = write(tmp_path / "handbook.md", "The house has a **green** door.\n")

    assert render_text(document) == "The house has a green door."


def test_asciidoc_markup_does_not_split_a_fact(tmp_path):
    document = write(tmp_path / "handbook.adoc", "The house has a *green* door.\n")

    assert render_text(document) == "The house has a green door."


def test_asciidoc_include_is_resolved(tmp_path):
    write(tmp_path / "shared" / "door.adoc", "The house has a green door.\n")
    document = write(tmp_path / "handbook.adoc", "= Handbook\n\ninclude::shared/door.adoc[]\n")

    assert render_text(document) == "Handbook The house has a green door."


def test_asciidoc_table_of_contents_does_not_repeat_the_headings(tmp_path):
    document = write(tmp_path / "handbook.adoc", "= Handbook\n:toc:\n\n== Door\n\nGreen.\n")

    assert render_text(document) == "Handbook Door Green."


def test_broken_asciidoc_include_does_not_stop_the_rendering(tmp_path):
    document = write(tmp_path / "handbook.adoc", "= Handbook\n\ninclude::shared/missing.adoc[]\n\nThe end.\n")

    text = render_text(document)

    assert text.startswith("Handbook")
    assert text.endswith("The end.")


def test_asciidoc_include_cannot_leave_the_document_directory(tmp_path):
    write(tmp_path / "secret.adoc", "The house has a green door.\n")
    document = write(tmp_path / "docs" / "handbook.adoc", "= Handbook\n\ninclude::../secret.adoc[]\n")

    assert "green door" not in render_text(document)


def test_unknown_file_type_is_an_error(tmp_path):
    document = write(tmp_path / "handbook.rst", "The house has a green door.\n")

    with pytest.raises(RenderError, match="handbook.rst"):
        render_text(document)
