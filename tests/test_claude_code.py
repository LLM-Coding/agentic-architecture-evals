"""Claude Code: how to start a fresh session and how to read what it reports.

Traces: issue #5, acceptance criterion "One instruction conducts one run"; spike 001.
The event stream in tests/fixtures is a real one, shortened and anonymised.
"""

import json
from pathlib import Path

from aaevals.claude_code import build_command, build_environment, read_event_stream
from aaevals.harness import SessionRequest

STREAM = (Path(__file__).parent / "fixtures" / "claude-code-stream.jsonl").read_text()
REQUEST = SessionRequest(
    workspace=Path("/work/area/workspace"),
    profile=Path("/work/area/profile"),
    prompt="Update the documentation.",
    model="some-model",
    budget_usd=2.0,
    timeout_seconds=900,
)


def result_event(**changes) -> str:
    event = json.loads(STREAM.splitlines()[-1]) | changes
    return "\n".join(STREAM.splitlines()[:-1] + [json.dumps(event)])


def test_command_starts_a_headless_session_with_the_task_and_the_model():
    command = build_command("claude", REQUEST)

    assert command[:3] == ["claude", "-p", "Update the documentation."]
    assert command[command.index("--model") + 1] == "some-model"


def test_command_asks_for_the_event_stream_and_keeps_no_session():
    command = build_command("claude", REQUEST)

    assert command[command.index("--output-format") + 1] == "stream-json"
    assert "--verbose" in command
    assert "--no-session-persistence" in command


def test_subject_may_edit_but_nobody_answers_its_prompts():
    command = build_command("claude", REQUEST)

    assert command[command.index("--permission-mode") + 1] == "acceptEdits"
    assert command[command.index("--permission-prompts") + 1] == "none"


def test_command_caps_the_cost():
    command = build_command("claude", REQUEST)

    assert command[command.index("--max-budget-usd") + 1] == "2.0"


def test_environment_points_to_the_empty_profile():
    environment = build_environment(REQUEST, {"PATH": "/usr/bin", "HOME": "/home/me"})

    assert environment == {"PATH": "/usr/bin", "HOME": "/home/me", "CLAUDE_CONFIG_DIR": "/work/area/profile"}


def test_environment_drops_what_ties_a_session_to_the_conductor():
    conductor = {
        "PATH": "/usr/bin",
        "CLAUDE_CODE_REMOTE": "true",
        "CLAUDE_CODE_SESSION_ID": "abc",
        "CLAUDE_CONFIG_DIR": "/home/me/.claude",
        "MY_SECRET": "s3cret",
    }

    environment = build_environment(REQUEST, conductor)

    assert environment == {"PATH": "/usr/bin", "CLAUDE_CONFIG_DIR": "/work/area/profile"}


def test_environment_keeps_proxy_and_login():
    conductor = {"HTTPS_PROXY": "http://proxy:8080", "NODE_EXTRA_CA_CERTS": "/ca.crt", "ANTHROPIC_API_KEY": "key"}

    environment = build_environment(REQUEST, conductor)

    assert conductor.items() <= environment.items()


def test_stream_of_a_finished_session_is_read_as_completed():
    session = read_event_stream(STREAM)

    assert session.completed
    assert session.failure is None


def test_model_and_version_come_from_the_harness():
    session = read_event_stream(STREAM)

    assert session.harness == "Claude Code"
    assert session.harness_version == "2.1.353"
    assert session.model == "example-model-1"
    assert session.models_used == ("example-model-1",)


def test_tokens_are_read_by_category():
    usage = read_event_stream(STREAM).usage

    assert usage.input_tokens == 4
    assert usage.cache_creation_input_tokens == 7260
    assert usage.cache_read_input_tokens == 30862
    assert usage.output_tokens == 182
    assert usage.turns == 2
    assert usage.duration_ms == 2018
    assert round(usage.cost_usd, 5) == 0.00185


def test_what_was_active_is_listed():
    session = read_event_stream(STREAM)

    assert session.permission_mode == "acceptEdits"
    assert session.denied_actions == ()
    assert session.active["tools"] == ["Bash", "Edit", "Glob", "Grep", "Read", "Write"]
    assert session.active["mcp_servers"] == []
    assert len(session.active["skills"]) == 20
    assert "cc-plugin-agents-md" in session.active["plugins"]


def test_session_that_ended_with_an_error_is_not_completed():
    session = read_event_stream(result_event(is_error=True, subtype="error_max_budget_usd"))

    assert not session.completed
    assert session.failure == "the session ended with error_max_budget_usd"


def test_stream_without_a_result_is_not_completed():
    stream = "\n".join(STREAM.splitlines()[:-1])

    session = read_event_stream(stream)

    assert not session.completed
    assert session.failure == "the session reported no result"


def test_lines_that_are_no_events_are_ignored():
    session = read_event_stream("Warning: something on stdout\n" + STREAM + "\n\n")

    assert session.completed


def test_denied_actions_are_named_with_what_the_subject_tried():
    """A real entry from spike 001: the subject wanted to list its parent directory."""
    denial = {"tool_name": "Bash", "tool_use_id": "toolu_01", "tool_input": {"command": "ls .."}}

    session = read_event_stream(result_event(permission_denials=[denial]))

    assert session.denied_actions == ({"tool": "Bash", "input": {"command": "ls .."}},)
