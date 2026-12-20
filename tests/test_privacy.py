"""No private data in a run record.

Traces: PRD measurement rule "Run records hold no private data" (decided on 2026-12-20).
"""

from aaevals.privacy import redact, redact_files
from conftest import write

PRIVATE = {"/home/jane/w/ab12/cd34": "<workspace>", "/home/jane": "<home>"}


def test_private_path_in_a_text_becomes_a_placeholder():
    assert redact("ls /home/jane/notes", PRIVATE) == "ls <home>/notes"


def test_the_longest_path_wins():
    assert redact("cat /home/jane/w/ab12/cd34/handbook.md", PRIVATE) == "cat <workspace>/handbook.md"


def test_texts_are_found_wherever_they_lie_in_a_record():
    record = {"session": {"denied_actions": [{"tool": "Bash", "input": {"command": "ls /home/jane"}}]}, "turns": 2}

    assert redact(record, PRIVATE) == {
        "session": {"denied_actions": [{"tool": "Bash", "input": {"command": "ls <home>"}}]},
        "turns": 2,
    }


def test_values_that_are_no_text_stay_as_they_are():
    assert redact({"cost": 0.5, "none": None, "flag": True}, PRIVATE) == {"cost": 0.5, "none": None, "flag": True}


def test_private_paths_are_replaced_in_the_subjects_files(tmp_path):
    document = write(tmp_path / "docs" / "handbook.md", "See /home/jane/w/ab12/cd34/manual.md.\n")
    untouched = write(tmp_path / "manual.md", "Nothing private.\n")

    redact_files(tmp_path, PRIVATE)

    assert document.read_text() == "See <workspace>/manual.md.\n"
    assert untouched.read_text() == "Nothing private.\n"


def test_files_that_are_no_text_are_left_alone(tmp_path):
    image = tmp_path / "diagram.png"
    image.write_bytes(b"\x89PNG\xff\xfe /home/jane")

    redact_files(tmp_path, PRIVATE)

    assert image.read_bytes() == b"\x89PNG\xff\xfe /home/jane"
