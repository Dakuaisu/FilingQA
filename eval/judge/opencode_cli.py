"""Judge calls through the `opencode` CLI, for judge models outside the Claude family
(PRD 11.3 asks for a judge of a different family than the generator; F-14).

The child runs with --pure, an isolated configuration, and tool permissions
denied. This is CLI-level hardening, not an OS sandbox.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

from api.generate.generator import Answer

TIMEOUT_S = 300
PASSTHROUGH = ("PATH", "LANG", "LC_ALL", "LC_CTYPE")
DENY_TOOLS = {"*": "deny"}


class OpencodeError(RuntimeError):
    """The CLI exited non-zero, timed out, or returned no text."""


def parse_events(lines: list[str]) -> tuple[str, int, int]:
    text, tokens = [], {}
    for line in lines:
        if not line.strip():
            continue
        event = json.loads(line)
        if not isinstance(event, dict):
            raise OpencodeError("expected an OpenCode event object")
        part = event.get("part", {})
        if not isinstance(part, dict):
            raise OpencodeError("expected an OpenCode part object")
        if event.get("type") == "text":
            value = part.get("text", "")
            if not isinstance(value, str):
                raise OpencodeError("expected OpenCode text")
            text.append(value)
        elif event.get("type") == "step_finish":
            tokens = part.get("tokens") or {}
        elif event.get("type") == "error":
            raise OpencodeError(f"opencode error event: {event}")
    if not "".join(text).strip():
        raise OpencodeError("opencode returned no text")
    if not isinstance(tokens, dict):
        raise OpencodeError("expected OpenCode token usage")
    try:
        return "".join(text), int(tokens.get("input", 0)), int(tokens.get("output", 0))
    except (TypeError, ValueError, OverflowError) as e:
        raise OpencodeError("invalid OpenCode token usage") from e


def child_env(cwd: str) -> dict[str, str]:
    env = {key: os.environ[key] for key in PASSTHROUGH if key in os.environ}
    # Keep the existing CLI OAuth data location, without loading the caller's
    # project/global config, provider API keys or application secrets.
    data_home = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    config = {
        "autoupdate": False, "share": "disabled", "snapshot": False,
        "permission": DENY_TOOLS, "default_agent": "filingqa-judge",
        "agent": {"filingqa-judge": {"mode": "primary", "permission": DENY_TOOLS}},
    }  # fmt: skip
    return {
        **env,
        "HOME": cwd,
        "XDG_DATA_HOME": str(Path(data_home).resolve()),
        "XDG_CONFIG_HOME": cwd,
        "XDG_CACHE_HOME": cwd,
        "XDG_STATE_HOME": cwd,
        "OPENCODE_CONFIG_CONTENT": json.dumps(config),
        "OPENCODE_PERMISSION": json.dumps(DENY_TOOLS),
        "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
        "OPENCODE_DISABLE_EXTERNAL_SKILLS": "1",
    }


def run(prompt: str, model: str) -> Answer:
    with tempfile.TemporaryDirectory() as cwd:
        try:
            p = subprocess.run(
                ["opencode", "run", "--pure", "-m", model, "--format", "json", prompt],
                cwd=cwd, env=child_env(cwd), capture_output=True, text=True,
                timeout=TIMEOUT_S, check=False,
            )  # fmt: skip
        except subprocess.TimeoutExpired as e:
            raise OpencodeError(f"opencode timed out after {TIMEOUT_S}s") from e
    if p.returncode != 0:
        raise OpencodeError(f"opencode exit {p.returncode}: {p.stderr.strip()[-500:]}")
    text, tin, tout = parse_events(p.stdout.splitlines())
    # The event stream we consume does not attest the served model.
    return Answer(text, None, tin, tout, "opencode_cli")
