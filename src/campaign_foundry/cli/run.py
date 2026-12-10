"""`cfoundry run`: drive the full pipeline through the Creative Director (D3, §8.3).

`--local` runs the Director in-process (m6-director design D6). The default mode sends
the brief to the deployed Director on Agent Engine (m6-deploy design D6), with the same
session loop, user ID and exit codes. `--dry-run` checks the configuration and prints
the planned run without any model or network call (m6-deploy design D7).
"""

import asyncio
import os
import sys
import traceback  # noqa: F401 - tests patch run.traceback.print_exc (same module object)
from types import ModuleType
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, TextIO

import typer

from campaign_foundry.cli import _remote
from campaign_foundry.cli._runner import (
    DEFAULT_USER_ID,
    USER_ID_ENV,
    import_agent_module,
    read_brief,
    run_guarded,
)
from campaign_foundry.cli._common import URL_ENV, resolve_agent_url
from campaign_foundry.cli._dry_run import dry_run_report
from campaign_foundry.cli._stream import render_event

REPLY_PROMPT = "reply (blank to quit) > "
LOCAL_INTERRUPT = "interrupted: nothing keeps running (the Director ran in this process)"
REMOTE_INTERRUPT = "interrupted: the run may continue on Agent Engine (and keep spending) until it finishes"

Turn = Callable[[str, str], Awaitable[None]]  # (session_id, message)


def run(
    brief: Annotated[
        str | None,
        typer.Option("--brief", "-b", help="Campaign brief as text. Use --brief-file for multi-line briefs."),
    ] = None,
    brief_file: Annotated[
        str | None,
        typer.Option("--brief-file", "-f", help="Read the brief from a file ('-' = stdin)."),
    ] = None,
    local: Annotated[
        bool,
        typer.Option("--local", help="Run the Creative Director in-process instead of on Agent Engine."),
    ] = False,
    local_specialists: Annotated[
        bool,
        typer.Option(
            "--local-specialists",
            help="With --local: ignore the agent URLs (agent_urls in config.yaml) and call specialists on localhost ports.",
        ),
    ] = False,
    dry_run: Annotated[
        bool,
        typer.Option("--dry-run", help="Check config and print the planned run. No model or network calls."),
    ] = False,
) -> None:
    """Run the whole campaign: research -> copy -> design -> critic (revision loop) -> plan."""
    if local_specialists and not local:
        raise typer.BadParameter(
            "--local-specialists requires --local (the deployed Director's specialist URLs are fixed at deploy time)",
            param_hint="'--local-specialists'",
        )
    text = read_brief(brief, brief_file)
    if dry_run:
        report = dry_run_report(local=local, local_specialists=local_specialists)
        typer.echo(f"brief: {len(text.splitlines())} lines, {len(text)} characters")
        for line in report.lines():
            typer.echo(line)
        raise typer.Exit(0 if report.ok else 1)
    if local:
        raise typer.Exit(run_local(text, local_specialists=local_specialists))
    raise typer.Exit(run_remote(text))


def _user_id() -> str:
    return os.environ.get(USER_ID_ENV) or DEFAULT_USER_ID


# --------------------------------------------------------------------------- #
# --local: the Director in-process (D3 rules 3-5, 7, 9)
# --------------------------------------------------------------------------- #


def set_specialist_urls(*, local_specialists: bool) -> None:
    """Point the Director at each specialist; must run before the Director is imported."""
    for name, env_var in URL_ENV.items():
        os.environ[env_var] = resolve_agent_url(name, prefer_local=local_specialists)


def _import_director() -> ModuleType:
    return import_agent_module("creative_director.agent")


def _make_runner(app: Any) -> Any:
    from google.adk.runners import InMemoryRunner

    return InMemoryRunner(app=app)


def _stdin_is_tty() -> bool:
    return sys.stdin.isatty()


def _read_reply() -> str:
    try:
        return input(REPLY_PROMPT)
    except EOFError:
        return ""


async def _turn(runner: Any, user_id: str, session_id: str, message: str, out: TextIO) -> None:
    from google.genai import types

    content = types.Content(role="user", parts=[types.Part(text=message)])
    async for event in runner.run_async(user_id=user_id, session_id=session_id, new_message=content):
        render_event(event, lambda line: typer.echo(line, file=out))


async def _start_local(out: TextIO) -> tuple[str, Turn]:
    director = _import_director()
    runner = _make_runner(director.root_app)
    user_id = _user_id()
    session = await runner.session_service.create_session(app_name=runner.app_name, user_id=user_id)
    return session.id, lambda session_id, message: _turn(runner, user_id, session_id, message, out)


async def _start_remote(out: TextIO) -> tuple[str, Turn]:
    engine = _remote.connect()
    user_id = _user_id()
    session_id = await _remote.create_session(engine, user_id)

    def turn(sid: str, message: str) -> Awaitable[None]:
        return _remote.remote_turn(engine, user_id, sid, message, lambda line: typer.echo(line, file=out))

    return session_id, turn


async def _session(text: str, out: TextIO, start: Callable[[TextIO], Awaitable[tuple[str, Turn]]]) -> None:
    """One session: the first turn sends the brief; on a terminal, each reply is another turn."""
    session_id, turn = await start(out)
    typer.echo(f"session: {session_id}", file=out)
    message = text
    while True:
        await turn(session_id, message)
        if not _stdin_is_tty():
            return
        reply = (await asyncio.to_thread(_read_reply)).strip()
        if not reply:
            return
        message = reply


def run_local(text: str, *, local_specialists: bool) -> int:
    """Run the Director in-process; return the exit code (0 done, 1 failed, 130 interrupted).

    stdout carries only the session line, the Director's text and the tool markers. Anything
    else printed during the run (the Director's LoggingPlugin, with token counts) goes to stderr.
    """
    set_specialist_urls(local_specialists=local_specialists)
    return _run_session(text, _start_local, LOCAL_INTERRUPT)


def run_remote(text: str) -> int:
    """Run the deployed Director on Agent Engine; same exit codes and output as run_local.

    With `agent_engine.id` empty it stops (exit 1) before any client is built.
    """
    return _run_session(text, _start_remote, REMOTE_INTERRUPT)


def _run_session(text: str, start: Callable[[TextIO], Awaitable[tuple[str, Turn]]], interrupted: str) -> int:
    out = sys.stdout
    code, _ = run_guarded(lambda: _session(text, out, start), interrupted)
    return code
