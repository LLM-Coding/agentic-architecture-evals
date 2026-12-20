"""The page a reader sees: its outline, taken from rendered HTML.

Both renderers end in HTML, so one reading serves every format. The outline
holds what a page check asks about: headings, tables, code blocks, lists, and
links.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser

HEADINGS = ("h1", "h2", "h3", "h4", "h5", "h6")
LISTS = ("ol", "ul")


@dataclass(frozen=True)
class Table:
    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class CodeBlock:
    language: str | None
    text: str


@dataclass(frozen=True)
class Link:
    text: str
    target: str


@dataclass(frozen=True)
class ListItem:
    text: str
    lists: tuple[ItemList, ...]


@dataclass(frozen=True)
class ItemList:
    ordered: bool
    items: tuple[ListItem, ...]


@dataclass(frozen=True)
class Page:
    headings: tuple[tuple[int, str], ...]
    tables: tuple[Table, ...]
    code_blocks: tuple[CodeBlock, ...]
    links: tuple[Link, ...]
    lists: tuple[ItemList, ...]


def outline(markup: str) -> Page:
    reader = _Reader()
    reader.feed(markup)
    reader.close()
    return Page(
        headings=tuple(reader.headings),
        tables=tuple(reader.tables),
        code_blocks=tuple(reader.code_blocks),
        links=tuple(reader.links),
        lists=tuple(reader.lists),
    )


def plain(text: str) -> str:
    """Text as a reader compares it: without regard to spacing."""
    return " ".join(text.split())


@dataclass
class _OpenList:
    ordered: bool
    items: list[ListItem] = field(default_factory=list)


@dataclass
class _OpenItem:
    text: list[str] = field(default_factory=list)
    lists: list[ItemList] = field(default_factory=list)


class _Reader(HTMLParser):
    """Collects the outline while the HTML goes by. Text lands in every part that is open."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.headings: list[tuple[int, str]] = []
        self.tables: list[Table] = []
        self.code_blocks: list[CodeBlock] = []
        self.links: list[Link] = []
        self.lists: list[ItemList] = []
        self._open: dict[str, list[str]] = {}
        self._header: list[str] = []
        self._rows: list[tuple[str, ...]] = []
        self._row: list[str] = []
        self._in_head = False
        self._language: str | None = None
        self._target = ""
        self._nesting: list[_OpenList | _OpenItem] = []

    def handle_starttag(self, tag: str, attributes: list[tuple[str, str | None]]) -> None:
        given = dict(attributes)
        if tag in HEADINGS or tag in ("th", "td", "pre"):
            self._open[tag] = []
        if tag == "table":
            self._header, self._rows = [], []
        elif tag == "thead":
            self._in_head = True
        elif tag == "tr":
            self._row = []
        elif tag == "pre":
            self._language = None
        elif tag == "code" and "pre" in self._open:
            self._language = given.get("data-lang") or _language_of(given.get("class") or "") or self._language
        elif tag == "a" and given.get("href"):
            self._open["a"], self._target = [], given["href"] or ""
        elif tag in LISTS:
            self._nesting.append(_OpenList(ordered=tag == "ol"))
        elif tag == "li":
            self._nesting.append(_OpenItem())
        elif tag == "br":
            self.handle_data(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in HEADINGS and tag in self._open:
            self.headings.append((int(tag[1]), plain("".join(self._open.pop(tag)))))
        elif tag in ("th", "td") and tag in self._open:
            self._row.append(plain("".join(self._open.pop(tag))))
        elif tag == "tr":
            self._close_row()
        elif tag == "thead":
            self._in_head = False
        elif tag == "table":
            self.tables.append(Table(header=tuple(self._header), rows=tuple(self._rows)))
        elif tag == "pre" and "pre" in self._open:
            self.code_blocks.append(CodeBlock(language=self._language, text="".join(self._open.pop("pre")).strip()))
        elif tag == "a" and "a" in self._open:
            self.links.append(Link(text=plain("".join(self._open.pop("a"))), target=self._target))
        elif tag == "li":
            self._close_item()
        elif tag in LISTS:
            self._close_list()
        elif tag == "p":
            self.handle_data(" ")

    def handle_data(self, data: str) -> None:
        for text in self._open.values():
            text.append(data)
        if self._nesting and isinstance(self._nesting[-1], _OpenItem):
            self._nesting[-1].text.append(data)

    def _close_row(self) -> None:
        if self._in_head and not self._header:
            self._header = self._row
        elif self._row:
            self._rows.append(tuple(self._row))
        self._row = []

    def _close_item(self) -> None:
        if len(self._nesting) < 2 or not isinstance(self._nesting[-1], _OpenItem):
            return
        item = self._nesting.pop()
        owner = self._nesting[-1]
        if isinstance(owner, _OpenList):
            owner.items.append(ListItem(text=plain("".join(item.text)), lists=tuple(item.lists)))

    def _close_list(self) -> None:
        if not self._nesting or not isinstance(self._nesting[-1], _OpenList):
            return
        closed = self._nesting.pop()
        finished = ItemList(ordered=closed.ordered, items=tuple(closed.items))
        if self._nesting and isinstance(self._nesting[-1], _OpenItem):
            self._nesting[-1].lists.append(finished)
        else:
            self.lists.append(finished)


def _language_of(classes: str) -> str | None:
    return next((name.removeprefix("language-") for name in classes.split() if name.startswith("language-")), None)
