"""What `cfoundry run` and the `cfoundry agent` runners share (m6-cli design D1).

* `read_brief`: exactly one of `--brief` or `--brief-file` (`-` = stdin); empty is a usage error.
* `import_agent_module`: import an agent package from `agents/` in this process.
* `run_guarded`: run a coroutine; Ctrl-C -> 130 with no traceback, any error -> 1 with one line.
* `agent_turn`: one in-process `InMemoryRunner` turn returning the agent's final reply,
  with `--verbose` diagnostics (model, session, each tool call) on stderr only.
"""

from __future__ import annotations

import asyncio
import contextlib
import importlib
import os
import sys
import time
import traceback
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Annotated, Any

import typer

from campaign_foundry.cli._common import AGENTS_ROOT

DEBUG_ENV = "CFOUNDRY_DEBUG"
USER_ID_ENV = "CFOUNDRY_USER_ID"
DEFAULT_USER_ID = "cfoundry-user"
INTERRUPTED_EXIT = 130

BriefOption = Annotated[
    str | None,
    typer.Option("--brief", "-b", help="Brief as text. Use --brief-file for multi-line briefs."),
]
BriefFileOption = Annotated[
    str | None,
    typer.Option("--brief-file", "-f", help="Read the brief from a file ('-' = stdin)."),
]
VerboseOption = Annotated[
    bool,
    typer.Option("--verbose", help="Diagnostics on stderr: model, session ID, each tool call."),
]


def read_brief(brief: str | None, brief_file: str | None) -> str:
    """Return the brief text from exactly one of --brief or --brief-file ('-' = stdin)."""
    if (brief is None) == (brief_file is None):
        raise typer.BadParameter("pass exactly one of --brief or --brief-file", param_hint="'--brief' / '--brief-file'")
    if brief is not None:
        text = brief
    elif brief_file == "-":
        text = sys.stdin.read()
    else:
        path = Path(brief_file)  # type: ignore[arg-type]
        if not path.is_file():
            raise typer.BadParameter(f"no such file: {path}", param_hint="'--brief-file'")
        text = path.read_text(encoding="utf-8")
    if not text.strip():
        raise typer.BadParameter("brief is empty", param_hint="'--brief' / '--brief-file'")
    return text.strip()


def read_input_file(path: Path | None, option: str) -> str | None:
    """Text of an upstream file (`--captions`, `--design`, ...), or None when not given."""
    if path is None:
        return None
    if not path.is_file():
        raise typer.BadParameter(f"no such file: {path}", param_hint=f"'{option}'")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise typer.BadParameter(f"{path} is empty", param_hint=f"'{option}'")
    return text


def user_id() -> str:
    return os.environ.get(USER_ID_ENV) or DEFAULT_USER_ID


def import_agent_module(module: str) -> ModuleType:
    """Import `agents/<package>/<module>` in this process (e.g. `critic.agent`)."""
    if str(AGENTS_ROOT) not in sys.path:
        sys.path.insert(0, str(AGENTS_ROOT))
    return importlib.import_module(module)


def run_guarded(make: Callable[[], Awaitable[Any]], interrupted: str) -> tuple[int, Any]:
    """Run `make()` to completion: (0, result), (1, None) on an error, (130, None) on Ctrl-C.

    Anything the agents print while running goes to stderr, so stdout carries only what
    the command itself writes.
    """
    try:
        with contextlib.redirect_stdout(sys.stderr):
            result = asyncio.run(make())
    except KeyboardInterrupt:
        typer.echo(f"\n{interrupted}", err=True)
        return INTERRUPTED_EXIT, None
    except Exception as exc:  # one line, no traceback unless asked
        if os.environ.get(DEBUG_ENV) == "1":
            traceback.print_exc()
        message = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        typer.echo(f"error: {message}", err=True)
        return 1, None
    return 0, result


# --------------------------------------------------------------------------- #
# One in-process turn
# --------------------------------------------------------------------------- #


def _now() -> float:
    """The clock for tool timings (a seam for tests)."""
    return time.monotonic()


@dataclass
class ToolCall:
    name: str
    response: dict[str, Any] | None = None
    seconds: float | None = None
    started: float = field(default_factory=lambda: _now(), repr=False, compare=False)


@dataclass
class TurnResult:
    text: str
    session_id: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    artifacts: dict[str, Any] = field(default_factory=dict)  # filename -> genai Part


def make_runner(agent: Any, app_name: str) -> Any:
    from google.adk.runners import InMemoryRunner

    return InMemoryRunner(agent=agent, app_name=app_name)


def _diag(verbose: bool, line: str) -> None:
    if verbose:
        typer.echo(line, err=True)


async def agent_turn(
    agent: Any,
    message: str,
    *,
    app_name: str,
    verbose: bool = False,
    with_artifacts: bool = False,
) -> TurnResult:
    """Send one message to `agent` in-process; return its final reply and what it did."""
    from google.genai import types

    runner = make_runner(agent, app_name)
    uid = user_id()
    session = await runner.session_service.create_session(app_name=runner.app_name, user_id=uid)
    _diag(verbose, f"model: {getattr(agent, 'model', '?')}")
    _diag(verbose, f"session: {session.id}")
    content = types.Content(role="user", parts=[types.Part(text=message)])
    calls: list[ToolCall] = []
    final: list[str] = []
    async for event in runner.run_async(user_id=uid, session_id=session.id, new_message=content):
        if getattr(event, "author", None) == "user":
            continue
        parts = list(getattr(getattr(event, "content", None), "parts", None) or [])
        for part in parts:
            call = getattr(part, "function_call", None)
            response = getattr(part, "function_response", None)
            if call is not None:
                calls.append(ToolCall(call.name))
            elif response is not None:
                # The oldest open call of that name: parallel calls answer in the order they were made.
                record = next((c for c in calls if c.name == response.name and c.response is None), None)
                if record is None:
                    record = ToolCall(response.name)
                    calls.append(record)
                record.response = dict(getattr(response, "response", None) or {})
                record.seconds = _now() - record.started
                _diag(verbose, f"tool {response.name}: {_status(record.response)} in {record.seconds:.1f}s")
        is_final = getattr(event, "is_final_response", None)
        if callable(is_final) and is_final():
            text = "".join(
                p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False)
            )
            if text.strip():
                final.append(text)
    artifacts: dict[str, Any] = {}
    if with_artifacts and getattr(runner, "artifact_service", None) is not None:
        service = runner.artifact_service
        for name in await service.list_artifact_keys(app_name=runner.app_name, user_id=uid, session_id=session.id):
            artifacts[name] = await service.load_artifact(
                app_name=runner.app_name, user_id=uid, session_id=session.id, filename=name
            )
    return TurnResult(text="\n".join(final).strip(), session_id=session.id, tool_calls=calls, artifacts=artifacts)


def _status(response: dict[str, Any] | None) -> str:
    """One short line about a tool result: status (or error), plus a score when there is one."""
    if not response:
        return "no result"
    status = "ok"
    for key in ("status", "error"):
        if key in response:
            status = str(response[key]).splitlines()[0][:80]
            break
    if "score" in response:
        status += f", score {response['score']}"
    return status
