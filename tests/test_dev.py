"""`cfoundry dev up|down` (m6-director design D5). Offline: Popen, the card poll and signals are faked."""

from __future__ import annotations

import json
import re
import signal
from pathlib import Path

import pytest
from typer.testing import CliRunner

from campaign_foundry.cli import app
from campaign_foundry.cli import dev

runner = CliRunner()
REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = {
    "strategist": "brand_strategist",
    "copy": "copywriter",
    "design": "designer",
    "critic": "critic",
    "pm": "project_manager",
}


class FakeProc:
    """A started specialist: alive until signalled; `exits` makes it exit at startup."""

    next_pid = 40001

    def __init__(self, world: "World", args, env, exits: bool) -> None:
        self.args, self.env = args, env
        self.pid = FakeProc.next_pid
        FakeProc.next_pid += 1
        self.returncode = 1 if exits else None
        world.alive[self.pid] = (not exits, args[1])

    def poll(self):
        return self.returncode


class World:
    """Fake processes, ports and cards, keyed by PID / port."""

    def __init__(self) -> None:
        self.alive: dict[int, tuple[bool, str]] = {}  # pid -> (alive, command line)
        self.started: list[FakeProc] = []
        self.taken_ports: set[int] = set()
        self.exit_on_start: set[str] = set()
        self.silent: set[str] = set()  # alive, but the card never answers
        self.signals: list[tuple[int, int]] = []
        self.ignore_term: set[int] = set()


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    w = World()
    for name in ("CFOUNDRY_PORT_BASE",):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(dev, "STATE_DIR", tmp_path / ".cfoundry" / "dev")
    monkeypatch.setattr(dev, "POLL_INTERVAL_S", 0.0)
    monkeypatch.setattr(dev.time, "sleep", lambda s: None)

    def fake_popen(args, cwd=None, env=None, stdin=None, stdout=None, stderr=None, start_new_session=False):
        assert start_new_session is True
        assert stdout is not None and "a" in stdout.mode  # append mode
        name = next(n for n, folder in SCRIPTS.items() if f"/{folder}/agent.py" in args[1])
        proc = FakeProc(w, args, env, exits=name in w.exit_on_start)
        w.started.append(proc)
        return proc

    def port_of(name: str) -> int:
        return dev.local_port(name)

    def fake_card(port: int) -> bool:
        for proc in w.started:
            name = next(n for n, folder in SCRIPTS.items() if f"/{folder}/agent.py" in proc.args[1])
            if port_of(name) == port and name not in w.silent and w.alive.get(proc.pid, (False, ""))[0]:
                return True
        return False

    def fake_kill(pid: int, sig: int) -> None:
        if pid not in w.alive or not w.alive[pid][0]:
            raise ProcessLookupError
        if sig == 0:
            return
        w.signals.append((pid, sig))
        if sig == signal.SIGKILL or pid not in w.ignore_term:
            w.alive[pid] = (False, w.alive[pid][1])

    def fake_waitpid(pid: int, options: int):
        raise ChildProcessError

    monkeypatch.setattr(dev.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(dev, "card_answers", fake_card)
    monkeypatch.setattr(dev, "port_free", lambda port: port not in w.taken_ports)
    monkeypatch.setattr(dev, "command_line", lambda pid: (f"python {w.alive[pid][1]}" if w.alive.get(pid, (False,))[0] else ""))
    monkeypatch.setattr(dev.os, "kill", fake_kill)
    monkeypatch.setattr(dev.os, "waitpid", fake_waitpid)
    # Deadlines: let time run fast so the 30 s / 10 s waits finish at once.
    clock = iter(range(0, 10**6, 5))
    monkeypatch.setattr(dev.time, "monotonic", lambda: float(next(clock)))
    return w


def state(world_dir: Path | None = None) -> dict:
    path = dev.pids_file()
    return json.loads(path.read_text()) if path.is_file() else {}


# --------------------------------------------------------------------------- #
# up
# --------------------------------------------------------------------------- #


def test_up_starts_all_five_with_host_port_and_logs(world: World) -> None:
    result = runner.invoke(app, ["dev", "up"])
    assert result.exit_code == 0, result.output
    assert [Path(p.args[1]).parent.name for p in world.started] == list(SCRIPTS.values())
    for i, proc in enumerate(world.started):
        assert proc.env["HOST"] == "127.0.0.1"
        assert proc.env["PORT"] == str(8081 + i)
        assert proc.args[1] == str(REPO_ROOT / "agents" / list(SCRIPTS.values())[i] / "agent.py")
    recorded = state()
    assert list(recorded) == list(SCRIPTS)
    for i, (name, entry) in enumerate(recorded.items()):
        assert entry["port"] == 8081 + i and entry["pid"] == world.started[i].pid
        assert entry["script"].endswith(f"agents/{SCRIPTS[name]}/agent.py") and entry["started"]
        assert dev.log_file(name).is_file()
    for name in SCRIPTS:
        assert re.search(rf"^{name}\s+\d+\s+\d+\s+running", result.output, re.M), name


def test_up_prints_the_export_line_with_five_local_urls(world: World) -> None:
    result = runner.invoke(app, ["dev", "up", "--only", "critic"])
    assert result.exit_code == 0
    (line,) = [l for l in result.output.splitlines() if l.startswith("export ")]
    assert line == (
        "export STRATEGIST_AGENT_URL=http://localhost:8081 COPYWRITER_AGENT_URL=http://localhost:8082 "
        "DESIGNER_AGENT_URL=http://localhost:8083 CRITIC_AGENT_URL=http://localhost:8084 "
        "PM_AGENT_URL=http://localhost:8085"
    )
    assert "--local-specialists` needs no export" in result.output


def test_taken_port_is_refused_and_named(world: World) -> None:
    world.taken_ports.add(8084)
    result = runner.invoke(app, ["dev", "up"])
    assert result.exit_code == 1
    assert "critic" not in [n for n, folder in SCRIPTS.items() for p in world.started if f"/{folder}/" in p.args[1]]
    assert "port 8084 is in use" in result.output
    assert len(world.started) == 4 and "critic" not in state()


def test_recorded_live_pid_is_refused(world: World) -> None:
    assert runner.invoke(app, ["dev", "up", "--only", "critic"]).exit_code == 0
    result = runner.invoke(app, ["dev", "up", "--only", "critic"])
    assert result.exit_code == 1
    assert "already running" in result.output
    assert len(world.started) == 1


def test_stale_recorded_pid_is_replaced(world: World) -> None:
    assert runner.invoke(app, ["dev", "up", "--only", "critic"]).exit_code == 0
    first = world.started[0].pid
    world.alive[first] = (False, world.alive[first][1])  # it died on its own
    assert runner.invoke(app, ["dev", "up", "--only", "critic"]).exit_code == 0
    assert state()["critic"]["pid"] == world.started[1].pid


def test_agent_that_exits_early_names_its_log(world: World) -> None:
    world.exit_on_start.add("design")
    result = runner.invoke(app, ["dev", "up"])
    assert result.exit_code == 1
    assert "design" in result.output and ".cfoundry/dev/design.log" in result.output
    assert re.search(r"^critic\s+8084\s+\d+\s+running", result.output, re.M)  # the others still start
    assert "design" in state()  # recorded before the wait


def test_card_timeout_names_the_log(world: World) -> None:
    world.silent.add("pm")
    result = runner.invoke(app, ["dev", "up", "--only", "pm"])
    assert result.exit_code == 1
    assert "did not answer within 30 s" in result.output and ".cfoundry/dev/pm.log" in result.output


def test_only_starts_the_named_two(world: World) -> None:
    result = runner.invoke(app, ["dev", "up", "--only", "critic,designer"])
    assert result.exit_code == 0, result.output
    assert [Path(p.args[1]).parent.name for p in world.started] == ["designer", "critic"]
    assert list(state()) == ["design", "critic"]


def test_unknown_only_name_is_a_usage_error(world: World) -> None:
    result = runner.invoke(app, ["dev", "up", "--only", "critic,painter"])
    assert result.exit_code == 2
    assert world.started == []


# --------------------------------------------------------------------------- #
# down
# --------------------------------------------------------------------------- #


def test_down_stops_every_recorded_pid_and_removes_the_file(world: World) -> None:
    assert runner.invoke(app, ["dev", "up"]).exit_code == 0
    pids = [p.pid for p in world.started]
    result = runner.invoke(app, ["dev", "down"])
    assert result.exit_code == 0, result.output
    assert world.signals == [(pid, signal.SIGTERM) for pid in pids]
    assert not dev.pids_file().exists()
    assert result.output.count("stopped") == 5


def test_down_signals_only_recorded_pids(world: World) -> None:
    assert runner.invoke(app, ["dev", "up", "--only", "critic"]).exit_code == 0
    world.alive[99999] = (True, str(REPO_ROOT / "agents" / "critic" / "agent.py"))  # unrelated, same script
    runner.invoke(app, ["dev", "down"])
    assert [pid for pid, _ in world.signals] == [world.started[0].pid]
    assert world.alive[99999][0] is True


def test_down_kills_after_the_grace_period(world: World) -> None:
    assert runner.invoke(app, ["dev", "up", "--only", "critic"]).exit_code == 0
    pid = world.started[0].pid
    world.ignore_term.add(pid)
    result = runner.invoke(app, ["dev", "down"])
    assert world.signals == [(pid, signal.SIGTERM), (pid, signal.SIGKILL)]
    assert "killed" in result.output


def test_reused_pid_is_not_signalled_and_is_reported(world: World) -> None:
    assert runner.invoke(app, ["dev", "up", "--only", "critic"]).exit_code == 0
    pid = world.started[0].pid
    world.alive[pid] = (True, "/usr/bin/vim notes.txt")  # PID reused by another program
    result = runner.invoke(app, ["dev", "down"])
    assert result.exit_code == 0
    assert world.signals == []
    assert "not signalled" in result.output and "no longer runs" in result.output
    assert not dev.pids_file().exists()


def test_dead_pid_is_pruned_without_error(world: World) -> None:
    assert runner.invoke(app, ["dev", "up", "--only", "critic,pm"]).exit_code == 0
    critic = world.started[0].pid
    world.alive[critic] = (False, world.alive[critic][1])
    result = runner.invoke(app, ["dev", "down", "--only", "critic"])
    assert result.exit_code == 0
    assert "not running" in result.output and world.signals == []
    assert list(state()) == ["pm"]  # the file keeps the others until they are stopped


def test_down_with_nothing_recorded(world: World) -> None:
    result = runner.invoke(app, ["dev", "down"])
    assert result.exit_code == 0 and "nothing recorded" in result.output


def test_dev_never_matches_processes_by_name() -> None:
    source = (REPO_ROOT / "src" / "campaign_foundry" / "cli" / "dev.py").read_text(encoding="utf-8")
    code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#"))
    for forbidden in ("pkill", "killall", "pgrep", "psutil", "process_iter", "os.killpg", "-ef"):
        assert forbidden not in code, forbidden
    assert '"ps", "-o", "command=", "-p"' in code  # the only ps call: one PID's command line


def test_real_port_probe_detects_a_bound_port() -> None:
    import socket

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        assert dev.port_free(port) is False
    assert dev.port_free(port) is True


def test_port_probe_ignores_time_wait() -> None:
    """Found in task 8.2: a run's closed connections left TIME_WAIT sockets on the ports."""
    import socket

    with socket.socket() as server:
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        client = socket.create_connection(("127.0.0.1", port))
        conn, _ = server.accept()
        conn.close()  # the server side closes first: its socket goes to TIME_WAIT
        client.close()
    assert dev.port_free(port) is True


# --------------------------------------------------------------------------- #
# m6-cli D24: the image backend is the specialists', set by `dev up`
# --------------------------------------------------------------------------- #


def test_up_image_backend_reaches_every_specialist(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IMAGE_BACKEND", "gemini")
    result = runner.invoke(app, ["dev", "up", "--image-backend", "placeholder"])
    assert result.exit_code == 0, result.output
    assert [proc.env["IMAGE_BACKEND"] for proc in world.started] == ["placeholder"] * 5
    assert "image backend: placeholder" in result.output
    import os

    assert os.environ["IMAGE_BACKEND"] == "gemini"  # the CLI's own environment is unchanged


def test_up_without_image_backend_keeps_the_setting(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IMAGE_BACKEND", "placeholder")
    result = runner.invoke(app, ["dev", "up", "--only", "design"])
    assert result.exit_code == 0, result.output
    assert world.started[0].env["IMAGE_BACKEND"] == "placeholder"


def test_run_has_no_image_backend_option() -> None:
    result = runner.invoke(app, ["run", "--local", "--image-backend", "placeholder", "-b", "x"])
    assert result.exit_code == 2
