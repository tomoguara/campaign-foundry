"""`cfoundry dev up|down`: the five specialists as local background A2A services (m6-director D5).

`up` starts each specialist with `python agents/<folder>/agent.py` on its D2 port,
bound to 127.0.0.1, logs to `.cfoundry/dev/<agent>.log`, and records it in
`.cfoundry/dev/pids.json` right after it starts. `down` stops only the recorded
PIDs, and only while their command line still names the recorded script, so a
reused PID is never signalled. No process is ever found by name or pattern.

`start_specialists` and `stop_specialists` are also used by the opt-in live test.
"""

from __future__ import annotations

import datetime as dt
import errno
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

import typer

from campaign_foundry.cli._common import (
    IMAGE_BACKEND_ENV,
    LOCAL_HOST,
    PROJECT_ROOT,
    URL_ENV,
    ImageBackend,
    agent_dir,
    local_port,
    local_url,
)

app = typer.Typer(help="Run the five specialists locally in the background.", no_args_is_help=True)

STATE_DIR = PROJECT_ROOT / ".cfoundry" / "dev"
CARD_PATH = "/.well-known/agent.json"
CARD_TIMEOUT_S = 30.0
POLL_INTERVAL_S = 0.5
STOP_GRACE_S = 10.0

SPECIALISTS: tuple[str, ...] = tuple(URL_ENV)  # pipeline order: strategist, copy, design, critic, pm
# `--only` accepts the CLI name, the agent folder name, or the Director's tool name.
ALIASES: dict[str, str] = {
    **{name: name for name in SPECIALISTS},
    "brand_strategist": "strategist",
    "copywriter": "copy",
    "designer": "design",
    "project_manager": "pm",
}


@dataclass
class Outcome:
    name: str
    port: int
    pid: int | None
    state: str  # running | failed | refused | stopped | killed | not running | not signalled
    detail: str = ""


# --------------------------------------------------------------------------- #
# State file
# --------------------------------------------------------------------------- #


def pids_file() -> Path:
    return STATE_DIR / "pids.json"


def log_file(name: str) -> Path:
    return STATE_DIR / f"{name}.log"


def read_state() -> dict[str, dict[str, Any]]:
    path = pids_file()
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_state(state: Mapping[str, Mapping[str, Any]]) -> None:
    path = pids_file()
    if not state:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


# --------------------------------------------------------------------------- #
# Process checks (by PID only)
# --------------------------------------------------------------------------- #


def pid_alive(pid: int) -> bool:
    """True if ``pid`` is a live process. Reaps it first if it is our own exited child."""
    try:
        reaped, _ = os.waitpid(pid, os.WNOHANG)
        if reaped == pid:
            return False
    except ChildProcessError:
        pass  # not our child: started by an earlier `cfoundry dev up`
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def command_line(pid: int) -> str:
    """The process's command line, or "" if it has gone."""
    result = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, check=False)
    return result.stdout.strip()


def is_recorded_process(entry: Mapping[str, Any]) -> bool:
    """The recorded PID is alive and still runs the recorded script."""
    pid = int(entry["pid"])
    return pid_alive(pid) and str(entry["script"]) in command_line(pid)


