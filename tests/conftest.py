"""Shared test helpers: build a small evaluation on disk."""

from __future__ import annotations

from pathlib import Path

import pytest

STATEMENT = """\
id = "S-900"
category = "Format"
kind = "comparison"
title = "One file vs. two files"
practice = "Keep a fact in one file instead of two."

[[contexts]]
name = "Handbook"
mechanism = "One file needs one edit; two files need two."
"""

EVALUATION = """\
id = "S-900-E01"
statement = "S-900"
context = "Handbook"
title = "Change the colour"

[task]
prompt = "The door is now green instead of red. Update the documentation."

[variants.single]
title = "One file"
documents = ["handbook.md"]

[variants.double]
title = "Two files"
documents = ["handbook.md", "manual.md"]

[check]
kind = "facts"
must_contain = ['\\bgreen door\\b']
must_not_contain = ['\\bred door\\b']
"""


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A repository with one statement and one valid evaluation."""
    write(tmp_path / "statements" / "S-900.toml", STATEMENT)
    evaluation = tmp_path / "evaluations" / "S-900-E01-change-the-colour"
    write(evaluation / "evaluation.toml", EVALUATION)
    write(evaluation / "variants" / "single" / "handbook.md", "# Handbook\n\nThe house has a red door.\n")
    write(evaluation / "variants" / "double" / "handbook.md", "# Handbook\n\nThe house has a red door.\n")
    write(evaluation / "variants" / "double" / "manual.md", "# Manual\n\nPaint the red door every year.\n")
    write(evaluation / "reference" / "single" / "handbook.md", "# Handbook\n\nThe house has a green door.\n")
    write(evaluation / "reference" / "double" / "handbook.md", "# Handbook\n\nThe house has a green door.\n")
    write(evaluation / "reference" / "double" / "manual.md", "# Manual\n\nPaint the green door every year.\n")
    return tmp_path


@pytest.fixture
def evaluation_directory(repository: Path) -> Path:
    return repository / "evaluations" / "S-900-E01-change-the-colour"
