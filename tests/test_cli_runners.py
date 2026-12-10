"""m6-cli: the shared runner helpers (design D1) and the `cfoundry agent` runners (D2, D3, D10)."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
import typer

from campaign_foundry.cli import _runner

# --------------------------------------------------------------------------- #
# Fakes: an InMemoryRunner stand-in that replays canned events
# --------------------------------------------------------------------------- #


def text_part(text: str, thought: bool = False) -> Any:
    return SimpleNamespace(text=text, thought=thought, function_call=None, function_response=None)


def call_part(name: str) -> Any:
    return SimpleNamespace(text=None, function_call=SimpleNamespace(name=name), function_response=None)


def response_part(name: str, response: dict) -> Any:
    return SimpleNamespace(text=None, function_call=None, function_response=SimpleNamespace(name=name, response=response))


def event(*parts: Any, final: bool = False, author: str = "agent") -> Any:
    return SimpleNamespace(author=author, content=SimpleNamespace(parts=list(parts)), is_final_response=lambda: final)


class FakeArtifacts:
    def __init__(self, artifacts: dict[str, Any]) -> None:
        self.artifacts = artifacts

    async def list_artifact_keys(self, **_: Any) -> list[str]:
        return list(self.artifacts)

    async def load_artifact(self, *, filename: str, **_: Any) -> Any:
        return self.artifacts[filename]


class FakeRunner:
    """Replays `events`; records the message it was sent."""

    def __init__(self, events: list[Any], artifacts: dict[str, Any] | None = None, raises: BaseException | None = None):
        self.events = events
        self.raises = raises
        self.app_name = "fake"
        self.sent: list[str] = []
        self.artifact_service = FakeArtifacts(artifacts or {})
        self.session_service = SimpleNamespace(create_session=self._create)

    async def _create(self, **_: Any) -> Any:
        return SimpleNamespace(id="session-1")

    async def run_async(self, *, new_message: Any, **_: Any):
        self.sent.append(new_message.parts[0].text)
        if self.raises is not None:
            raise self.raises
        for item in self.events:
            yield item


@pytest.fixture
def fake_runner(monkeypatch: pytest.MonkeyPatch):
    """Install a FakeRunner; returns a setter taking the events (and artifacts)."""
    holder: dict[str, FakeRunner] = {}

    def install(events: list[Any], artifacts: dict[str, Any] | None = None, raises: BaseException | None = None) -> FakeRunner:
        holder["runner"] = FakeRunner(events, artifacts, raises)
        monkeypatch.setattr(_runner, "make_runner", lambda agent, app_name: holder["runner"])
        return holder["runner"]

    return install


AGENT = SimpleNamespace(model="gemini-test")

# --------------------------------------------------------------------------- #
# 1.1 The shared helpers
# --------------------------------------------------------------------------- #


def test_turn_returns_the_final_reply_only(fake_runner) -> None:
    fake_runner([
        event(text_part("thinking", thought=True)),
        event(call_part("search")),
        event(response_part("search", {"status": "success"})),
        event(text_part("partial draft")),
        event(text_part("final reply"), final=True),
    ])
    result = asyncio.run(_runner.agent_turn(AGENT, "hi", app_name="t"))
    assert result.text == "final reply"
    assert [c.name for c in result.tool_calls] == ["search"]
    assert result.tool_calls[0].response == {"status": "success"}


def test_diagnostics_only_with_verbose(fake_runner, capsys: pytest.CaptureFixture[str]) -> None:
    events = [event(call_part("search")), event(response_part("search", {"status": "success"})),
              event(text_part("done"), final=True)]
    fake_runner(events)
    asyncio.run(_runner.agent_turn(AGENT, "hi", app_name="t"))
    quiet = capsys.readouterr()
    assert quiet.out == "" and quiet.err == ""
    fake_runner(events)
    asyncio.run(_runner.agent_turn(AGENT, "hi", app_name="t", verbose=True))
    loud = capsys.readouterr()
    assert loud.out == ""
    assert "model: gemini-test" in loud.err and "session: session-1" in loud.err
    assert "tool search: success" in loud.err


def test_parallel_calls_of_one_tool_are_timed_each(fake_runner, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([10.0, 11.0, 12.0, 15.0, 16.0, 17.0])  # three starts, then three answers
    monkeypatch.setattr(_runner, "_now", lambda: next(clock))
    fake_runner([
        event(call_part("generate_image"), call_part("generate_image"), call_part("generate_image")),
        event(response_part("generate_image", {"n": 1}), response_part("generate_image", {"n": 2}),
              response_part("generate_image", {"n": 3})),
        event(text_part("done"), final=True),
    ])
    result = asyncio.run(_runner.agent_turn(AGENT, "hi", app_name="t"))
    assert [(c.response, c.seconds) for c in result.tool_calls] == [({"n": 1}, 5.0), ({"n": 2}, 5.0), ({"n": 3}, 5.0)]


def test_artifacts_returned_when_asked(fake_runner) -> None:
    fake_runner([event(text_part("ok"), final=True)], artifacts={"a.png": "PART"})
    result = asyncio.run(_runner.agent_turn(AGENT, "hi", app_name="t", with_artifacts=True))
    assert result.artifacts == {"a.png": "PART"}


def test_interrupt_exits_130_without_traceback(capsys: pytest.CaptureFixture[str]) -> None:
    async def boom() -> None:
        raise KeyboardInterrupt

    code, _ = _runner.run_guarded(boom, "interrupted: stopped")
    err = capsys.readouterr().err
    assert code == 130
    assert "interrupted: stopped" in err and "Traceback" not in err


def test_error_is_one_line(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(_runner.DEBUG_ENV, raising=False)

    async def boom() -> None:
        raise RuntimeError("model said no\nsecond line")

    code, _ = _runner.run_guarded(boom, "x")
    err = capsys.readouterr().err
    assert code == 1
    assert err.strip() == "error: model said no"


def test_read_brief_rules(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(typer.BadParameter):
        _runner.read_brief("a", "b")
    with pytest.raises(typer.BadParameter):
        _runner.read_brief(None, None)
    with pytest.raises(typer.BadParameter):
        _runner.read_brief("   ", None)
    path = tmp_path / "brief.md"
    path.write_text("  the brief  \n")
    assert _runner.read_brief(None, str(path)) == "the brief"
    monkeypatch.setattr("sys.stdin", SimpleNamespace(read=lambda: "from stdin\n"))
    assert _runner.read_brief(None, "-") == "from stdin"


# --------------------------------------------------------------------------- #
# 5.1 Requests in the shapes the Director sends (design D2)
# --------------------------------------------------------------------------- #

import re  # noqa: E402
from pathlib import Path  # noqa: E402

from campaign_foundry.cli import _requests  # noqa: E402
from campaign_foundry.plan import review_approved  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures"
BUCKET = "proj-1-campaign-images"


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8").replace("{bucket}", BUCKET)


BRIEF = (REPO / "data" / "briefs" / "ecoflow.md").read_text(encoding="utf-8").strip()
CAPTIONS = fixture("ecoflow-captions.md")
DESIGN = fixture("ecoflow-design.md")
RESEARCH = fixture("ecoflow-research.md")
VERDICT = fixture("verdicts/strong.md")


def test_critic_request_matches_the_critic_live_tests() -> None:
    from test_critic import campaign_request

    built = _requests.critic_request(BRIEF, CAPTIONS, DESIGN, RESEARCH)
    assert built == campaign_request(BUCKET, CAPTIONS, DESIGN)


def test_critic_request_lists_captions_without_an_image() -> None:
    failed = re.sub(r"(- Generated: )gs://\S+(fixture-strong-2\S+)", r"\1ERROR: 429 quota", DESIGN)
    built = _requests.critic_request(BRIEF, CAPTIONS, failed, RESEARCH)
    assert built.rstrip().endswith("Captions without an image: 2")


def test_critic_standalone_has_no_missing_image_line() -> None:
    built = _requests.critic_request(BRIEF, CAPTIONS, None, None)
    assert "Captions without an image" not in built and "gs://" not in built
    assert "KEY STRATEGIC INSIGHTS" not in built


def test_design_request_matches_the_designer_live_test() -> None:
    insights = RESEARCH[RESEARCH.index("**Key Strategic Insights:**"):].strip()
    expected = f"{BRIEF}\n\nINSTAGRAM CAPTIONS:\n\n{CAPTIONS.strip()}\n\nKEY STRATEGIC INSIGHTS:\n\n{insights}\n"
    built = _requests.design_request(BRIEF, CAPTIONS, RESEARCH)
    assert built == expected
    assert "**Audience Insights:**" not in built  # only the insights are passed on


def test_copy_request_forms() -> None:
    assert _requests.copy_request(BRIEF, None) == BRIEF + "\n"
    with_research = _requests.copy_request(BRIEF, RESEARCH)
    assert with_research.startswith(BRIEF) and "MARKET RESEARCH:" in with_research
    assert "**Audience Insights:**" in with_research


def test_pm_request_follows_the_pm_request_shape() -> None:
    built = _requests.pm_request(BRIEF, CAPTIONS, DESIGN, VERDICT)
    labels = [line for line in built.splitlines() if line in (
        "CAMPAIGN BRIEF:", "INSTAGRAM CAPTIONS:", "VISUAL CONCEPTS:", "REVIEW:",
        "Generated Images (links are not signed):")]
    assert labels == ["CAMPAIGN BRIEF:", "INSTAGRAM CAPTIONS:", "VISUAL CONCEPTS:", "REVIEW:",
                      "Generated Images (links are not signed):"]
    assert review_approved(built) is True
    concepts = re.findall(r"^- Caption (\d) - (\S+) - (.+)$", built, re.M)
    assert [c[:2] for c in concepts] == [("1", "caption-1-readiness-ecosystem"),
                                        ("2", "caption-2-cognitive-performance"),
                                        ("3", "caption-3-deskscape-utility")]
    links = re.findall(r"^- (caption-\S+): (https://storage\.googleapis\.com/\S+) - (gs://\S+)$", built, re.M)
    assert len(links) == 3
    for _, https, gs in links:
        assert https == "https://storage.googleapis.com/" + gs[len("gs://"):]
    assert "X-Goog-Signature" not in built  # signing stays the Director's


def test_pm_sync_request() -> None:
    built = _requests.pm_sync_request(BRIEF, "**Project Timeline:**\n- x")
    assert built.startswith("CAMPAIGN BRIEF:") and "\nEXISTING PLAN:\n\n**Project Timeline:**" in built


def test_design_blocks_parse_the_fixture() -> None:
    blocks = _requests.design_blocks(DESIGN)
    assert [b.caption for b in blocks] == [1, 2, 3]
    assert blocks[0].concept == "caption-1-readiness-ecosystem"
    assert blocks[0].gcs_uri == f"gs://{BUCKET}/campaign-images/fixture-strong-1-readiness-ecosystem.png"
    assert blocks[0].size == (928, 1152)


# --------------------------------------------------------------------------- #
# 5.2-5.5 The runners, with a stub agent module and the fake runner
# --------------------------------------------------------------------------- #

import os  # noqa: E402
import sys  # noqa: E402

from typer.testing import CliRunner  # noqa: E402

from campaign_foundry.cli import agent as agent_cli  # noqa: E402
from campaign_foundry.cli import app  # noqa: E402

cli = CliRunner()
STRATEGIST_LABELS = ("**Audience Insights:**", "**Competitive Analysis:**", "**Trending Topics:**",
                     "**Key Strategic Insights:**")


@pytest.fixture
def stub_agent(monkeypatch: pytest.MonkeyPatch, fake_runner):
    """Replace the agent import; `install(reply, tool_events=(), artifacts=None)` sets what it returns.

    `seen` records each import with the environment the agent would have seen.
    """
    seen: list[dict] = []

    def load(package: str):
        seen.append({"package": package, "env": dict(os.environ)})
        return SimpleNamespace(root_agent=AGENT, SECTION_LABELS=STRATEGIST_LABELS)

    monkeypatch.setattr(agent_cli, "load_agent", load)

    def install(reply: str, tool_events: tuple = (), artifacts: dict | None = None) -> FakeRunner:
        return fake_runner([*tool_events, event(text_part(reply), final=True)], artifacts)

    install.seen = seen  # type: ignore[attr-defined]
    return install


def test_strategist_prints_the_reply_unadorned(stub_agent) -> None:
    research = "\n\n".join(f"{label}\n- point" for label in STRATEGIST_LABELS)
    fake = stub_agent(research)
    result = cli.invoke(app, ["agent", "strategist", "-q", "EcoFlow bottle"])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == research
    assert fake.sent == ["EcoFlow bottle"]


def test_strategist_missing_label_warns(stub_agent) -> None:
    stub_agent("**Audience Insights:**\n- point")
    result = cli.invoke(app, ["agent", "strategist", "-b", "brief"])
    assert result.exit_code == 0
    assert "warning: missing section **Key Strategic Insights:**" in result.stderr


def test_copy_two_captions_warn_and_exit_0(stub_agent) -> None:
    two = "\n\n".join(CAPTIONS.split("**Caption 3")[0:1])
    stub_agent(two)
    result = cli.invoke(app, ["agent", "copy", "-b", "brief"])
    assert result.exit_code == 0
    assert "warning:" in result.stderr


def test_copy_sends_brief_and_research(stub_agent, tmp_path: Path) -> None:
    fake = stub_agent(CAPTIONS)
    research = tmp_path / "research.md"
    research.write_text(RESEARCH)
    result = cli.invoke(app, ["agent", "copy", "-b", "the brief", "-r", str(research)])
    assert result.exit_code == 0, result.output
    assert fake.sent == [_requests.copy_request("the brief", RESEARCH.strip())]


@pytest.mark.parametrize("args", [
    ["agent", "copy", "-b", "x", "-f", "brief.md"],
    ["agent", "strategist", "-b", "x", "-q", "y"],
    ["agent", "critic"],
    ["agent", "pm", "-b", "x", "--plan", "plan.md", "--no-notion"],
    ["agent", "copy", "-b", "x", "-r", "missing.md"],
], ids=lambda a: " ".join(a[1:]))
def test_usage_errors_create_no_runner(args: list[str], stub_agent, tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "brief.md").write_text("brief")
    (tmp_path / "plan.md").write_text("plan")
    monkeypatch.setattr(_runner, "make_runner", lambda *a: pytest.fail("runner created"))
    result = cli.invoke(app, args)
    assert result.exit_code == 2, result.output
    assert stub_agent.seen == []


def test_brief_from_stdin(stub_agent) -> None:
    fake = stub_agent("reply")
    result = cli.invoke(app, ["agent", "strategist", "-f", "-"], input="brief from stdin\n")
    assert result.exit_code == 0, result.output
    assert fake.sent == ["brief from stdin"]


# --- design (5.3) ---


def generate_events(*sizes: tuple[str, int, int] | None) -> tuple:
    """generate_image call/response pairs: (concept, width, height) for a success, None for an error."""
    events = []
    for size in sizes:
        events.append(event(call_part("generate_image")))
        response = ({"status": "error", "error": "quota"} if size is None else
                    {"status": "success", "concept_name": size[0], "width": size[1], "height": size[2],
                     "gcs_uri": f"gs://{BUCKET}/campaign-images/{size[0]}.png"})
        events.append(event(response_part("generate_image", response)))
    return tuple(events)


@pytest.fixture
def bucket_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GCS_IMAGES_BUCKET", BUCKET)


def test_design_download_saves_the_images(stub_agent, bucket_env, tmp_path: Path) -> None:
    sizes = [("caption-1-readiness-ecosystem", 928, 1152), ("caption-2-cognitive-performance", 928, 1152),
             ("caption-3-deskscape-utility", 928, 1152)]
    parts = {f"{name}.png": SimpleNamespace(inline_data=SimpleNamespace(data=b"PNG" + name.encode()))
             for name, _, _ in sizes}
    stub_agent(DESIGN, generate_events(*sizes), parts)
    out = tmp_path / "out"
    result = cli.invoke(app, ["agent", "design", "-b", "brief", "--download", str(out)])
    assert result.exit_code == 0, result.output
    assert sorted(p.name for p in out.iterdir()) == sorted(parts)
    assert (out / "caption-1-readiness-ecosystem.png").read_bytes() == b"PNGcaption-1-readiness-ecosystem"
    assert result.stdout.count("- Generated: gs://") == 3


def test_design_format_mismatch_warns(stub_agent, bucket_env) -> None:
    stub_agent(DESIGN, generate_events(("caption-1-readiness-ecosystem", 1024, 1024)))
    result = cli.invoke(app, ["agent", "design", "-b", "brief"])
    assert result.exit_code == 0
    assert "Caption 1: Format says 928x1152, the image is 1024x1024" in result.stderr


def test_design_no_image_exits_1(stub_agent, bucket_env) -> None:
    failed = re.sub(r"- Generated: gs://\S+", "- Generated: ERROR: quota", DESIGN)
    stub_agent(failed, generate_events(None, None, None))
    result = cli.invoke(app, ["agent", "design", "-b", "brief"])
    assert result.exit_code == 1
    assert "Generated: ERROR" in result.stderr


def test_design_image_backend_is_set_before_the_import(stub_agent, bucket_env, monkeypatch) -> None:
    monkeypatch.setenv("IMAGE_BACKEND", "gemini")
    stub_agent(DESIGN, generate_events(("caption-1-readiness-ecosystem", 928, 1152)))
    result = cli.invoke(app, ["agent", "design", "-b", "brief", "--image-backend", "placeholder"])
    assert result.exit_code == 0, result.output
    assert stub_agent.seen[0]["env"]["IMAGE_BACKEND"] == "placeholder"


def test_design_empty_bucket_is_a_usage_error(stub_agent, monkeypatch) -> None:
    monkeypatch.delenv("GCS_IMAGES_BUCKET", raising=False)
    result = cli.invoke(app, ["agent", "design", "-b", "brief"])
    assert result.exit_code == 2
    assert stub_agent.seen == []


# --- critic and pm (5.4) ---


@pytest.mark.parametrize("reply,code", [
    (fixture("verdicts/strong.md"), 0),
    (fixture("verdicts/weak.md"), 3),
    ("I think it is fine.", 1),
], ids=["approved", "not-approved", "unreadable"])
def test_critic_exit_codes(reply: str, code: int, stub_agent) -> None:
    stub_agent(reply)
    result = cli.invoke(app, ["agent", "critic", "-b", "brief"])
    assert result.exit_code == code, result.output
    if code != 1:
        assert result.stdout.strip() == reply.strip()


def test_critic_sends_the_full_review(stub_agent, tmp_path: Path) -> None:
    fake = stub_agent(fixture("verdicts/strong.md"))
    files = {"c.md": CAPTIONS, "d.md": DESIGN, "r.md": RESEARCH}
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    result = cli.invoke(app, ["agent", "critic", "-b", BRIEF, "-c", str(tmp_path / "c.md"),
                              "-d", str(tmp_path / "d.md"), "-r", str(tmp_path / "r.md")])
    assert result.exit_code == 0, result.output
    assert fake.sent == [_requests.critic_request(BRIEF, CAPTIONS.strip(), DESIGN.strip(), RESEARCH.strip())]


@pytest.mark.parametrize("problems,code", [([], 0), (["Timeline: Strategy ends after Creation starts"], 1)])
def test_pm_exit_codes(problems: list[str], code: int, stub_agent, monkeypatch) -> None:
    stub_agent("**Project Timeline:**\n- the plan")
    monkeypatch.setattr(agent_cli, "plan_problems", lambda *a, **k: problems)
    result = cli.invoke(app, ["agent", "pm", "-b", "brief"])
    assert result.exit_code == code
    assert "**Project Timeline:**" in result.stdout  # printed either way
    for problem in problems:
        assert problem in result.stderr


def test_pm_no_notion_hides_the_notion_settings(stub_agent, monkeypatch) -> None:
    for key in agent_cli.NOTION_KEYS:
        monkeypatch.setenv(key, "set-" + key)
    stub_agent("plan")
    monkeypatch.setattr(agent_cli, "plan_problems", lambda *a, **k: [])
    result = cli.invoke(app, ["agent", "pm", "-b", "brief", "--no-notion"])
    assert result.exit_code == 0, result.output
    env = stub_agent.seen[0]["env"]
    assert not any(env.get(key) for key in agent_cli.NOTION_KEYS)


def test_pm_no_notion_survives_the_agents_own_settings_load(stub_agent, monkeypatch, tmp_path: Path) -> None:
    """Live 7.2 regression: the PM agent loads .env at import, which put the removed Notion keys back."""
    from campaign_foundry import config as cfg

    (tmp_path / ".env").write_text("".join(f"{key}=from-dotenv\n" for key in agent_cli.NOTION_KEYS))
    monkeypatch.chdir(tmp_path)
    for key in agent_cli.NOTION_KEYS:
        monkeypatch.delenv(key, raising=False)
    seen: list[dict] = []

    def load_like_the_agent(package: str):
        cfg.load_settings(tmp_path)  # what agents/project_manager/agent.py does at import
        seen.append(dict(os.environ))
        return SimpleNamespace(root_agent=AGENT)

    monkeypatch.setattr(agent_cli, "load_agent", load_like_the_agent)
    stub_agent("plan")
    monkeypatch.setattr(agent_cli, "plan_problems", lambda *a, **k: [])
    result = cli.invoke(app, ["agent", "pm", "-b", "brief", "--no-notion"])
    assert result.exit_code == 0, result.output
    assert not any(seen[0].get(key) for key in agent_cli.NOTION_KEYS)


def test_pm_plan_is_a_sync_request(stub_agent, monkeypatch, tmp_path: Path) -> None:
    fake = stub_agent("the plan")
    calls = []
    monkeypatch.setattr(agent_cli, "plan_problems", lambda text, **k: calls.append(k) or [])
    (tmp_path / "plan.md").write_text("the plan\n")
    result = cli.invoke(app, ["agent", "pm", "-b", "brief", "--plan", str(tmp_path / "plan.md")])
    assert result.exit_code == 0, result.output
    assert fake.sent == [_requests.pm_sync_request("brief", "the plan")]
    assert calls[0]["existing"] == "the plan"


# --- director (5.5): the real module, with every socket refused ---


@pytest.fixture
def unload_agents():
    yield
    root = str(REPO / "agents")
    for name in list(sys.modules):
        origin = getattr(sys.modules[name], "__file__", None) or ""
        if origin.startswith(root):
            del sys.modules[name]


def test_director_inspection_is_offline(monkeypatch, unload_agents) -> None:
    import socket

    from campaign_foundry.cli._common import URL_ENV

    def refuse(*args, **kwargs):
        raise AssertionError("network call")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setenv("GEMINI_MODEL", "test-text-model")
    for name, env in URL_ENV.items():
        monkeypatch.setenv(env, f"https://{name}.example.run.app")
    monkeypatch.delenv("CRITIC_AGENT_URL")
    result = cli.invoke(app, ["agent", "director"])
    assert result.exit_code == 0, result.output
    assert "model: test-text-model" in result.stdout
    listed = [line for line in result.stdout.splitlines() if line.startswith("  ") and ": https://" in line]
    assert len(listed) == 4
    assert "unset: CRITIC_AGENT_URL (no critic tool)" in result.stdout


# --- 1.3 extended to every runner: no secret in stdout or stderr, even with --verbose ---


@pytest.mark.parametrize("args,reply", [
    (["agent", "strategist", "-b", "brief", "--verbose"], "research"),
    (["agent", "copy", "-b", "brief", "--verbose"], CAPTIONS),
    (["agent", "design", "-b", "brief", "--verbose"], DESIGN),
    (["agent", "critic", "-b", "brief", "--verbose"], fixture("verdicts/strong.md")),
    (["agent", "pm", "-b", "brief", "--verbose"], "plan"),
], ids=lambda v: v[1] if isinstance(v, list) else "")
def test_runners_print_no_secret(args: list[str], reply: str, stub_agent, bucket_env, monkeypatch) -> None:
    from test_cli_infra import SENTINELS, assert_no_sentinel

    for name, value in SENTINELS.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(agent_cli, "plan_problems", lambda *a, **k: [])
    stub_agent(reply, generate_events(("caption-1-readiness-ecosystem", 928, 1152)))
    result = cli.invoke(app, args)
    assert result.exit_code in (0, 1, 3), result.output
    assert_no_sentinel(result.stdout + result.stderr)
