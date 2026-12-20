"""Workspaces: the files a subject starts from."""

from __future__ import annotations

import shutil
from pathlib import Path

from aaevals.definition import Evaluation


def prepare_workspace(evaluation: Evaluation, variant_label: str, target: Path) -> Path:
    """Copy the variant's files, and nothing else, into the target directory."""
    evaluation.variant(variant_label)
    shutil.copytree(evaluation.variant_directory(variant_label), target)
    return target


def apply_reference(evaluation: Evaluation, variant_label: str, workspace: Path) -> None:
    """Lay the variant's reference solution over the workspace."""
    shutil.copytree(evaluation.reference_directory(variant_label), workspace, dirs_exist_ok=True)
