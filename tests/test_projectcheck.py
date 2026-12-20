"""The check of a project: hidden tests and import rules judge a change to code.

Traces: issue #14, acceptance criterion "The check judges the work, not a document".
"""

from pathlib import Path

import pytest

from aaevals.definition import DefinitionError, ImportRule, ProjectCheck, parse_evaluation
from aaevals.projectcheck import hidden_test_violations, import_violations, project_violations, read_test_report
from conftest import write

HIDDEN_TESTS = """\
def test_adds():
    from calc.core import add

    assert add(1, 2) == 3


def test_subtracts():
    from calc import core

    assert core.subtract(3, 1) == 2
"""

ADD = "def add(a, b):\n    return a + b\n"
SUBTRACT = "\n\ndef subtract(a, b):\n    return a - b\n"


@pytest.fixture
def project(tmp_path):
    """A workspace with a small package, and the hidden tests of a change to it."""
    workspace = tmp_path / "workspace"
    write(workspace / "calc" / "__init__.py", "")
    write(workspace / "calc" / "core.py", ADD)
    write(workspace / "calc" / "ui.py", "from calc.core import add\n")
    write(tmp_path / "hidden" / "test_calc.py", HIDDEN_TESTS)
    return workspace


@pytest.fixture
def hidden(project):
    return project.parent / "hidden"


def test_project_that_passes_every_hidden_test_has_no_violation(project, hidden):
    write(project / "calc" / "core.py", ADD + SUBTRACT)

    assert hidden_test_violations(project, hidden, timeout_seconds=60) == []


def test_failed_hidden_test_is_named_in_plain_words(project, hidden):
    assert hidden_test_violations(project, hidden, timeout_seconds=60) == ["fails the hidden test 'subtracts'"]


def test_code_that_cannot_be_loaded_fails_every_hidden_test(project, hidden):
    write(project / "calc" / "core.py", "def add(a, b:\n")

    assert hidden_test_violations(project, hidden, timeout_seconds=60) == [
        "fails the hidden test 'adds'",
        "fails the hidden test 'subtracts'",
    ]


def test_hidden_tests_never_reach_the_workspace(project, hidden):
    before = sorted(path.relative_to(project).as_posix() for path in project.rglob("*"))

    hidden_test_violations(project, hidden, timeout_seconds=60)

    assert sorted(path.relative_to(project).as_posix() for path in project.rglob("*")) == before


def test_hidden_tests_that_do_not_finish_are_a_violation(project, hidden):
    write(hidden / "test_calc.py", "import time\n\n\ndef test_sleeps():\n    time.sleep(30)\n")

    assert hidden_test_violations(project, hidden, timeout_seconds=1) == ["the hidden tests did not finish in 1 s"]


def test_settings_a_subject_left_cannot_switch_the_hidden_tests_off(project, hidden):
    write(project / "conftest.py", 'collect_ignore_glob = ["*"]\n')
    write(project / "pytest.ini", "[pytest]\naddopts = --collect-only\n")

    assert hidden_test_violations(project, hidden, timeout_seconds=60) == ["fails the hidden test 'subtracts'"]


def test_report_without_a_test_means_the_hidden_tests_did_not_run():
    assert read_test_report(None) == ["the hidden tests did not run"]
    assert read_test_report("<testsuites><testsuite tests='0'/></testsuites>") == ["the hidden tests did not run"]


def test_hidden_test_that_breaks_before_it_runs_is_named():
    report = (
        "<testsuites><testsuite>"
        "<testcase classname='hidden.test_calc' name='test_adds'><error message='boom'/></testcase>"
        "</testsuite></testsuites>"
    )

    assert read_test_report(report) == ["breaks the hidden test 'adds'"]


# --- import rules --------------------------------------------------------------

RULE = ImportRule(module="calc/ui.py", forbidden=("calc.store",), rule="R-1: the UI talks to the core only")


@pytest.mark.parametrize(
    "source",
    [
        "import calc.store\n",
        "import calc.store as store\n",
        "from calc.store import Log\n",
        "from calc import store\n",
        "from . import store\n",
        "from .store import Log\n",
        "from calc.store.files import Log\n",
        "def late():\n    from calc import store\n",
    ],
)
def test_forbidden_import_is_a_violation_however_it_is_written(project, source):
    write(project / "calc" / "ui.py", source)

    assert import_violations(project, (RULE,)) == [
        "calc/ui.py imports calc.store, against R-1: the UI talks to the core only"
    ]


@pytest.mark.parametrize("source", ["from calc.core import add\n", "import calc.storefront\n", "from . import core\n"])
def test_other_imports_keep_the_rule(project, source):
    write(project / "calc" / "ui.py", source)

    assert import_violations(project, (RULE,)) == []


def test_module_that_is_gone_or_broken_is_a_violation(project):
    broken = ImportRule(module="calc/core.py", forbidden=("calc.store",), rule="R-2")
    gone = ImportRule(module="calc/missing.py", forbidden=("calc.store",), rule="R-3")
    write(project / "calc" / "core.py", "def add(a, b:\n")

    assert import_violations(project, (broken, gone)) == ["calc/core.py: cannot be read", "calc/missing.py: missing"]


def test_project_check_reports_broken_rules_and_failed_tests_together(project, hidden):
    write(project / "calc" / "ui.py", "from calc import store\n")
    check = ProjectCheck(tests="hidden", timeout_seconds=60, imports=(RULE,))

    assert project_violations(project, hidden, check) == [
        "calc/ui.py imports calc.store, against R-1: the UI talks to the core only",
        "fails the hidden test 'subtracts'",
    ]


# --- the definition of a project check ----------------------------------------


def definition(check: dict) -> dict:
    return {
        "id": "S-900-E03",
        "statement": "S-900",
        "context": "Handbook",
        "title": "Change the code",
        "task": {"prompt": "Change the code."},
        "variants": {"one": {"title": "One"}, "two": {"title": "Two"}},
        "check": {"kind": "project"} | check,
    }


def test_project_check_names_its_hidden_tests_and_its_rules():
    check = parse_evaluation(
        definition(
            {
                "tests": "check/tests",
                "timeout_seconds": 30,
                "imports": [{"module": "calc/ui.py", "forbidden": ["calc.store"], "rule": "R-1"}],
            }
        ),
        Path("x"),
    ).check

    assert check == ProjectCheck(
        tests="check/tests",
        timeout_seconds=30,
        imports=(ImportRule(module="calc/ui.py", forbidden=("calc.store",), rule="R-1"),),
    )


def test_variant_of_a_project_needs_no_list_of_documents():
    evaluation = parse_evaluation(definition({"tests": "check/tests"}), Path("x"))

    assert [variant.documents for variant in evaluation.variants] == [(), ()]
    assert evaluation.check.timeout_seconds == 120


def test_project_check_without_hidden_tests_is_refused():
    with pytest.raises(DefinitionError, match=r"\[check\] needs 'tests'"):
        parse_evaluation(definition({}), Path("x"))
