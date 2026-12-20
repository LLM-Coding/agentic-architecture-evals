"""Statements and evaluations as data: their terms, and how to load them.

The terms follow the PRD's "Ubiquitous language" section.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFINITION_FILE = "evaluation.toml"


class DefinitionError(Exception):
    """A statement or an evaluation is missing or malformed."""


@dataclass(frozen=True)
class Context:
    name: str
    mechanism: str


@dataclass(frozen=True)
class Statement:
    id: str
    category: str
    kind: str
    title: str
    practice: str
    contexts: tuple[Context, ...]


@dataclass(frozen=True)
class Variant:
    label: str
    title: str
    documents: tuple[str, ...]


@dataclass(frozen=True)
class FactCheck:
    """Facts are regular expressions over the rendered text of every document."""

    must_contain: tuple[str, ...]
    must_not_contain: tuple[str, ...]


@dataclass(frozen=True)
class Evaluation:
    id: str
    statement: str
    context: str
    title: str
    prompt: str
    variants: tuple[Variant, ...]
    check: FactCheck
    directory: Path

    def variant(self, label: str) -> Variant:
        for variant in self.variants:
            if variant.label == label:
                return variant
        raise DefinitionError(f"{self.id}: no variant '{label}'")

    def variant_directory(self, label: str) -> Path:
        return self.directory / "variants" / label

    def reference_directory(self, label: str) -> Path:
        return self.directory / "reference" / label


# --- integration: files in, terms out -------------------------------------


def load_evaluation(directory: Path) -> Evaluation:
    return parse_evaluation(_read_toml(directory / DEFINITION_FILE, directory.name), directory)


def load_statement(path: Path) -> Statement:
    return parse_statement(_read_toml(path, path.stem), path.stem)


def _read_toml(path: Path, where: str) -> dict:
    if not path.is_file():
        raise DefinitionError(f"{where}: {path.name} is missing")
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise DefinitionError(f"{where}: {path.name} is not valid TOML: {error}") from error


# --- operations: plain data in, terms out ---------------------------------


def parse_evaluation(data: dict, directory: Path) -> Evaluation:
    where = directory.name
    task = _table(data, "task", where)
    check = _table(data, "check", where)
    variants = _table(data, "variants", where)
    return Evaluation(
        id=_text(data, "id", where, "evaluation.toml"),
        statement=_text(data, "statement", where, "evaluation.toml"),
        context=_text(data, "context", where, "evaluation.toml"),
        title=_text(data, "title", where, "evaluation.toml"),
        prompt=_text(task, "prompt", where, "[task]").strip(),
        variants=tuple(_parse_variant(label, table, where) for label, table in variants.items()),
        check=_parse_check(check, where),
        directory=directory,
    )


def parse_statement(data: dict, where: str) -> Statement:
    return Statement(
        id=_text(data, "id", where, "the statement"),
        category=_text(data, "category", where, "the statement"),
        kind=_text(data, "kind", where, "the statement"),
        title=_text(data, "title", where, "the statement"),
        practice=_text(data, "practice", where, "the statement"),
        contexts=tuple(
            Context(
                name=_text(context, "name", where, "[[contexts]]"),
                mechanism=_text(context, "mechanism", where, "[[contexts]]").strip(),
            )
            for context in data.get("contexts", [])
        ),
    )


def _parse_variant(label: str, table: dict, where: str) -> Variant:
    section = f"[variants.{label}]"
    return Variant(
        label=label,
        title=_text(table, "title", where, section),
        documents=_texts(table, "documents", where, section),
    )


def _parse_check(table: dict, where: str) -> FactCheck:
    kind = _text(table, "kind", where, "[check]")
    if kind != "facts":
        raise DefinitionError(f"{where}: [check] has unknown kind '{kind}'")
    check = FactCheck(
        must_contain=_texts(table, "must_contain", where, "[check]"),
        must_not_contain=_texts(table, "must_not_contain", where, "[check]", required=False),
    )
    for pattern in check.must_contain + check.must_not_contain:
        _require_regular_expression(pattern, where)
    return check


def _require_regular_expression(pattern: str, where: str) -> None:
    try:
        re.compile(pattern)
    except re.error as error:
        raise DefinitionError(f"{where}: [check] fact '{pattern}' is no regular expression: {error}") from error


def _table(data: dict, key: str, where: str) -> dict:
    value = data.get(key)
    if not isinstance(value, dict) or not value:
        raise DefinitionError(f"{where}: evaluation.toml needs [{key}]")
    return value


def _text(table: dict, key: str, where: str, section: str) -> str:
    value = table.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DefinitionError(f"{where}: {section} needs '{key}'")
    return value


def _texts(table: dict, key: str, where: str, section: str, required: bool = True) -> tuple[str, ...]:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise DefinitionError(f"{where}: {section} needs '{key}' as a list of texts")
    if required and not value:
        raise DefinitionError(f"{where}: {section} needs '{key}'")
    return tuple(value)
