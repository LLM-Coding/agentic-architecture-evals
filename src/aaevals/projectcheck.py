"""Project checking: hidden tests and import rules judge a change to code.

The hidden tests are never part of a workspace. The check lays them over a
copy of the workspace and runs them there, with a time limit and a scrubbed
environment. This runs code a subject wrote; a sandbox is still owed.

A violation names a failed test or a broken rule, never a line of the subject.
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree

from aaevals.definition import ImportRule, ProjectCheck

HIDDEN_DIRECTORY = "_hidden_tests"
PASSED_ENVIRONMENT = ("PATH", "HOME", "LANG", "LC_ALL")


# --- integration -------------------------------------------------------------


def project_violations(workspace: Path, hidden_tests: Path, check: ProjectCheck) -> list[str]:
    """What keeps the project from being the change the task asked for."""
    return import_violations(workspace, check.imports) + hidden_test_violations(
        workspace, hidden_tests, check.timeout_seconds
    )


def hidden_test_violations(workspace: Path, hidden_tests: Path, timeout_seconds: int) -> list[str]:
    """Run the hidden tests on a copy of the workspace; settings the subject left do not count."""
    with tempfile.TemporaryDirectory() as scratch:
        project = Path(scratch) / "project"
        shutil.copytree(workspace, project)
        shutil.copytree(hidden_tests, project / HIDDEN_DIRECTORY)
        settings = Path(scratch) / "pytest.ini"
        settings.write_text("[pytest]\n", encoding="utf-8")
        report = Path(scratch) / "report.xml"
        try:
            subprocess.run(
                pytest_command(settings, report),
                cwd=project,
                env=scrubbed_environment(os.environ),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=timeout_seconds,
            )
        except subprocess.TimeoutExpired:
            return [f"the hidden tests did not finish in {timeout_seconds} s"]
        return read_test_report(report.read_text(encoding="utf-8") if report.is_file() else None)


def import_violations(workspace: Path, rules: tuple[ImportRule, ...]) -> list[str]:
    """Read the imports from the source, without running it."""
    violations = []
    for rule in rules:
        module = workspace / rule.module
        if not module.is_file():
            violations.append(f"{rule.module}: missing")
            continue
        imported = imported_modules(module.read_text(encoding="utf-8"), package_of(rule.module))
        if imported is None:
            violations.append(f"{rule.module}: cannot be read")
            continue
        violations += [
            f"{rule.module} imports {forbidden}, against {rule.rule}"
            for forbidden in rule.forbidden
            if any(name == forbidden or name.startswith(forbidden + ".") for name in imported)
        ]
    return violations


# --- operations --------------------------------------------------------------


def pytest_command(settings: Path, report: Path) -> list[str]:
    return [
        sys.executable, "-m", "pytest", "-q",
        "-c", str(settings), "--rootdir", ".", "--noconftest",
        "-p", "no:cacheprovider",
        f"--junitxml={report}",
        HIDDEN_DIRECTORY,
    ]  # fmt: skip


def scrubbed_environment(environment: os._Environ | dict[str, str]) -> dict[str, str]:
    passed = {name: environment[name] for name in PASSED_ENVIRONMENT if name in environment}
    return passed | {"PYTHONDONTWRITEBYTECODE": "1"}


def read_test_report(report: str | None) -> list[str]:
    """One violation for every hidden test that failed or broke."""
    cases = list(ElementTree.fromstring(report).iter("testcase")) if report else []
    if not cases:
        return ["the hidden tests did not run"]
    violations = []
    for case in cases:
        if case.find("failure") is not None:
            violations.append(f"fails the hidden test '{plain_name(case.get('name', ''))}'")
        elif case.find("error") is not None:
            violations.append(f"breaks the hidden test '{plain_name(case.get('name', ''))}'")
    return violations


def plain_name(test: str) -> str:
    return test.removeprefix("test_").replace("_", " ")


def package_of(module: str) -> str:
    return ".".join(Path(module).with_suffix("").parts[:-1])


def imported_modules(source: str, package: str) -> set[str] | None:
    """Every module the source imports, by its full name. None for source that does not parse."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            origin = _origin(node, package)
            imported.add(origin)
            imported.update(f"{origin}.{alias.name}" for alias in node.names)
    return imported


def _origin(node: ast.ImportFrom, package: str) -> str:
    if node.level == 0:
        return node.module or ""
    parts = package.split(".") if package else []
    base = parts[: len(parts) - (node.level - 1)]
    return ".".join([*base, *([node.module] if node.module else [])])
