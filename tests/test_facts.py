"""Fact matching: pure operations over rendered text.

Traces: issue #4, acceptance criterion "The check tells success from failure".
"""

from aaevals.definition import FactCheck
from aaevals.facts import fact_violations

CHECK = FactCheck(must_contain=(r"\bgreen door\b",), must_not_contain=(r"\bred door\b",))


def test_text_with_the_new_fact_and_without_the_old_one_has_no_violation():
    assert fact_violations({"handbook.md": "The house has a green door."}, CHECK) == []


def test_missing_fact_is_reported_with_its_document():
    violations = fact_violations({"handbook.md": "The house has a door."}, CHECK)

    assert violations == [r"handbook.md: misses '\bgreen door\b'"]


def test_forbidden_fact_is_reported_with_its_document():
    violations = fact_violations({"manual.md": "A green door replaced the red door."}, CHECK)

    assert violations == [r"manual.md: still says '\bred door\b'"]


def test_every_document_is_checked_on_its_own():
    texts = {"handbook.md": "The house has a green door.", "manual.md": "Paint the red door."}

    violations = fact_violations(texts, CHECK)

    assert violations == [
        r"manual.md: misses '\bgreen door\b'",
        r"manual.md: still says '\bred door\b'",
    ]


def test_facts_match_whatever_the_case():
    assert fact_violations({"handbook.md": "GREEN DOOR"}, CHECK) == []