def port_free(port: int) -> bool:
    """True unless something listens on the port. SO_REUSEADDR, as uvicorn sets it, so a
    connection left in TIME_WAIT by the last run does not count as "in use"."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((LOCAL_HOST, port))
        except OSError as exc:
            if exc.errno in (errno.EADDRINUSE, errno.EACCES):
                return False
            raise
    return True


def card_answers(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{LOCAL_HOST}:{port}{CARD_PATH}", timeout=2) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError):
        return False


# --------------------------------------------------------------------------- #
# up / down logic
# --------------------------------------------------------------------------- #


def resolve_names(only: str | None) -> list[str]:
    """Return the selected specialists in pipeline order; BadParameter (exit 2) on an unknown name."""
    if not only:
        return list(SPECIALISTS)
    wanted: set[str] = set()
    for raw in only.split(","):
        name = raw.strip()
        if not name:
            continue
        if name not in ALIASES:
            raise typer.BadParameter(
                f"unknown specialist {name!r}; expected some of {', '.join(SPECIALISTS)}", param_hint="'--only'"
            )
        wanted.add(ALIASES[name])
    if not wanted:
        raise typer.BadParameter("no specialist named", param_hint="'--only'")
    return [name for name in SPECIALISTS if name in wanted]


def _wait_for_card(proc: subprocess.Popen, port: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while True:
        if card_answers(port):
            return True
        if proc.poll() is not None or time.monotonic() >= deadline:
            return False
        time.sleep(POLL_INTERVAL_S)


def start_specialists(
    names: Iterable[str],
    *,
    env: Mapping[str, str] | None = None,
    timeout: float = CARD_TIMEOUT_S,
) -> list[Outcome]:
    """Start each named specialist in the background; record it; wait for its card."""
    base_env = dict(os.environ if env is None else env)
    outcomes: list[Outcome] = []
    for name in names:
        port = local_port(name)
        script = str(agent_dir(name) / "agent.py")
        state = read_state()
        entry = state.get(name)
        if entry and is_recorded_process(entry):
            outcomes.append(Outcome(name, port, int(entry["pid"]), "refused", f"already running (PID {entry['pid']})"))
            continue
        if not port_free(port):
            outcomes.append(Outcome(name, port, None, "refused", f"port {port} is in use"))
            continue

        log_path = log_file(name)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        child_env = base_env | {"HOST": LOCAL_HOST, "PORT": str(port), "PYTHONUNBUFFERED": "1"}
        with log_path.open("ab") as log:
            proc = subprocess.Popen(
                [sys.executable, script],
                cwd=str(PROJECT_ROOT),
                env=child_env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        state[name] = {
            "pid": proc.pid,
            "port": port,
            "script": script,
            "started": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        }
        write_state(state)  # before waiting, so a crash midway still records what runs

        if _wait_for_card(proc, port, timeout):
            outcomes.append(Outcome(name, port, proc.pid, "running"))
        elif proc.poll() is not None:
            outcomes.append(Outcome(name, port, proc.pid, "failed", f"exited during startup; see {_rel(log_path)}"))
        else:
            outcomes.append(
                Outcome(name, port, proc.pid, "failed", f"card did not answer within {timeout:g} s; see {_rel(log_path)}")
            )
    return outcomes


def stop_specialists(names: Iterable[str] | None = None, *, grace: float = STOP_GRACE_S) -> list[Outcome]:
    """Stop recorded specialists by PID (SIGTERM, then SIGKILL after ``grace`` s); prune the file."""
    state = read_state()
    selected = [n for n in (names if names is not None else list(state)) if n in state]
    outcomes: list[Outcome] = []
    for name in selected:
        entry = state[name]
        pid, port = int(entry["pid"]), int(entry["port"])
        if not pid_alive(pid):
            outcomes.append(Outcome(name, port, pid, "not running"))
        elif str(entry["script"]) not in command_line(pid):
            outcomes.append(
                Outcome(name, port, pid, "not signalled", f"PID {pid} no longer runs {entry['script']}")
            )
        else:
            outcomes.append(Outcome(name, port, pid, _terminate(pid, grace)))
        del state[name]
        write_state(state)
    return outcomes


def _terminate(pid: int, grace: float) -> str:
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return "stopped"
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline:
        if not pid_alive(pid):
            return "stopped"
        time.sleep(0.2)
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return "stopped"
    for _ in range(25):  # reap our own child, if it is one
        if not pid_alive(pid):
            break
        time.sleep(0.2)
    return "killed"


def export_line() -> str:
    """The shell line that points the Director (e.g. under `adk web`) at the local specialists."""
    return "export " + " ".join(f"{URL_ENV[name]}={local_url(name)}" for name in SPECIALISTS)


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(PROJECT_ROOT))
    except ValueError:
        return str(path)


def _print_table(outcomes: list[Outcome], echo: Callable[..., None] = typer.echo) -> None:
    echo(f"{'agent':<12}{'port':<7}{'pid':<9}state")
    for o in outcomes:
        line = f"{o.name:<12}{o.port:<7}{(o.pid or '-')!s:<9}{o.state}"
        echo(line + (f"  ({o.detail})" if o.detail else ""))


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

OnlyOption = Annotated[
    str | None,
    typer.Option("--only", help="Comma-separated subset, e.g. critic,designer (default: all five)."),
]


ImageBackendOption = Annotated[
    ImageBackend | None,
    typer.Option(
        "--image-backend",
        help="Image backend the started Designer and Critic use (over image_backend in config.yaml).",
    ),
]


@app.command()
def up(only: OnlyOption = None, image_backend: ImageBackendOption = None) -> None:
    """Start the specialists in the background on their local ports (127.0.0.1)."""
    names = resolve_names(only)
    env = dict(os.environ)
    if image_backend is not None:  # m6-cli D24: the specialists, not the CLI, make and review images
        env[IMAGE_BACKEND_ENV] = image_backend.value
    outcomes = start_specialists(names, env=env)
    typer.echo(f"image backend: {env.get(IMAGE_BACKEND_ENV) or 'gemini'}")
    _print_table(outcomes)
    typer.echo("")
    typer.echo(export_line())
    typer.echo("`cfoundry run --local --local-specialists` needs no export. Stop them with `cfoundry dev down`.")
    failed = [o for o in outcomes if o.state != "running"]
    for o in failed:
        typer.echo(f"error: {o.name}: {o.detail}", err=True)
    if failed:
        raise typer.Exit(1)


@app.command()
def down(only: OnlyOption = None) -> None:
    """Stop the specialists recorded by `cfoundry dev up` (by PID only)."""
    names = resolve_names(only) if only else None
    outcomes = stop_specialists(names)
    if not outcomes:
        typer.echo("nothing recorded: no specialists to stop")
        return
    _print_table(outcomes)
