"""m6-cli: `cfoundry config`, `card`, `status`, `deploy`, `teardown` (design D4–D7)."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from campaign_foundry import config as cfg
from campaign_foundry.cli import app
from campaign_foundry.config import KEY_TO_ENV

runner = CliRunner()

SENTINELS = {
    "NOTION_TOKEN": "SENTINEL-notion-token-0001",
    "NOTION_PROJECT_DATABASE_ID": "SENTINEL-project-db-0002",
    "NOTION_TASKS_DATABASE_ID": "SENTINEL-tasks-db-0003",
}


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty project dir as cwd, with no setting inherited from the developer's shell."""
    for env in (*KEY_TO_ENV.values(), *SENTINELS):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.delenv(cfg.CONFIG_PATH_ENV, raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def write_config(directory: Path, text: str) -> None:
    (directory / "config.yaml").write_text(text)


def assert_no_sentinel(output: str) -> None:
    for value in SENTINELS.values():
        assert value not in output


# --------------------------------------------------------------------------- #
# 1.2 cfoundry config
# --------------------------------------------------------------------------- #


def row(output: str, key: str) -> str:
    return next(line for line in output.splitlines() if line.strip().startswith(key + " "))


def test_config_names_each_source(workdir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_config(workdir, "gemini:\n  model: from-file\n  image_model: img-file\n")
    monkeypatch.setenv("GEMINI_MODEL", "from-shell")
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 0, result.output
    assert "from-shell" in row(result.output, "gemini.model") and "[shell]" in row(result.output, "gemini.model")
    assert "img-file" in row(result.output, "gemini.image_model") and "[config.yaml]" in row(result.output, "gemini.image_model")
    assert "8081" in row(result.output, "port_base") and "[default]" in row(result.output, "port_base")
    assert "[unset]" in row(result.output, "agent_engine.id")


def test_config_masks_secrets(workdir: Path) -> None:
    write_config(workdir, "gemini:\n  model: m\n")
    (workdir / ".env").write_text("".join(f"{k}={v}\n" for k, v in list(SENTINELS.items())[:1]))
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 0, result.output
    assert_no_sentinel(result.output)
    assert "NOTION_TOKEN: set" in result.output
    assert "NOTION_PROJECT_DATABASE_ID: not set" in result.output
    assert "NOTION_TASKS_DATABASE_ID: not set" in result.output


def test_config_without_config_yaml_exits_1(workdir: Path) -> None:
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 1
    assert "config.example.yaml" in result.output


# --------------------------------------------------------------------------- #
# 1.3 No command prints a secret (cli spec: Secrets never printed)
# --------------------------------------------------------------------------- #

# Every implemented command that can run offline here; later groups append theirs.
OFFLINE_COMMANDS: list[list[str]] = [
    ["config"],
    ["run", "--dry-run", "--local", "-b", "a brief"],
    ["run", "--dry-run", "-b", "a brief"],
]


@pytest.mark.parametrize("args", OFFLINE_COMMANDS, ids=" ".join)
def test_no_command_prints_a_secret(args: list[str], workdir: Path) -> None:
    write_config(workdir, "gemini:\n  model: m\ngcs:\n  images_bucket: b\n")
    (workdir / ".env").write_text("".join(f"{k}={v}\n" for k, v in SENTINELS.items()))
    result = runner.invoke(app, args)
    assert result.exit_code in (0, 1, 2), result.output
    assert_no_sentinel(result.output)


# --------------------------------------------------------------------------- #
# 2.1 / 2.2 cfoundry card and status: an HTTP stub server stands in for the services
# --------------------------------------------------------------------------- #

import json  # noqa: E402
import threading  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402

from campaign_foundry.cli import _remote, infra  # noqa: E402
from campaign_foundry.cli._common import AGENT_DIRS, URL_ENV  # noqa: E402


def good_card(agent: str) -> dict:
    return {"name": AGENT_DIRS[agent], "description": f"{agent} does things",
            "skills": [{"id": "s1", "name": f"{agent} skill"}]}


@pytest.fixture
def card_server(monkeypatch: pytest.MonkeyPatch):
    """Serve `/<agent>/.well-known/agent.json`; `cards[agent]` sets the body (dict) or an int status."""
    cards: dict[str, object] = {agent: good_card(agent) for agent in URL_ENV}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            agent = self.path.strip("/").split("/")[0]
            body = cards.get(agent, 404)
            if isinstance(body, int):
                self.send_response(body)
                self.end_headers()
                return
            data = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    for agent, env in URL_ENV.items():
        monkeypatch.setenv(env, f"{base}/{agent}")
    yield cards, base
    server.shutdown()


def test_card_prints_the_card(workdir: Path, card_server) -> None:
    result = runner.invoke(app, ["card", "critic"])
    assert result.exit_code == 0, result.output
    assert "name: critic" in result.output
    assert "/critic/.well-known/agent.json" in result.output
    assert "description: critic does things" in result.output
    assert "skills: critic skill" in result.output


def test_card_wrong_name_exits_1(workdir: Path, card_server) -> None:
    cards, base = card_server
    cards["critic"] = good_card("copy")
    result = runner.invoke(app, ["card", "critic"])
    assert result.exit_code == 1
    assert f"{base}/critic/.well-known/agent.json" in result.output
    assert "'critic'" in result.output and "'copywriter'" in result.output


def test_card_unreachable_exits_1(workdir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import socket

    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()  # nothing listens here now
    monkeypatch.setenv("CRITIC_AGENT_URL", f"http://127.0.0.1:{port}")
    result = runner.invoke(app, ["card", "critic"])
    assert result.exit_code == 1
    assert f"http://127.0.0.1:{port}/.well-known/agent.json" in result.output
    assert "unreachable" in result.output


def test_card_director_is_a_usage_error(workdir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(infra, "fetch_card", lambda *a: pytest.fail("network call"))
    result = runner.invoke(app, ["card", "director"])
    assert result.exit_code == 2


def status_row(output: str, item: str) -> str:
    return next(line for line in output.splitlines() if line.startswith(item + " "))


def test_status_all_up_without_engine(workdir: Path, card_server) -> None:
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0, result.output
    for agent in URL_ENV:
        assert " up " in status_row(result.output, agent)
    assert "not configured" in status_row(result.output, "director")


def test_status_one_down_exits_1(workdir: Path, card_server) -> None:
    cards, _ = card_server
    cards["design"] = 503
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 1
    assert "down" in status_row(result.output, "design") and "HTTP 503" in status_row(result.output, "design")
    assert " up " in status_row(result.output, "critic")


@pytest.fixture
def engine_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_ENGINE_ID", "123")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj-1")
    monkeypatch.setenv("CLOUD_RUN_REGION", "us-central1")


def test_status_engine_found(workdir: Path, card_server, engine_settings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_remote, "connect", lambda env=None: object())
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0, result.output
    row_text = status_row(result.output, "director")
    assert " up " in row_text and "reasoningEngines/123" in row_text


def test_status_engine_lookup_fails(workdir: Path, card_server, engine_settings, monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(env=None):
        raise RuntimeError("404 NOT_FOUND: engine 123")

    monkeypatch.setattr(_remote, "connect", missing)
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 1
    assert "down" in status_row(result.output, "director") and "NOT_FOUND" in status_row(result.output, "director")


@pytest.mark.parametrize("args", [["card", "critic"], ["status"]], ids=" ".join)
def test_card_and_status_print_no_secret(args: list[str], workdir: Path, card_server) -> None:
    write_config(workdir, "gemini:\n  model: m\n")
    (workdir / ".env").write_text("".join(f"{k}={v}\n" for k, v in SENTINELS.items()))
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert_no_sentinel(result.output)


# --------------------------------------------------------------------------- #
# 3.1 cfoundry deploy: the two scripts' main(argv) are stubbed
# --------------------------------------------------------------------------- #

from types import SimpleNamespace  # noqa: E402


@pytest.fixture
def deploy_stubs(workdir: Path, monkeypatch: pytest.MonkeyPatch):
    """Stub both deploy scripts. The specialists stub writes a new Critic URL to config.yaml."""
    write_config(workdir, 'agent_urls:\n  critic: "https://old-critic"\n')
    calls: list[tuple[str, list[str], str]] = []
    state = {"specialists_exit": None}

    def specialists_main(argv: list[str]) -> None:
        calls.append(("specialists", argv, ""))
        write_config(workdir, 'agent_urls:\n  critic: "https://new-critic"\n')
        if state["specialists_exit"] is not None:
            raise SystemExit(state["specialists_exit"])

    def orchestrator_main(argv: list[str]) -> int:
        import os

        calls.append(("director", argv, os.environ.get("CRITIC_AGENT_URL", "")))
        return 0

    modules = {
        "deploy_all_specialists": SimpleNamespace(main=specialists_main),
        "deploy_orchestrator": SimpleNamespace(main=orchestrator_main),
    }
    monkeypatch.setattr(infra, "load_deploy_script", lambda name: modules[name])
    return calls, state


def test_deploy_two_specialists_only(deploy_stubs) -> None:
    calls, _ = deploy_stubs
    result = runner.invoke(app, ["deploy", "-a", "critic", "-a", "copy"])
    assert result.exit_code == 0, result.output
    assert calls == [("specialists", ["--only", "critic,copy"], "")]


def test_deploy_all_reloads_urls_for_the_director(deploy_stubs) -> None:
    calls, _ = deploy_stubs
    result = runner.invoke(app, ["deploy"])
    assert result.exit_code == 0, result.output
    assert [c[0] for c in calls] == ["specialists", "director"]
    assert calls[0][1] == []
    assert calls[1][1] == ["--action", "deploy"]
    assert calls[1][2] == "https://new-critic"  # not the URL loaded at startup


def test_deploy_specialist_failure_stops_the_director(deploy_stubs) -> None:
    calls, state = deploy_stubs
    state["specialists_exit"] = 1
    result = runner.invoke(app, ["deploy", "-a", "all"])
    assert result.exit_code == 1
    assert [c[0] for c in calls] == ["specialists"]
    assert "Director was not deployed" in result.output


def test_deploy_director_new(deploy_stubs) -> None:
    calls, _ = deploy_stubs
    result = runner.invoke(app, ["deploy", "-a", "director", "--new"])
    assert result.exit_code == 0, result.output
    assert calls == [("director", ["--action", "deploy", "--new"], "https://old-critic")]


@pytest.mark.parametrize("args", [["deploy", "-a", "critic", "--new"], ["deploy", "-a", "nobody"]], ids=" ".join)
def test_deploy_usage_errors_call_nothing(args: list[str], deploy_stubs) -> None:
    calls, _ = deploy_stubs
    result = runner.invoke(app, args)
    assert result.exit_code == 2
    assert calls == []


# --------------------------------------------------------------------------- #
# 3.2 cfoundry teardown: the real script, copied to a temp tree, with a stub gcloud
# (the harness of tests/test_teardown.py: no real .env is read, no cloud call is possible)
# --------------------------------------------------------------------------- #

import shutil  # noqa: E402
import subprocess  # noqa: E402
import sys  # noqa: E402

from test_teardown import NUMBERED, SCRIPT, STUB_GCLOUD  # noqa: E402

TEARDOWN_CONFIG = NUMBERED.replace(
    "agent_engine:\n  resource_name: projects/proj-1/locations/europe-west4/reasoningEngines/9\n", "")


@pytest.fixture
def teardown_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """A temp copy of the script, a bin dir with a stub gcloud, and a gcloud call log."""
    (tmp_path / "deploy").mkdir()
    script = tmp_path / "deploy" / "teardown_gcp.sh"
    shutil.copy(SCRIPT, script)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "uv").write_text(f'#!/bin/sh\nshift; shift; exec "{sys.executable}" "$@"\n')
    (bin_dir / "gcloud").write_text(STUB_GCLOUD)
    for stub in ("uv", "gcloud"):
        (bin_dir / stub).chmod(0o755)
    for tool in ("dirname", "sed", "grep", "tail", "bash"):
        if path := shutil.which(tool):
            (bin_dir / tool).symlink_to(path)
    config = tmp_path / "config.yaml"
    config.write_text(TEARDOWN_CONFIG)
    log = tmp_path / "gcloud.log"
    for env in KEY_TO_ENV.values():
        monkeypatch.delenv(env, raising=False)
    for legacy in ("GCP_PROJECT_ID", "PROJECT_ID", "GCP_REGION", "LOCATION", "REGION"):
        monkeypatch.delenv(legacy, raising=False)
    monkeypatch.setenv("PATH", str(bin_dir))
    monkeypatch.setenv(cfg.CONFIG_PATH_ENV, str(config))
    monkeypatch.setenv("GCLOUD_LOG", str(log))
    monkeypatch.setattr(infra, "TEARDOWN_SCRIPT", script)
    monkeypatch.chdir(tmp_path)
    return SimpleNamespace(script=script, log=log, bin=bin_dir, config=config)


def gcloud_calls(tree) -> list[str]:
    return tree.log.read_text().splitlines() if tree.log.exists() else []


def test_teardown_dry_run_deletes_and_asks_nothing(teardown_tree, capfd: pytest.CaptureFixture[str]) -> None:
    result = runner.invoke(app, ["teardown", "--dry-run"])
    out = capfd.readouterr().out
    assert result.exit_code == 0
    assert "Dry run: nothing was deleted" in out and "Continue?" not in out
    assert not any(c.startswith(("storage rm", "run services delete")) for c in gcloud_calls(teardown_tree))


def test_teardown_yes_skips_the_prompt_and_keeps_the_bucket(teardown_tree, capfd: pytest.CaptureFixture[str]) -> None:
    result = runner.invoke(app, ["teardown", "--yes"])
    out = capfd.readouterr().out
    assert result.exit_code == 0, out
    assert "Teardown Complete" in out and "Images bucket: gs://my-own-bucket kept" in out
    assert not any("gs://my-own-bucket" in c for c in gcloud_calls(teardown_tree) if c.startswith("storage rm"))


def test_teardown_yes_include_bucket_deletes_it(teardown_tree, capfd: pytest.CaptureFixture[str]) -> None:
    result = runner.invoke(app, ["teardown", "--yes", "--include-bucket"])
    capfd.readouterr()
    assert result.exit_code == 0
    assert "storage rm -r gs://my-own-bucket --quiet" in gcloud_calls(teardown_tree)


def test_teardown_without_yes_asks_on_stdin(teardown_tree) -> None:
    """A real `cfoundry teardown` process: the script's own prompt reads the inherited stdin."""
    code = ("import sys; from campaign_foundry.cli import app, infra; "
            "infra.TEARDOWN_SCRIPT = sys.argv[1]; sys.argv = ['cfoundry', 'teardown']; app()")
    import os

    done = subprocess.run([sys.executable, "-c", code, str(teardown_tree.script)], input="no\n",
                          capture_output=True, text=True, timeout=60, env=dict(os.environ))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "Continue?" in done.stdout and "Teardown cancelled" in done.stdout
    assert not any(c.startswith(("storage rm", "run services delete")) for c in gcloud_calls(teardown_tree))
