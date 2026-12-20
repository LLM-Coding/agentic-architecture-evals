"""Rendering: turn a document into what a reader sees.

Checks look at the rendered document, so markup alone can neither hide a fact
nor fake one, and an AsciiDoc include counts where it is included.
"""

from __future__ import annotations

import html
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from markdown_it import MarkdownIt

from aaevals.errors import ToolMissingError

ASCIIDOCTOR_TIMEOUT_SECONDS = 60


class RenderError(Exception):
    """This document cannot be rendered."""


@dataclass(frozen=True)
class Rendered:
    """A document as HTML, with what the renderer complained about."""

    markup: str
    warnings: tuple[str, ...] = ()


def render(document: Path) -> Rendered:
    renderer = _RENDERERS.get(document.suffix)
    if renderer is None:
        raise RenderError(f"{document.name}: no renderer for '{document.suffix}' files")
    return renderer(document)


def render_text(document: Path) -> str:
    return html_to_text(render(document).markup)


def html_to_text(markup: str) -> str:
    without_tags = re.sub(r"<[^>]+>", "", markup)
    return re.sub(r"\s+", " ", html.unescape(without_tags)).strip()


def _render_markdown(document: Path) -> Rendered:
    """A Markdown renderer never complains: what it cannot read, it shows as text."""
    return Rendered(MarkdownIt("commonmark").enable("table").render(document.read_text(encoding="utf-8")))


def _render_asciidoc(document: Path) -> Rendered:
    """Render with Asciidoctor in safe mode: includes stay inside the document's directory.

    The title is shown and the table of contents is not, so the text matches
    what a Markdown renderer makes of the same content.
    """
    asciidoctor = shutil.which("asciidoctor")
    if asciidoctor is None:
        raise ToolMissingError("asciidoctor is not installed; try 'gem install asciidoctor'")
    command = [asciidoctor, "-S", "safe", "-e", "-a", "showtitle", "-a", "toc!", "-o", "-", document.name]
    try:
        result = subprocess.run(
            command, cwd=document.parent, capture_output=True, text=True, timeout=ASCIIDOCTOR_TIMEOUT_SECONDS
        )
    except subprocess.TimeoutExpired as error:
        raise RenderError(f"{document.name}: rendering took longer than {ASCIIDOCTOR_TIMEOUT_SECONDS} s") from error
    if result.returncode != 0:
        raise RenderError(f"{document.name}: does not render: {result.stderr.strip()}")
    return Rendered(result.stdout, _warnings(result.stderr))


def _warnings(complaints: str) -> tuple[str, ...]:
    return tuple(line.strip().removeprefix("asciidoctor: ") for line in complaints.splitlines() if line.strip())


_RENDERERS = {".md": _render_markdown, ".adoc": _render_asciidoc}
