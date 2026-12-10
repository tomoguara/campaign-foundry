import pytest
from typer.testing import CliRunner

from campaign_foundry.cli import app
import importlib
import importlib.util
import re

from campaign_foundry.cli._common import (
    AGENT_DIRS,
    DEPLOY_ROOT,
    PIPELINE_ORDER,
    PORT_BASE_ENV,
    URL_ENV,
    AGENTS_ROOT,
    DeployTarget,
    Specialist,
    agent_dir,
    local_port,
    local_url,
    resolve_agent_url,
)

runner = CliRunner()


@pytest.mark.parametrize(
    "args",
    [[], ["agent"], ["run", "--help"], ["deploy", "--help"]],
)
def test_help_renders(args: list[str]) -> None:
    result = runner.invoke(app, args)
    assert "Usage" in result.output


def test_no_command_is_a_stub() -> None:
    """m6-cli: every command is implemented; the stub helper is gone."""
    from campaign_foundry.cli import _common

    assert not hasattr(_common, "not_implemented")


def test_card_rejects_unknown_agent() -> None:
    result = runner.invoke(app, ["card", "director"])
    assert result.exit_code == 2


def test_every_cli_name_maps_to_existing_agent_dir() -> None:
    names = {s.value for s in Specialist} | {t.value for t in DeployTarget if t is not DeployTarget.all}
    assert names == set(AGENT_DIRS)
    for name in names:
        assert (agent_dir(name) / "agent.py").is_file(), name


def test_specialists_have_dockerfiles() -> None:
    for s in Specialist:
        assert (agent_dir(s) / "Dockerfile").is_file(), s


# --- Local ports and URL resolution (D2) ---


def test_default_ports_follow_pipeline_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(PORT_BASE_ENV, raising=False)
    assert [local_port(n) for n in PIPELINE_ORDER] == list(range(8081, 8087))
    assert set(PIPELINE_ORDER) == set(AGENT_DIRS)


