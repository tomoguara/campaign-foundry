"""Creative Director wiring: specialist registry, remote tools, compaction (m6-director D1, D2).

Offline: the Director is imported with fake URLs; RemoteA2aAgent reads its card lazily,
and the HTTP clients are patched to fail, so nothing leaves the machine.
"""

from __future__ import annotations

import ast
import logging
from pathlib import Path

import httpx
import pytest

from campaign_foundry import config as cfg
from campaign_foundry.cli._common import URL_ENV

AGENTS_ROOT = Path(__file__).resolve().parent.parent / "agents"
URL_VARS = ("STRATEGIST_AGENT_URL", "COPYWRITER_AGENT_URL", "DESIGNER_AGENT_URL", "CRITIC_AGENT_URL", "PM_AGENT_URL")
PIPELINE_TOOLS = ("brand_strategist", "copywriter", "designer", "critic", "project_manager")
FIVE_URLS = {var: f"http://localhost:{8081 + i}" for i, var in enumerate(URL_VARS)}


@pytest.fixture
def director(import_agent, monkeypatch: pytest.MonkeyPatch):
    """Return a loader: set exactly ``urls`` (others removed), then import the Director."""
    monkeypatch.setattr(cfg, "load_settings", lambda start=None: {})  # offline: no developer files

    def _fail(*args, **kwargs):
        raise AssertionError("the Director made a network call while being created")

    monkeypatch.setattr(httpx.Client, "send", _fail)
    monkeypatch.setattr(httpx.AsyncClient, "send", _fail)

    def _load(urls: dict[str, str]):
        for var in URL_VARS:
            monkeypatch.delenv(var, raising=False)
        for var, value in urls.items():
            monkeypatch.setenv(var, value)
        return import_agent("creative_director")

    return _load


def _tool_names(module) -> list[str]:
    return [tool.name for tool in module.root_agent.tools]


def _card_urls(module) -> dict[str, str]:
    return {tool.name: tool.agent._agent_card_source for tool in module.root_agent.tools if hasattr(tool, "agent")}


def test_five_urls_give_seven_tools_in_pipeline_order(director) -> None:
    module = director(FIVE_URLS)
    assert _tool_names(module) == ["display_image", "get_image_links", *PIPELINE_TOOLS]
    assert _card_urls(module) == {
        tool: f"http://localhost:{8081 + i}/.well-known/agent.json" for i, tool in enumerate(PIPELINE_TOOLS)
    }
    instruction = module.root_agent.instruction
    for tool in PIPELINE_TOOLS:
        assert f"- **{tool}**:" in instruction
    assert module.NO_SPECIALISTS_TEXT not in instruction


def test_trailing_slash_gives_no_double_slash(director) -> None:
    module = director({**FIVE_URLS, "CRITIC_AGENT_URL": "https://critic-abc-uc.a.run.app/"})
    card = _card_urls(module)["critic"]
    assert card == "https://critic-abc-uc.a.run.app/.well-known/agent.json"
    assert "//" not in card.split("://", 1)[1]


def test_two_urls_give_only_those_tools_and_lines(director) -> None:
    module = director({k: FIVE_URLS[k] for k in ("STRATEGIST_AGENT_URL", "COPYWRITER_AGENT_URL")})
    assert _tool_names(module) == ["display_image", "get_image_links", "brand_strategist", "copywriter"]
    instruction = module.root_agent.instruction
    assert "- **brand_strategist**:" in instruction and "- **copywriter**:" in instruction
    for tool in ("designer", "critic", "project_manager"):
        assert f"- **{tool}**:" not in instruction


def test_no_urls_say_no_specialists_configured(director) -> None:
    module = director({})
    assert _tool_names(module) == ["display_image", "get_image_links"]
    assert "No specialist agents configured" in module.root_agent.instruction


def test_empty_url_counts_as_unset(director) -> None:
    module = director({**FIVE_URLS, "DESIGNER_AGENT_URL": ""})
    assert "designer" not in _tool_names(module)


def test_one_warning_names_the_unset_url(director, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="ai_creative_studio.creative_director"):
        director({k: v for k, v in FIVE_URLS.items() if k != "PM_AGENT_URL"})
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and r.name.endswith("creative_director")]
    assert len(warnings) == 1
    assert "PM_AGENT_URL" in warnings[0].getMessage()
    assert "CRITIC_AGENT_URL" not in warnings[0].getMessage()


def test_no_warning_when_all_five_are_set(director, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="ai_creative_studio.creative_director"):
        director(FIVE_URLS)
    assert not [r for r in caplog.records if r.levelno == logging.WARNING and r.name.endswith("creative_director")]


def test_remote_tool_descriptions_are_the_specialists(director) -> None:
    module = director(FIVE_URLS)
    by_name = {spec.tool_name: spec.description for spec in module.SPECIALISTS}
    for tool in module.root_agent.tools[2:]:
        assert tool.agent.description == by_name[tool.name]


# --------------------------------------------------------------------------- #
# Drift: the table against each specialist's agent card and cfoundry's registry
# --------------------------------------------------------------------------- #

