"""Page checking: pure operations over the outline of a rendered page.

Every miss is one violation with a plain message. Texts are compared without
regard to case and spacing.
"""

from __future__ import annotations

import re

from aaevals.definition import LinkCheck, PageCheck
from aaevals.page import ItemList, Page, plain


def page_violations(document: str, page: Page, text: str, warnings: tuple[str, ...], check: PageCheck) -> list[str]:
    """What keeps the page from being the page the task asked for."""
    found = (
        [f"renders with a warning: {warning}" for warning in warnings]
        + _title_violations(page, check)
        + _section_violations(page, check)
        + _table_violations(page, check)
        + _code_violations(page, check)
        + _steps_violations(page, check)
        + [violation for link in check.links for violation in _link_violations(page, link)]
        + [f"shows raw markup '{pattern}'" for pattern in check.must_not_show if re.search(pattern, text)]
    )
    return [f"{document}: {violation}" for violation in found]


def _same(first: str, second: str) -> bool:
    return plain(first).casefold() == plain(second).casefold()


def _title_violations(page: Page, check: PageCheck) -> list[str]:
    titles = [text for level, text in page.headings if level == 1]
    return [] if any(_same(title, check.title) for title in titles) else [f"has no title '{check.title}'"]


def _section_violations(page: Page, check: PageCheck) -> list[str]:
    sections = [plain(text).casefold() for level, text in page.headings if level == 2]
    wanted = [plain(section).casefold() for section in check.sections]
    missing = [section for section in check.sections if plain(section).casefold() not in sections]
    if missing:
        return [f"misses the section '{section}'" for section in missing]
    in_page_order = [section for section in sections if section in wanted]
    return [] if in_page_order == wanted else ["the sections are out of order"]


def _table_violations(page: Page, check: PageCheck) -> list[str]:
    if not check.table_header:
        return []
    table = next((table for table in page.tables if _same_cells(table.header, check.table_header)), None)
    if table is None:
        return [f"has no table with the header {', '.join(check.table_header)}"]
    missing = [row for row in check.table_rows if not any(_same_cells(row, found) for found in table.rows)]
    violations = [f"the table misses the row {' | '.join(row)}" for row in missing]
    if len(table.rows) != len(check.table_rows):
        violations.append(f"the table has {len(table.rows)} rows, not {len(check.table_rows)}")
    elif not missing and not all(_same_cells(row, found) for row, found in zip(check.table_rows, table.rows)):
        violations.append("the rows of the table are out of order")
    return violations


def _same_cells(first: tuple[str, ...], second: tuple[str, ...]) -> bool:
    return len(first) == len(second) and all(_same(one, other) for one, other in zip(first, second))


def _code_violations(page: Page, check: PageCheck) -> list[str]:
    if check.code_text is None:
        return []
    holds = any(
        (check.code_language is None or (block.language or "").casefold() == check.code_language.casefold())
        and plain(check.code_text) in plain(block.text)
        for block in page.code_blocks
    )
    marked = f" marked as '{check.code_language}'" if check.code_language else ""
    return [] if holds else [f"has no code block{marked} that holds '{check.code_text}'"]


def _steps_violations(page: Page, check: PageCheck) -> list[str]:
    if not check.steps:
        return []
    numbered = [found for found in _all_lists(page.lists) if found.ordered and len(found.items) == len(check.steps)]
    if not numbered:
        return [f"has no numbered list of {len(check.steps)} steps"]
    return min((_steps_violations_of(found, check) for found in numbered), key=len)


def _steps_violations_of(steps: ItemList, check: PageCheck) -> list[str]:
    violations = []
    for number, (item, wanted) in enumerate(zip(steps.items, check.steps), start=1):
        if not re.search(wanted, item.text, re.IGNORECASE):
            violations.append(f"step {number} does not say '{wanted}'")
        bullets = check.bullets[number - 1] if check.bullets else ()
        if bullets and not _has_bullets(item.lists, bullets):
            violations.append(f"step {number} lacks its {len(bullets)} bullet points")
    return violations


def _has_bullets(lists: tuple[ItemList, ...], bullets: tuple[str, ...]) -> bool:
    return any(
        not below.ordered
        and len(below.items) == len(bullets)
        and all(re.search(wanted, item.text, re.IGNORECASE) for wanted, item in zip(bullets, below.items))
        for below in lists
    )


def _all_lists(lists: tuple[ItemList, ...]) -> list[ItemList]:
    """Every list of the page, the lists below items among them."""
    return [found for one in lists for found in (one, *_all_lists(tuple(sub for item in one.items for sub in item.lists)))]


def _link_violations(page: Page, check: LinkCheck) -> list[str]:
    leads = any(_same(link.text, check.text) and re.fullmatch(check.target, link.target) for link in page.links)
    return [] if leads else [f"has no link '{check.text}' to '{check.target}'"]
