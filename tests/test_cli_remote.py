"""The deployed Director run, the dry run and run_campaign.py (m6-deploy tasks 4.1-4.4).

Offline: the Agent Engine client is faked; nothing here opens a socket or calls a model.
"""

from __future__ import annotations

import asyncio
import importlib
import importlib.util
import re
import socket
import sys
from pathlib import Path

import pytest
from typer.testing import CliRunner

from campaign_foundry.cli import _dry_run, _remote, app
from campaign_foundry.cli._common import PORT_BASE_ENV, URL_ENV
from campaign_foundry.cli._stream import render_event

REPO_ROOT = Path(__file__).resolve().parent.parent
run_mod = importlib.import_module("campaign_foundry.cli.run")
runner = CliRunner()
ENGINE = {"GOOGLE_CLOUD_PROJECT": "proj-1", "CLOUD_RUN_REGION": "us-central1", "AGENT_ENGINE_ID": "987"}
RESOURCE = "projects/proj-1/locations/us-central1/reasoningEngines/987"


# --------------------------------------------------------------------------- #
# 4.1 _remote: dict events render exactly as ADK events do
# --------------------------------------------------------------------------- #


def _adk_events():
    from google.adk.events import Event
    from google.genai import types

    def event(author, *parts):
        return Event(author=author, invocation_id="inv-1", content=types.Content(role="model", parts=list(parts)))

    return [
        event("user", types.Part(text="the brief")),
        event("creative_director", types.Part(text="Planning the run", thought=True)),
        event("creative_director", types.Part(text="Starting brand_strategist...\n")),
        event("creative_director", types.Part(function_call=types.FunctionCall(name="brand_strategist", args={"request": "x"}))),
        event("brand_strategist", types.Part(function_response=types.FunctionResponse(
            name="brand_strategist", response={"result": "SECRET-RESULT"}))),
        event("creative_director", types.Part(text="FINAL campaign")),
    ]


def test_dict_events_render_like_adk_events() -> None:
    adk_lines: list[str] = []
    dict_lines: list[str] = []
    for event in _adk_events():
        render_event(event, adk_lines.append)
        # The shape Agent Engine streams: the event dumped to JSON, None fields dropped.
        render_event(_remote.as_event(event.model_dump(mode="json", exclude_none=True)), dict_lines.append)
    assert dict_lines == adk_lines == ["Starting brand_strategist...", "→ brand_strategist", "← brand_strategist",
                                       "FINAL campaign"]


def test_resource_name_and_missing_settings() -> None:
    assert _remote.resource_name(ENGINE) == RESOURCE
    with pytest.raises(_remote.RemoteConfigError, match="agent_engine.id.*--local"):
        _remote.resource_name({**ENGINE, "AGENT_ENGINE_ID": ""})
    with pytest.raises(_remote.RemoteConfigError, match="cloud_run.region"):
        _remote.resource_name({**ENGINE, "CLOUD_RUN_REGION": "global"})


# --------------------------------------------------------------------------- #
# 4.2 cfoundry run (default mode), with a fake engine
# --------------------------------------------------------------------------- #


class FakeEngine:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.clients: list[tuple[str, str]] = []
        self.got: list[str] = []
        self.sessions: list[str] = []
        self.turns: list[tuple[str, str, str]] = []
        self.fail: BaseException | None = None
        self.tty = False
        self.replies: list[str] = []
        self.prompts = 0
        monkeypatch.setattr(_remote, "_make_client", self._client)
        monkeypatch.setattr(run_mod, "_stdin_is_tty", lambda: self.tty)
        monkeypatch.setattr(run_mod, "_read_reply", self._reply)

    def _client(self, project: str, location: str):
        self.clients.append((project, location))
        engines = type("Engines", (), {"get": lambda _self, name: self.got.append(name) or self})()
        return type("Client", (), {"agent_engines": engines})()

    def _reply(self) -> str:
        self.prompts += 1
        return self.replies.pop(0) if self.replies else ""

    async def async_create_session(self, user_id: str):
        self.sessions.append(user_id)
        return {"id": "ae-sess-1", "user_id": user_id}

    async def async_stream_query(self, user_id: str, session_id: str, message: str):
        self.turns.append((user_id, session_id, message))
        if self.fail is not None:
            raise self.fail
        print("[sdk] noise on stdout")
        yield {"author": "creative_director", "content": {"parts": [{"text": "Starting brand_strategist..."}]}}
        yield {"author": "creative_director", "content": {"parts": [
            {"function_call": {"name": "brand_strategist", "args": {"request": "x"}}}]}}
        yield {"author": "brand_strategist", "content": {"parts": [
            {"function_response": {"name": "brand_strategist", "response": {"result": "SECRET-RESULT"}}}]}}
        yield {"author": "creative_director", "content": {"parts": [{"text": "FINAL campaign"}]}}