SPECIALIST_DIRS = {
    "brand_strategist": "brand_strategist",
    "copywriter": "copywriter",
    "designer": "designer",
    "critic": "critic",
    "project_manager": "project_manager",
}


def _card_description(folder: str) -> str:
    """Read the agent's card description from its source, without importing it."""
    tree = ast.parse((AGENTS_ROOT / folder / "agent.py").read_text(encoding="utf-8"))
    constants = {
        target.id: node.value
        for node in tree.body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "description":
            value = node.value
            if isinstance(value, ast.Name):  # the PM: description=DESCRIPTION
                value = constants[value.id]
            return ast.literal_eval(value)
    raise AssertionError(f"no description= in agents/{folder}/agent.py")


@pytest.mark.parametrize("tool_name", PIPELINE_TOOLS)
def test_description_matches_the_agent_card(tool_name: str, director) -> None:
    module = director({})
    (spec,) = [s for s in module.SPECIALISTS if s.tool_name == tool_name]
    assert spec.description == _card_description(SPECIALIST_DIRS[tool_name]), (
        f"{tool_name}: the Director's description differs from its agent card"
    )


def test_url_variables_match_cfoundry(director) -> None:
    module = director({})
    assert {spec.url_env for spec in module.SPECIALISTS} == set(URL_ENV.values())
    assert [spec.tool_name for spec in module.SPECIALISTS] == list(PIPELINE_TOOLS)


# --------------------------------------------------------------------------- #
# Compaction (design D2)
# --------------------------------------------------------------------------- #


def test_compaction_uses_the_configured_model(director, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3-flash-preview")
    module = director(FIVE_URLS)
    compaction = module.root_app.events_compaction_config
    assert compaction.compaction_interval == 3
    assert compaction.overlap_size == 1
    assert compaction.token_threshold is None
    assert compaction.summarizer._llm.model == "gemini-3-flash-preview"
    assert type(compaction.summarizer).__name__ == "DeliverableSummarizer"
    assert compaction.summarizer._prompt_template == module.COMPACTION_PROMPT
    assert module.root_agent.model == "gemini-3-flash-preview"
    assert [type(p).__name__ for p in module.root_app.plugins] == ["LoggingPlugin"]


def test_compaction_prompt_keeps_the_latest_deliverables_verbatim(director) -> None:
    """Task 8.4: the default summary kept only the caption titles, so a later turn had nothing to revise."""
    import re

    prompt = director({}).COMPACTION_PROMPT
    assert re.findall(r"{[^}]*}", prompt) == ["{conversation_history}"]
    prompt.format(conversation_history="x")  # ADK formats it
    for phrase in ("VERBATIM, character for character", "LATEST version",
                   "**Caption N: Title (Register)**", "Concept name, Prompt, Generated (the gs:// URI",
                   "OVERALL ASSESSMENT block", "Notion Status line", "Generated Images header"):
        assert phrase in prompt, phrase


def test_summarizer_reads_specialist_replies(director) -> None:
    from google.adk.events import Event
    from google.genai import types

    module = director({})
    summarizer = module.root_app.events_compaction_config.summarizer
    events = [
        Event(author="user", content=types.Content(role="user", parts=[types.Part(text="the brief")])),
        Event(author="creative_director", content=types.Content(role="model", parts=[
            types.Part(text="private", thought=True),
            types.Part(function_call=types.FunctionCall(name="designer", args={"request": "x"})),
        ])),
        Event(author="creative_director", content=types.Content(role="user", parts=[
            types.Part(function_response=types.FunctionResponse(
                name="designer", response={"result": "Generated: gs://b/campaign-images/caption-1-x-1234abcd.png"})),
        ])),
    ]
    text = summarizer._format_events_for_prompt(events)
    assert text.splitlines() == [
        "user: the brief",
        "creative_director called designer",
        "designer returned: Generated: gs://b/campaign-images/caption-1-x-1234abcd.png",
    ]


def test_no_todo_placeholders_left() -> None:
    text = (AGENTS_ROOT / "creative_director" / "agent.py").read_text(encoding="utf-8")
    assert "TODO 2" not in text and "TODO 3" not in text


# --------------------------------------------------------------------------- #
# get_image_links: link lifetime (design D4, task 4.2). Signer and blob are faked.
# --------------------------------------------------------------------------- #

URI = "gs://proj-1-campaign-images/campaign-images/caption-1-morning-ritual-0123abcd.png"


class _FakeBlob:
    def __init__(self, calls: list[dict], bucket: str, path: str) -> None:
        self._calls, self._bucket, self._path = calls, bucket, path

    def generate_signed_url(self, **kwargs) -> str:
        self._calls.append(kwargs)
        return f"https://storage.googleapis.com/{self._bucket}/{self._path}?X-Goog-Signature=fake"


@pytest.fixture
def links_tool(monkeypatch: pytest.MonkeyPatch):
    """Import the tool with GCS, ADC and the IAM signer faked; return (module, signed-url calls)."""
    import sys
    from types import SimpleNamespace

    import google.auth
    import google.auth.iam
    import google.oauth2.service_account
    from google.cloud import storage

    calls: list[dict] = []

    class _Client:
        def __init__(self, project=None) -> None:
            pass

        def bucket(self, name: str):
            return SimpleNamespace(blob=lambda path: _FakeBlob(calls, name, path))

    creds = SimpleNamespace(refresh=lambda request: None)
    monkeypatch.setattr(storage, "Client", _Client)
    monkeypatch.setattr(google.auth, "default", lambda: (creds, "proj-1"))
    monkeypatch.setattr(google.auth.iam, "Signer", lambda **kw: object())
    monkeypatch.setattr(google.oauth2.service_account, "Credentials", lambda **kw: object())
    monkeypatch.setenv("SIGNING_SERVICE_ACCOUNT", "signer@proj-1.iam.gserviceaccount.com")
    monkeypatch.delenv("IMAGE_LINK_EXPIRY_HOURS", raising=False)
    monkeypatch.syspath_prepend(str(AGENTS_ROOT / "creative_director"))
    sys.modules.pop("get_image_links_tool", None)
    import get_image_links_tool

    yield get_image_links_tool, calls
    sys.modules.pop("get_image_links_tool", None)


def test_links_default_to_24_hours(links_tool) -> None:
    from datetime import timedelta

    tool, calls = links_tool
    result = tool.get_image_links([URI])
    assert result["status"] == "success" and result["signed"] is True
    assert result["expires_in_hours"] == 24
    assert calls[0]["expiration"] == timedelta(hours=24)
    assert result["links"] == [{"concept": "caption-1-morning-ritual", "url": result["links"][0]["url"]}]


def test_links_use_the_configured_lifetime(links_tool, monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import timedelta

    tool, calls = links_tool
    monkeypatch.setenv("IMAGE_LINK_EXPIRY_HOURS", "48")
    result = tool.get_image_links([URI])
    assert result["expires_in_hours"] == 48
    assert calls[0]["expiration"] == timedelta(hours=48)


@pytest.mark.parametrize("value", ["0", "169", "200", "abc", "2.5", "-3"])
def test_out_of_range_lifetime_is_an_error(value: str, links_tool, monkeypatch: pytest.MonkeyPatch) -> None:
    tool, calls = links_tool
    monkeypatch.setenv("IMAGE_LINK_EXPIRY_HOURS", value)
    result = tool.get_image_links([URI])
    assert result["status"] == "error"
    assert "image_links.expiry_hours" in result["error"] and "1 to 168" in result["error"]
    assert calls == []


def test_unsigned_links_have_no_lifetime(links_tool, monkeypatch: pytest.MonkeyPatch) -> None:
    tool, calls = links_tool
    monkeypatch.delenv("SIGNING_SERVICE_ACCOUNT")
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT_NUMBER", raising=False)  # no default account either
    result = tool.get_image_links([URI])
    assert result["status"] == "success" and result["signed"] is False
    assert "expires_in_hours" not in result
    assert result["note"] == "links are not signed: run cfoundry setup signing"
    assert result["links"][0]["url"] == "https://storage.googleapis.com/" + URI[len("gs://"):]
    assert calls == []


# m6-cli task 4.1 (design D9, owner D23): the default signing account and the unsigned fallback


@pytest.fixture
def signer_spy(links_tool, monkeypatch: pytest.MonkeyPatch):
    """Record which service account the IAM signer is built for."""
    import google.auth.iam

    accounts: list[str] = []

    def signer(**kw):
        accounts.append(kw["service_account_email"])
        return object()

    monkeypatch.setattr(google.auth.iam, "Signer", signer)
    return accounts


def test_default_compute_account_when_none_configured(links_tool, signer_spy, monkeypatch: pytest.MonkeyPatch) -> None:
    tool, _ = links_tool
    monkeypatch.delenv("SIGNING_SERVICE_ACCOUNT")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT_NUMBER", "123456")
    result = tool.get_image_links([URI])
    assert result["signed"] is True and result["expires_in_hours"] == 24
    assert signer_spy == ["123456-compute@developer.gserviceaccount.com"]


def test_configured_account_wins(links_tool, signer_spy, monkeypatch: pytest.MonkeyPatch) -> None:
    tool, _ = links_tool
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT_NUMBER", "123456")
    tool.get_image_links([URI])
    assert signer_spy == ["signer@proj-1.iam.gserviceaccount.com"]


def test_signing_error_gives_unsigned_links_not_an_error(links_tool, monkeypatch: pytest.MonkeyPatch) -> None:
    tool, _ = links_tool

    def refused(self, **kwargs):
        raise PermissionError("403 iam.serviceAccounts.signBlob denied\nmore detail")

    monkeypatch.setattr(_FakeBlob, "generate_signed_url", refused)
    result = tool.get_image_links([URI])
    assert result["status"] == "success" and result["signed"] is False
    assert result["note"] == "links are not signed: run cfoundry setup signing"
    assert "expires_in_hours" not in result
    assert result["links"] == [{"concept": "caption-1-morning-ritual",
                                "url": "https://storage.googleapis.com/" + URI[len("gs://"):]}]