def test_port_base_moves_whole_block(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(PORT_BASE_ENV, "9101")
    assert local_port("strategist") == 9101
    assert local_port("director") == 9106


@pytest.mark.parametrize("bad", ["abc", "80", "65535"])
def test_port_base_rejects_bad_values(monkeypatch: pytest.MonkeyPatch, bad: str) -> None:
    monkeypatch.setenv(PORT_BASE_ENV, bad)
    with pytest.raises(ValueError):
        local_port("strategist")


def test_local_url_has_no_card_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(PORT_BASE_ENV, raising=False)
    assert local_url("copy") == "http://localhost:8082"


def test_empty_env_var_falls_back_to_local(monkeypatch: pytest.MonkeyPatch) -> None:
    # .env.example ships the keys empty; load_dotenv() sets them to "".
    monkeypatch.delenv(PORT_BASE_ENV, raising=False)
    monkeypatch.setenv("CRITIC_AGENT_URL", "")
    assert resolve_agent_url("critic") == "http://localhost:8084"


def test_env_var_wins_unless_prefer_local(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(PORT_BASE_ENV, raising=False)
    monkeypatch.setenv("PM_AGENT_URL", "https://project-manager-abc.a.run.app/")
    assert resolve_agent_url("pm") == "https://project-manager-abc.a.run.app"
    assert resolve_agent_url("pm", prefer_local=True) == "http://localhost:8085"


def test_director_has_no_url_env() -> None:
    assert set(URL_ENV) == {s.value for s in Specialist}
    with pytest.raises(ValueError):
        resolve_agent_url("director")


def test_url_env_matches_deploy_mapping() -> None:
    spec = importlib.util.spec_from_file_location("env_utils", DEPLOY_ROOT / "env_utils.py")
    assert spec and spec.loader
    env_utils = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(env_utils)
    assert set(env_utils.get_agent_name_mapping().values()) == set(URL_ENV.values())


def test_strategist_code_default_matches_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(PORT_BASE_ENV, raising=False)
    src = (AGENTS_ROOT / "brand_strategist" / "agent.py").read_text()
    assert f'os.getenv("PORT", "{local_port("strategist")}")' in src


def test_env_example_does_not_set_port_or_host() -> None:
    # A shared PORT/HOST in .env would make every specialist bind the same address.
    text = (AGENTS_ROOT.parent / ".env.example").read_text()
    assert not re.search(r"^\s*(PORT|HOST|PUBLIC_PORT|PUBLIC_HOST)\s*=", text, re.MULTILINE)


# --- cfoundry run options (D3) ---


@pytest.mark.parametrize(
    "args",
    [
        ["run"],  # neither --brief nor --brief-file
        ["run", "--brief", "x", "--brief-file", "brief.txt"],  # both
        ["run", "--brief", "   "],  # empty
        ["run", "--brief-file", "does-not-exist.txt"],
        ["run", "--brief", "x", "--local-specialists"],  # requires --local
    ],
)
def test_run_rejects_bad_options(args: list[str]) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code == 2, result.output


def test_run_reads_brief_file(tmp_path) -> None:
    brief = tmp_path / "brief.txt"
    brief.write_text("- Product: EcoFlow\n- Platform: Instagram\n")
    result = runner.invoke(app, ["run", "--brief-file", str(brief), "--local", "--local-specialists", "--dry-run"])
    assert result.exit_code in (0, 1), result.output  # the dry-run report; checks depend on the environment
    assert "brief: 2 lines, 40 characters" in result.output


def test_run_reads_brief_from_stdin() -> None:
    result = runner.invoke(app, ["run", "--brief-file", "-", "--dry-run"], input="EcoFlow bottle\n")
    assert result.exit_code in (0, 1), result.output
    assert "brief: 1 lines, 14 characters" in result.output


# --- Brief template (D4) ---

BRIEF_OPENING = "Create a complete Instagram campaign for:"
BRIEF_FIELDS = ("Product", "Target Audience", "Platform", "Goal", "Brand Voice", "Budget", "Timeline")
SAMPLE_BRIEF = AGENTS_ROOT.parent / "data" / "briefs" / "ecoflow.md"


BORDERLINE_BRIEF = SAMPLE_BRIEF.parent / "borderline.md"


@pytest.mark.parametrize("path", [SAMPLE_BRIEF, BORDERLINE_BRIEF], ids=lambda p: p.name)
def test_sample_brief_follows_template(path) -> None:
    lines = path.read_text(encoding="utf-8").strip().splitlines()
    # The opening line makes the Director classify the request as a full campaign (all five agents).
    assert lines[0] == BRIEF_OPENING
    labels = [line.removeprefix("- ").split(":", 1)[0] for line in lines[1:]]
    assert tuple(labels[: len(BRIEF_FIELDS)]) == BRIEF_FIELDS
    assert all(line.startswith("- ") and line.split(":", 1)[1].strip() for line in lines[1:])


def test_borderline_brief_has_an_avoid_line() -> None:
    """m6-director design D9: the D4 template plus a non-empty `- Avoid:` line."""
    lines = BORDERLINE_BRIEF.read_text(encoding="utf-8").strip().splitlines()
    (avoid,) = [line for line in lines if line.startswith("- Avoid:")]
    assert avoid.removeprefix("- Avoid:").strip()
    assert lines.index(avoid) > len(BRIEF_FIELDS)  # an extra line after the seven fields


def test_run_campaign_uses_sample_brief_file() -> None:
    src = (AGENTS_ROOT.parent / "run_campaign.py").read_text()
    assert '"briefs" / "ecoflow.md"' in src
    assert BRIEF_OPENING not in src  # brief lives in one place only


# --- Settings loaded once at CLI entry (m2-brand-strategist design D7) ---


def test_cli_loads_config_before_commands(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text("port_base: 9101\n")
    monkeypatch.setenv("CFOUNDRY_CONFIG", str(config_file))
    monkeypatch.delenv(PORT_BASE_ENV, raising=False)
    result = runner.invoke(app, ["run", "--brief", "x", "--dry-run"])
    assert "port_base (CFOUNDRY_PORT_BASE) = 9101" in result.output, result.output
    assert local_port("strategist") == 9101  # CliRunner runs in-process: same os.environ
    assert local_port("pm") == 9105


def test_cli_shell_value_wins_over_config(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text("port_base: 9101\n")
    monkeypatch.setenv("CFOUNDRY_CONFIG", str(config_file))
    monkeypatch.setenv(PORT_BASE_ENV, "9201")
    runner.invoke(app, ["run", "--brief", "x", "--dry-run"])
    assert local_port("strategist") == 9201


@pytest.mark.parametrize("args", [["run", "--help"], ["agent", "strategist", "-q", "x"]])
def test_cli_bad_config_exits_2(tmp_path, monkeypatch: pytest.MonkeyPatch, args: list[str]) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text("gcp:\n  projekt: typo\n")
    monkeypatch.setenv("CFOUNDRY_CONFIG", str(config_file))
    result = runner.invoke(app, args)
    assert result.exit_code == 2
    lines = [line for line in result.output.splitlines() if line.strip()]
    assert len(lines) == 1 and lines[0].startswith("error:") and "gcp.projekt" in lines[0]


def test_bare_cfoundry_still_shows_help(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    config_file = tmp_path / "config.yaml"
    config_file.write_text("gcp:\n  projekt: typo\n")  # not even read: no command runs
    monkeypatch.setenv("CFOUNDRY_CONFIG", str(config_file))
    result = runner.invoke(app, [])
    assert "Usage" in result.output


# --- run --local (m6-director design D6, task 6.2): the Director module and runner are faked ---

from types import SimpleNamespace  # noqa: E402

run_mod = importlib.import_module("campaign_foundry.cli.run")  # the package exports the run() function under this name

DEPLOYED = {var: f"https://{name}-abc-uc.a.run.app" for name, var in URL_ENV.items()}


def _event(*parts, author="creative_director"):
    return SimpleNamespace(author=author, content=SimpleNamespace(parts=list(parts)))


def _text(text: str):
    return SimpleNamespace(text=text, function_call=None, function_response=None, thought=None)


def _call(name: str):
    return SimpleNamespace(text=None, function_call=SimpleNamespace(name=name, args={"request": "x"}),
                           function_response=None)


def _response(name: str):
    return SimpleNamespace(text=None, function_call=None,
                           function_response=SimpleNamespace(name=name, response={"result": "SECRET-RESULT"}))


class FakeLocalRun:
    """Stands in for the Director module and InMemoryRunner; records what the CLI did."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.env_at_import: dict[str, str | None] = {}
        self.turns: list[tuple[str, str, str]] = []
        self.sessions: list[str] = []
        self.fail: BaseException | None = None
        self.replies: list[str] = []
        self.tty = False
        self.prompts = 0
        monkeypatch.setattr(run_mod, "_import_director", self._import)
        monkeypatch.setattr(run_mod, "_make_runner", lambda app: self)
        monkeypatch.setattr(run_mod, "_stdin_is_tty", lambda: self.tty)
        monkeypatch.setattr(run_mod, "_read_reply", self._reply)
        self.app_name = "creative_director"
        self.session_service = SimpleNamespace(create_session=self._create_session)

    def _import(self):
        self.env_at_import = {var: __import__("os").environ.get(var) for var in URL_ENV.values()}
        return SimpleNamespace(root_app="the-app")

    async def _create_session(self, app_name: str, user_id: str):
        self.sessions.append(user_id)
        return SimpleNamespace(id="sess-123")

    def _reply(self) -> str:
        self.prompts += 1
        return self.replies.pop(0) if self.replies else ""

    async def run_async(self, user_id: str, session_id: str, new_message):
        self.turns.append((user_id, session_id, new_message.parts[0].text))
        if self.fail is not None:
            raise self.fail
        print("[logging_plugin] plugin noise")  # LoggingPlugin prints to stdout
        yield _event(_text("Starting brand_strategist..."))
        yield _event(_call("brand_strategist"))
        yield _event(_response("brand_strategist"), author="brand_strategist")
        yield _event(_text("FINAL campaign"))


@pytest.fixture
def local_run(monkeypatch: pytest.MonkeyPatch) -> FakeLocalRun:
    for var, url in DEPLOYED.items():
        monkeypatch.setenv(var, url)
    monkeypatch.delenv("CFOUNDRY_USER_ID", raising=False)
    monkeypatch.delenv("CFOUNDRY_DEBUG", raising=False)
    monkeypatch.delenv(PORT_BASE_ENV, raising=False)
    return FakeLocalRun(monkeypatch)


def test_local_uses_the_configured_urls(local_run: FakeLocalRun) -> None:
    result = runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    assert result.exit_code == 0, result.output
    assert local_run.env_at_import == DEPLOYED  # set before the Director was imported


def test_local_specialists_use_localhost(local_run: FakeLocalRun) -> None:
    result = runner.invoke(app, ["run", "--local", "--local-specialists", "--brief", "EcoFlow"])
    assert result.exit_code == 0, result.output
    assert local_run.env_at_import == {URL_ENV[n]: f"http://localhost:{8081 + i}" for i, n in enumerate(URL_ENV)}


def test_unset_url_falls_back_to_local(local_run: FakeLocalRun, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PM_AGENT_URL", "")
    runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    assert local_run.env_at_import["PM_AGENT_URL"] == "http://localhost:8085"
    assert local_run.env_at_import["CRITIC_AGENT_URL"] == DEPLOYED["CRITIC_AGENT_URL"]


def test_session_id_first_then_stream(local_run: FakeLocalRun) -> None:
    result = runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    lines = result.stdout.splitlines()
    assert lines[0] == "session: sess-123"
    assert lines[1:] == ["Starting brand_strategist...", "→ brand_strategist", "← brand_strategist", "FINAL campaign"]
    assert "SECRET-RESULT" not in result.output


def test_piped_brief_runs_one_turn_without_a_prompt(local_run: FakeLocalRun) -> None:
    result = runner.invoke(app, ["run", "--local", "-f", "-"], input="EcoFlow bottle\n")
    assert result.exit_code == 0, result.output
    assert local_run.prompts == 0 and len(local_run.turns) == 1
    assert local_run.turns[0][2] == "EcoFlow bottle"


def test_two_replies_then_blank_make_three_turns_in_one_session(local_run: FakeLocalRun) -> None:
    local_run.tty = True
    local_run.replies = ["retitle caption 2 to Morning Ritual", "thanks", ""]
    result = runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    assert result.exit_code == 0, result.output
    assert [t[2] for t in local_run.turns] == ["EcoFlow", "retitle caption 2 to Morning Ritual", "thanks"]
    assert {t[1] for t in local_run.turns} == {"sess-123"} and len(local_run.sessions) == 1
    assert local_run.prompts == 3


def test_user_id_defaults_and_comes_from_env(local_run: FakeLocalRun, monkeypatch: pytest.MonkeyPatch) -> None:
    runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    monkeypatch.setenv("CFOUNDRY_USER_ID", "ton")
    runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    assert local_run.sessions == ["cfoundry-user", "ton"]
    assert [t[0] for t in local_run.turns] == ["cfoundry-user", "ton"]


def test_run_failure_is_one_line_exit_1(local_run: FakeLocalRun) -> None:
    local_run.fail = RuntimeError("card unreachable: http://localhost:8081\nmore detail")
    result = runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    assert result.exit_code == 1
    assert "error: card unreachable: http://localhost:8081" in result.output
    assert "Traceback" not in result.output and "more detail" not in result.output


def test_debug_prints_the_traceback(local_run: FakeLocalRun, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    monkeypatch.setenv("CFOUNDRY_DEBUG", "1")
    local_run.fail = RuntimeError("boom")
    printed: list[str] = []
    monkeypatch.setattr(run_mod.traceback, "print_exc", lambda: printed.append("tb"))
    result = runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    assert result.exit_code == 1 and printed == ["tb"]


def test_missing_model_at_import_exits_1(local_run: FakeLocalRun, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_model():
        raise RuntimeError("no text model configured: set gemini.model in config.yaml (or export GEMINI_MODEL)")

    monkeypatch.setattr(run_mod, "_import_director", no_model)
    result = runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    assert result.exit_code == 1 and "gemini.model" in result.output


def test_ctrl_c_exits_130(local_run: FakeLocalRun) -> None:
    local_run.fail = KeyboardInterrupt()
    result = runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    assert result.exit_code == 130
    assert "interrupted" in result.output


def test_local_dry_run_runs_nothing(local_run: FakeLocalRun) -> None:
    result = runner.invoke(app, ["run", "--local", "--dry-run", "--brief", "EcoFlow"])
    assert "dry run: no model or network calls" in result.output
    assert local_run.turns == [] and local_run.env_at_import == {}


# --- cli/_stream.py on real ADK events (task 6.1) ---


def test_stream_prints_text_and_tool_markers_only() -> None:
    from google.adk.events import Event
    from google.genai import types

    from campaign_foundry.cli._stream import render_event

    events = [
        Event(author="user", content=types.Content(role="user", parts=[types.Part(text="the brief")])),
        Event(author="creative_director", content=types.Content(role="model", parts=[
            types.Part(text="Thinking privately", thought=True),
            types.Part(text="Starting research...\n"),
            types.Part(function_call=types.FunctionCall(name="brand_strategist", args={"request": "brief text"})),
        ])),
        Event(author="creative_director", content=types.Content(role="user", parts=[
            types.Part(function_response=types.FunctionResponse(name="brand_strategist", response={"result": "RAW-RESULT"})),
        ])),
        Event(author="creative_director", content=types.Content(role="model", parts=[types.Part(text="FINAL")])),
        Event(author="creative_director"),  # no content
    ]
    out: list[str] = []
    for event in events:
        render_event(event, out.append)
    assert out == ["Starting research...", "→ brand_strategist", "← brand_strategist", "FINAL"]
    joined = "\n".join(out)
    assert "RAW-RESULT" not in joined and "brief text" not in joined and "{" not in joined


def test_plugin_output_goes_to_stderr(local_run: FakeLocalRun) -> None:
    result = runner.invoke(app, ["run", "--local", "--brief", "EcoFlow"])
    assert result.exit_code == 0
    assert "plugin noise" not in result.stdout
    assert "plugin noise" in result.stderr
    assert result.stdout.splitlines()[0] == "session: sess-123"
