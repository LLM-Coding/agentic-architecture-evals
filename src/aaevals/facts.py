"""Fact matching: pure operations over rendered text."""

from __future__ import annotations

import re
from collections.abc import Mapping

from aaevals.definition import FactCheck


def fact_violations(texts: Mapping[str, str], check: FactCheck) -> list[str]:
    """Every document must state all required facts and none of the forbidden ones."""
    violations = []
    for document, text in texts.items():
        violations += [f"{document}: misses '{fact}'" for fact in check.must_contain if not _states(text, fact)]
        violations += [f"{document}: still says '{fact}'" for fact in check.must_not_contain if _states(text, fact)]
    return violations


def _states(text: str, fact: str) -> bool:
    return re.search(fact, text, re.IGNORECASE) is not None
