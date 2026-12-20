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
class LinkCheck:
    """A link a page must hold. The target is a regular expression over the whole target."""

    text: str
    target: str


@dataclass(frozen=True)
class PageCheck:
    """What a reader must find on the rendered page. Only title and sections are required.

    Steps and bullets are regular expressions, one per item, in order.
    """

    title: str
    sections: tuple[str, ...]
    table_header: tuple[str, ...] = ()
    table_rows: tuple[tuple[str, ...], ...] = ()
    code_language: str | None = None
    code_text: str | None = None
    steps: tuple[str, ...] = ()
    bullets: tuple[tuple[str, ...], ...] = ()
    links: tuple[LinkCheck, ...] = ()
    must_not_show: tuple[str, ...] = ()


@dataclass(frozen=True)
class ImportRule:
    """A module that must not import certain others. The rule says which decision that keeps."""

    module: str
    forbidden: tuple[str, ...]
    rule: str


@dataclass(frozen=True)
class ProjectCheck:
    """Hidden tests and import rules for a change to code. The tests lie in the evaluation's directory."""

    tests: str
    timeout_seconds: int = 120
    imports: tuple[ImportRule, ...] = ()


@dataclass(frozen=True)
class Withdrawal:
    """An evaluation found faulty: it gets no new run, and its series get no verdict."""

    on: str
    reason: str


@dataclass(frozen=True)
class Evaluation:
    id: str
    statement: str
    context: str
    title: str
    prompt: str
    variants: tuple[Variant, ...]
    check: FactCheck | PageCheck | ProjectCheck
    directory: Path
    withdrawn: Withdrawal | None = None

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
        withdrawn=_parse_withdrawal(data.get("withdrawn"), where),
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


def _parse_withdrawal(table: dict | None, where: str) -> Withdrawal | None:
    if table is None:
        return None
    return Withdrawal(on=_text(table, "on", where, "[withdrawn]"), reason=_text(table, "reason", where, "[withdrawn]"))


def _parse_variant(label: str, table: dict, where: str) -> Variant:
    section = f"[variants.{label}]"
    return Variant(
        label=label,
        title=_text(table, "title", where, section),
        documents=_texts(table, "documents", where, section, required=False),
    )


def _parse_check(table: dict, where: str) -> FactCheck | PageCheck | ProjectCheck:
    kind = _text(table, "kind", where, "[check]")
    if kind == "page":
        return _parse_page_check(table, where)
    if kind == "project":
        return _parse_project_check(table, where)
    if kind != "facts":
        raise DefinitionError(f"{where}: [check] has unknown kind '{kind}'")
    check = FactCheck(
        must_contain=_texts(table, "must_contain", where, "[check]"),
        must_not_contain=_texts(table, "must_not_contain", where, "[check]", required=False),
    )
    for pattern in check.must_contain + check.must_not_contain:
        _require_regular_expression(pattern, where)
    return check


def _parse_project_check(table: dict, where: str) -> ProjectCheck:
    timeout = table.get("timeout_seconds", 120)
    if not isinstance(timeout, int) or timeout < 1:
        raise DefinitionError(f"{where}: [check] needs 'timeout_seconds' as a whole number of seconds")
    return ProjectCheck(
        tests=_text(table, "tests", where, "[check]"),
        timeout_seconds=timeout,
        imports=tuple(
            ImportRule(
                module=_text(rule, "module", where, "[[check.imports]]"),
                forbidden=_texts(rule, "forbidden", where, "[[check.imports]]"),
                rule=_text(rule, "rule", where, "[[check.imports]]"),
            )
            for rule in table.get("imports", [])
        ),
    )


def _parse_page_check(table: dict, where: str) -> PageCheck:
    expected, code, steps = table.get("table", {}), table.get("code", {}), table.get("steps", {})
    check = PageCheck(
        title=_text(table, "title", where, "[check]"),
        sections=_texts(table, "sections", where, "[check]"),
        table_header=_texts(expected, "header", where, "[check.table]", required=False),
        table_rows=tuple(_texts({"row": row}, "row", where, "[check.table] rows") for row in expected.get("rows", [])),
        code_language=code.get("language"),
        code_text=code.get("text"),
        steps=_texts(steps, "items", where, "[check.steps]", required=False),
        bullets=tuple(
            _texts({"of": below}, "of", where, "[check.steps] bullets", required=False)
            for below in steps.get("bullets", [])
        ),
        links=tuple(
            LinkCheck(
                text=_text(link, "text", where, "[[check.links]]"),
                target=_text(link, "target", where, "[[check.links]]"),
            )
            for link in table.get("links", [])
        ),
        must_not_show=_texts(table, "must_not_show", where, "[check]", required=False),
    )
    _require_sound_page_check(check, where)
    return check


def _require_sound_page_check(check: PageCheck, where: str) -> None:
    for row in check.table_rows:
        if len(row) != len(check.table_header):
            raise DefinitionError(
                f"{where}: [check.table] has a row of {len(row)} cells under a header of {len(check.table_header)}"
            )
    if check.bullets and len(check.bullets) != len(check.steps):
        raise DefinitionError(
            f"{where}: [check.steps] has bullets for {len(check.bullets)} steps, but {len(check.steps)} steps"
        )
    patterns = (
        *check.steps,
        *(bullet for below in check.bullets for bullet in below),
        *(link.target for link in check.links),
        *check.must_not_show,
    )
    for pattern in patterns:
        _require_regular_expression(pattern, where)


def _require_regular_expression(pattern: str, where: str) -> None:
    try:
        re.compile(pattern)
    except re.error as error:
        raise DefinitionError(f"{where}: [check] '{pattern}' is no regular expression: {error}") from error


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
