"""Claude Code: start a fresh session for a subject and read what the harness reports.

Everything that is specific to Claude Code lives here. Spike 001 shows why the
call looks the way it does.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Mapping

from aaevals.errors import ToolMissingError
from aaevals.harness import SessionRequest, SessionResult, Usage

NAME = "Claude Code"

# The subject's session gets a scrubbed environment: only what it needs to find
# programs, reach the network, and log in. Everything else of the conductor's
# environment stays out, so the session can neither attach to the conductor's
# own session nor see its settings.
PASSED_ENVIRONMENT = (
    "PATH", "HOME", "LANG", "LC_ALL", "TERM", "TMPDIR",
    "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy",
    "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE",
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST",
)  # fmt: skip


class ClaudeCode:
    def start_session(self, request: SessionRequest) -> SessionResult:
        executable = shutil.which("claude")
        if executable is None:
            raise ToolMissingError("claude is not installed; this harness cannot start a session")
        try:
            process = subprocess.run(
                build_command(executable, request),
                cwd=request.workspace,
                env=build_environment(request, os.environ),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=request.timeout_seconds,
            )
        except subprocess.TimeoutExpired as expired:
            stream = expired.stdout.decode() if isinstance(expired.stdout, bytes) else (expired.stdout or "")
            return _failed(read_event_stream(stream), f"the session took longer than {request.timeout_seconds} s")
        return read_event_stream(process.stdout)


# --- operations ------------------------------------------------------------


def build_command(executable: str, request: SessionRequest) -> list[str]:
    """A headless session that may edit files in its workspace and asks nobody."""
    return [
        executable, "-p", request.prompt,
        "--model", request.model,
        "--output-format", "stream-json", "--verbose",
        "--no-session-persistence",
        "--permission-mode", "acceptEdits",
        "--permission-prompts", "none",
        "--max-budget-usd", str(request.budget_usd),
    ]  # fmt: skip


def build_environment(request: SessionRequest, environment: Mapping[str, str]) -> dict[str, str]:
    passed = {name: environment[name] for name in PASSED_ENVIRONMENT if name in environment}
    return passed | {"CLAUDE_CONFIG_DIR": str(request.profile)}


def read_event_stream(stream: str) -> SessionResult:
    """Map Claude Code's event stream to the facts a run records."""
    events = _events(stream)
    init = next((event for event in events if event.get("type") == "system" and event.get("subtype") == "init"), {})
    result = next((event for event in reversed(events) if event.get("type") == "result"), None)
    return SessionResult(
        completed=_failure(result) is None,
        failure=_failure(result),
        harness=NAME,
        harness_version=init.get("claude_code_version"),
        model=init.get("model"),
        models_used=tuple((result or {}).get("modelUsage", {})),
        usage=_usage(result),
        permission_mode=init.get("permissionMode"),
        denied_actions=tuple(_denied_action(denial) for denial in (result or {}).get("permission_denials", [])),
        active={
            "tools": _names(init.get("tools", [])),
            "mcp_servers": _names(init.get("mcp_servers", [])),
            "skills": _names(init.get("skills", [])),
            "plugins": _names(init.get("plugins", [])),
        },
    )


def _events(stream: str) -> list[dict]:
    events = []
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict):
            events.append(event)
    return events


def _failure(result: dict | None) -> str | None:
    if result is None:
        return "the session reported no result"
    if result.get("is_error") or result.get("subtype") != "success":
        return f"the session ended with {result.get('subtype', 'an error')}"
    return None


def _usage(result: dict | None) -> Usage | None:
    if result is None or "usage" not in result:
        return None
    usage = result["usage"]
    return Usage(
        input_tokens=usage.get("input_tokens", 0),
        cache_creation_input_tokens=usage.get("cache_creation_input_tokens", 0),
        cache_read_input_tokens=usage.get("cache_read_input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
        cost_usd=result.get("total_cost_usd"),
        turns=result.get("num_turns"),
        duration_ms=result.get("duration_ms"),
    )


def _denied_action(denial: dict) -> dict:
    return {"tool": denial.get("tool_name"), "input": denial.get("tool_input")}


def _names(entries: list) -> list[str]:
    return [entry["name"] if isinstance(entry, dict) else str(entry) for entry in entries]


def _failed(session: SessionResult, failure: str) -> SessionResult:
    return SessionResult(**{**session.__dict__, "completed": False, "failure": failure})