@pytest.fixture
def engine(monkeypatch: pytest.MonkeyPatch) -> FakeEngine:
    for name, value in ENGINE.items():
        monkeypatch.setenv(name, value)
    for name in ("CFOUNDRY_USER_ID", "CFOUNDRY_DEBUG"):
        monkeypatch.delenv(name, raising=False)
    return FakeEngine(monkeypatch)


def test_piped_brief_prints_session_first_and_exits_0(engine: FakeEngine) -> None:
    result = runner.invoke(app, ["run", "-f", "-"], input="EcoFlow bottle\n")
    assert result.exit_code == 0, result.output
    assert result.stdout.splitlines() == [
        "session: ae-sess-1", "Starting brand_strategist...", "→ brand_strategist", "← brand_strategist",
        "FINAL campaign",
    ]
    assert engine.prompts == 0 and engine.turns == [("cfoundry-user", "ae-sess-1", "EcoFlow bottle")]
    assert engine.got == [RESOURCE] and engine.clients == [("proj-1", "us-central1")]
    assert "SECRET-RESULT" not in result.output


def test_terminal_reply_goes_to_the_same_session(engine: FakeEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CFOUNDRY_USER_ID", "ton")
    engine.tty = True
    engine.replies = ["shorter caption 2", ""]
    result = runner.invoke(app, ["run", "--brief", "EcoFlow"])
    assert result.exit_code == 0, result.output
    assert engine.turns == [("ton", "ae-sess-1", "EcoFlow"), ("ton", "ae-sess-1", "shorter caption 2")]
    assert engine.sessions == ["ton"]


def test_stream_error_is_one_line_exit_1(engine: FakeEngine) -> None:
    engine.fail = RuntimeError("503 Service Unavailable\ndetail")
    result = runner.invoke(app, ["run", "--brief", "EcoFlow"])
    assert result.exit_code == 1
    assert "error: 503 Service Unavailable" in result.output
    assert "detail" not in result.output and "Traceback" not in result.output


def test_empty_engine_id_stops_before_any_client(engine: FakeEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_ENGINE_ID", "")
    result = runner.invoke(app, ["run", "--brief", "EcoFlow"])
    assert result.exit_code == 1
    assert "agent_engine.id" in result.output and "--local" in result.output
    assert engine.clients == [] and engine.turns == []


def test_ctrl_c_warns_that_the_run_may_continue(engine: FakeEngine) -> None:
    engine.fail = KeyboardInterrupt()
    result = runner.invoke(app, ["run", "--brief", "EcoFlow"])
    assert result.exit_code == 130
    assert "may continue on Agent Engine (and keep spending)" in result.output


# --------------------------------------------------------------------------- #
# 4.3 --dry-run: offline, never imports the Director
# --------------------------------------------------------------------------- #


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_socket(*args, **kwargs):
        raise AssertionError("the dry run opened a socket")

    monkeypatch.setattr(socket, "socket", no_socket)
    for name in [n for n in sys.modules if n == "creative_director" or n.startswith("creative_director.")]:
        monkeypatch.delitem(sys.modules, name)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj-1")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3-flash-preview")
    monkeypatch.setenv("CLOUD_RUN_REGION", "us-central1")
    monkeypatch.setenv("GCS_IMAGES_BUCKET", "proj-1-campaign-images")
    monkeypatch.delenv(PORT_BASE_ENV, raising=False)
    for var in URL_ENV.values():
        monkeypatch.setenv(var, f"https://{var.lower()}-uc.a.run.app")


def _director_imported() -> bool:
    return any(n == "creative_director" or n.startswith("creative_director.") for n in sys.modules)


def test_local_dry_run_lists_localhost_tools(offline) -> None:
    result = runner.invoke(app, ["run", "--local", "--local-specialists", "--dry-run", "-f",
                                 str(REPO_ROOT / "data" / "briefs" / "ecoflow.md")])
    assert result.exit_code == 0, result.output
    for i, tool in enumerate(("brand_strategist", "copywriter", "designer", "critic", "project_manager")):
        assert re.search(rf"^  {tool}\s+http://localhost:{8081 + i}$", result.output, re.M), result.output
    assert "at most 2 rounds" in result.output
    assert _dry_run.DEFAULT_MODE_LABEL not in result.output
    assert not _director_imported()


def test_default_dry_run_without_engine_fails_naming_it(offline, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_ENGINE_ID", "")
    result = runner.invoke(app, ["run", "--dry-run", "--brief", "EcoFlow"])
    assert result.exit_code == 1
    assert re.search(r"^  FAIL  agent_engine.id", result.output, re.M), result.output
    assert not _director_imported()


def test_default_dry_run_labels_the_urls_as_local_configuration(offline, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENT_ENGINE_ID", "987")
    result = runner.invoke(app, ["run", "--dry-run", "--brief", "EcoFlow"])
    assert result.exit_code == 0, result.output
    assert _dry_run.DEFAULT_MODE_LABEL in result.output
    assert "https://critic_agent_url-uc.a.run.app" in result.output
    assert not _director_imported()


@pytest.mark.parametrize(("var", "value", "named"), [
    ("CRITIC_AGENT_URL", "https://critic-uc.a.run.app/.well-known/agent.json", "agent_urls.critic"),
    ("CLOUD_RUN_REGION", "global", "cloud_run.region"),
    ("GCS_IMAGES_BUCKET", "Bad_Bucket!", "gcs.images_bucket"),
    ("GEMINI_MODEL", "", "gemini.model"),
    (PORT_BASE_ENV, "80", "port_base"),
])
def test_a_bad_setting_fails_naming_it(offline, monkeypatch: pytest.MonkeyPatch, var, value, named) -> None:
    monkeypatch.setenv("AGENT_ENGINE_ID", "987")
    monkeypatch.setenv(var, value)
    report = _dry_run.dry_run_report(local=False, local_specialists=False)
    assert not report.ok
    assert [c.text for c in report.checks if not c.ok][0].startswith(named)


def test_tool_names_and_cap_match_the_director() -> None:
    agent_src = (REPO_ROOT / "agents" / "creative_director" / "agent.py").read_text()
    for tool in _dry_run.TOOL_NAMES.values():
        assert f'"{tool}",' in agent_src, tool
    guard_src = (REPO_ROOT / "agents" / "creative_director" / "revision_guard.py").read_text()
    assert f"MAX_REVISION_ROUNDS = {_dry_run.MAX_REVISION_ROUNDS}\n" in guard_src


# --------------------------------------------------------------------------- #
# 4.4 run_campaign.py
# --------------------------------------------------------------------------- #


@pytest.fixture
def script(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    config = tmp_path / "config.yaml"
    config.write_text("gcp:\n  project: cfg-proj\ncloud_run:\n  region: europe-west4\nagent_engine:\n  id: \"555\"\n")
    monkeypatch.setenv("CFOUNDRY_CONFIG", str(config))
    for name in (*ENGINE, "CFOUNDRY_USER_ID"):
        monkeypatch.delenv(name, raising=False)
    spec = importlib.util.spec_from_file_location("run_campaign", REPO_ROOT / "run_campaign.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # importing makes no call: everything is in main()
    module.engine = FakeEngine(monkeypatch)
    module.config = config
    return module


def test_script_addresses_the_engine_from_config_yaml(script, capsys) -> None:
    assert script.main(["A one-line brief"]) == 0
    assert script.engine.got == ["projects/cfg-proj/locations/europe-west4/reasoningEngines/555"]
    assert script.engine.turns == [("cfoundry-user", "ae-sess-1", "A one-line brief")]
    out = capsys.readouterr().out.splitlines()
    assert out[0] == "session: ae-sess-1" and out[-1] == "FINAL campaign"


def test_script_defaults_to_the_sample_brief(script) -> None:
    assert script.main([]) == 0
    sample = (REPO_ROOT / "data" / "briefs" / "ecoflow.md").read_text(encoding="utf-8")
    assert script.engine.turns[0][2] == sample


def test_script_without_engine_builds_no_client(script, capsys) -> None:
    script.config.write_text("gcp:\n  project: cfg-proj\ncloud_run:\n  region: europe-west4\n")
    assert script.main([]) == 1
    assert "agent_engine.id" in capsys.readouterr().err
    assert script.engine.clients == []


def test_remote_turn_skips_non_dict_events() -> None:
    class Engine:
        async def async_stream_query(self, **kwargs):
            yield "not an event"
            yield {"content": {"parts": [{"text": "ok"}]}}

    lines: list[str] = []
    asyncio.run(_remote.remote_turn(Engine(), "u", "s", "m", lines.append))
    assert lines == ["ok"]


def test_connect_keeps_the_client_alive(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression (m6-deploy run 1): a dropped vertexai.Client closes its session in __del__."""
    import gc

    closed: list[str] = []

    class Client:
        def __init__(self) -> None:
            self.agent_engines = type("E", (), {"get": lambda _self, name: object()})()

        def __del__(self) -> None:
            closed.append("closed")

    monkeypatch.setattr(_remote, "_make_client", lambda project, location: Client())
    monkeypatch.setattr(_remote, "_CLIENTS", [])
    engine = _remote.connect(ENGINE)
    gc.collect()
    assert engine is not None and closed == []
