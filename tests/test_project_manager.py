"""Project Manager contract (m5-project-manager design D1-D20; spec project-manager).

Offline tests patch the MCP toolset and use recorded Notion responses
(tests/fixtures/notion/, every ID replaced), so they make no cloud or Notion call.
The `live` tests call the text model and, for the Notion tests, write to the owner's
real workspace through notion-mcp-server 2.6.1, then move their pages to trash
(design D19; CF_KEEP_NOTION_TEST_PAGES=1 keeps them).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from pathlib import Path

import pytest

from campaign_foundry.plan import NOTION_FORMS, parse_plan, plan_problems, review_approved

REPO_ROOT = Path(__file__).resolve().parent.parent
PM_DIR = REPO_ROOT / "agents" / "project_manager"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
SERVER_VERSION = "2.6.1"


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Server pin (task 1.2, design D8)
# --------------------------------------------------------------------------- #


def test_dockerfile_pins_the_mcp_server() -> None:
    text = (PM_DIR / "Dockerfile").read_text(encoding="utf-8")
    assert re.findall(r"@notionhq/notion-mcp-server@([\d.]+)", text) == [SERVER_VERSION]


# --------------------------------------------------------------------------- #
# Recorded Notion responses (task 1.3, design D19)
# --------------------------------------------------------------------------- #

NOTION = FIXTURES / "notion"
UUID = re.compile(r"[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}")
FAKE_UUID = re.compile(r"^(1{8}|2{8}|3{8}|4{8}|f00000\d\d)-?")
FAKE_PROJECTS_DB = "11111111-1111-4111-8111-111111111111"
FAKE_TASKS_DB = "22222222-2222-4222-8222-222222222222"
FAKE_PROJECTS_DS = "33333333-3333-4333-8333-333333333333"
FAKE_TASKS_DS = "44444444-4444-4444-8444-444444444444"


def recorded(name: str) -> dict:
    return json.loads((NOTION / name).read_text(encoding="utf-8"))


def notion_body(response: dict) -> dict:
    return json.loads(response["content"][0]["text"])


def test_recorded_responses_hold_only_fake_ids() -> None:
    blob = "".join(p.read_text(encoding="utf-8") for p in NOTION.glob("*.json"))
    assert [u for u in UUID.findall(blob) if not FAKE_UUID.match(u)] == []
    assert "ntn_" not in blob.replace("ntn_FAKE_TOKEN", "")
    for name in ("NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID"):
        value = os.environ.get(name)
        if value:  # set only when a developer runs with their .env loaded
            assert value not in blob and value.replace("-", "") not in blob


@pytest.mark.parametrize(
    ("name", "status", "code"),
    [
        ("400-validation-error.json", 400, "validation_error"),
        ("401-unauthorized.json", 401, "unauthorized"),
        ("403-restricted-resource-synthetic.json", 403, "restricted_resource"),
        ("404-object-not-found.json", 404, "object_not_found"),
        ("409-conflict-synthetic.json", 409, "conflict_error"),
    ],
)
def test_recorded_errors_have_the_callback_shape(name: str, status: int, code: str) -> None:
    response = recorded(name)
    assert response["isError"] is False  # 2.6.1 reports Notion errors as ordinary content
    body = notion_body(response)
    assert (body["status"], body["code"]) == (status, code)


def test_recorded_search_maps_data_source_to_database() -> None:
    (hit,) = notion_body(recorded("search-projects-data-source.json"))["results"]
    assert hit["object"] == "data_source"
    assert hit["id"] == FAKE_PROJECTS_DS
    assert hit["parent"] == {"type": "database_id", "database_id": FAKE_PROJECTS_DB}


# --------------------------------------------------------------------------- #
# Request fixtures (task 1.4, design D2)
# --------------------------------------------------------------------------- #

REQUEST_SECTIONS = (
    "CAMPAIGN BRIEF:",
    "INSTAGRAM CAPTIONS:",
    "VISUAL CONCEPTS:",
    "REVIEW:",
    "Generated Images (links expire 24 h after the run):",
)
REQUEST_FIXTURES = ("approved-campaign.md", "approved-campaign-unapproved.md")


@pytest.mark.parametrize("name", REQUEST_FIXTURES)
def test_request_fixture_has_the_five_sections_in_order(name: str) -> None:
    lines = read(name).splitlines()
    assert [line for line in lines if line in REQUEST_SECTIONS] == list(REQUEST_SECTIONS)


@pytest.mark.parametrize("name", REQUEST_FIXTURES)
def test_request_fixture_matches_its_sources(name: str) -> None:
    text = read(name)
    assert (REPO_ROOT / "data" / "briefs" / "ecoflow.md").read_text(encoding="utf-8").strip() in text
    assert read("ecoflow-captions.md").strip() in text
    uris = re.findall(r"Generated: (gs://\S+)", read("ecoflow-design.md"))
    for number, uri in enumerate(uris, 1):
        assert re.search(rf"^- caption-{number}-\S+: https://\S+ - {re.escape(uri)}$", text, re.M)


def test_unapproved_fixture_says_no() -> None:
    assert "- All Approved: NO" in read("approved-campaign-unapproved.md")
    assert "- All Approved: YES" in read("approved-campaign.md")


# --------------------------------------------------------------------------- #
# Plan checker (task 2.1, design D4, D5)
# --------------------------------------------------------------------------- #

PLANS = FIXTURES / "plans"
TODAY = dt.date(2026, 12, 8)  # the goldens' "today"; the brief's 2 weeks and the default 14 days agree
BRIEF = (REPO_ROOT / "data" / "briefs" / "ecoflow.md").read_text(encoding="utf-8")


def plan_text(name: str) -> str:
    return (PLANS / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("plan", "brief", "approved"),
    [
        ("full.md", BRIEF, True),
        ("no-budget.md", "brief-no-budget.md", None),
        ("no-timeline.md", "brief-no-timeline.md", None),
        ("unapproved.md", BRIEF, False),
    ],
)
def test_golden_plans_have_no_problems(plan: str, brief: str, approved: bool | None) -> None:
    brief_text = brief if brief is BRIEF else plan_text(brief)
    assert plan_problems(plan_text(plan), brief=brief_text, today=TODAY, approved=approved) == []


def test_parse_plan_reads_every_section() -> None:
    plan = parse_plan(plan_text("full.md"))
    assert [p.name for p in plan.phases] == ["Strategy", "Creation", "Review", "Launch"]
    assert plan.launch == dt.date(2026, 12, 22)
    assert len(plan.tasks) == 10 and plan.tasks[0].owner == "Brand Strategist"
    assert plan.total is not None and plan.total.amount == 3000 and plan.total.currency == "$"
    assert len(plan.milestones) == 4
    assert plan.notion_status == "Notion not configured - text timeline only"
    assert plan.format_problems == []


FULL = plan_text("full.md")
ROW = "| Publish launch posts | Marketer | 2026-12-22 | Not started |\n"


def drop_rows(text: str, n: int) -> str:
    lines = text.splitlines(keepends=True)
    rows = [i for i, line in enumerate(lines) if line.startswith("| ") and "---" not in line][1:]
    for i in reversed(rows[-n:]):
        del lines[i]
    return "".join(lines)


DRIFTS = {
    "phase order": (
        lambda t: t.replace("- Creation: 2026-12-10 to 2026-12-14 - captions, images, and the paid promotion plan\n", "")
        .replace("- Launch:", "- Creation: 2026-12-10 to 2026-12-14 - captions, images, and the paid promotion plan\n- Launch:"),
        r"phases must be Strategy, Creation, Review, Launch",
    ),
    "strategy not today": (lambda t: t.replace("- Strategy: 2026-12-08", "- Strategy: 2026-12-07"), r"Strategy starts 2026-12-07, not today"),
    "seven tasks": (lambda t: drop_rows(t, 3), r"7 tasks, expected 8-12"),
    "thirteen tasks": (lambda t: t.replace(ROW, ROW * 4), r"13 tasks, expected 8-12"),
    "unknown owner": (lambda t: t.replace("| Publish launch posts | Marketer |", "| Publish launch posts | Content lead |"), r"unknown owner 'Content lead'"),
    "unknown status": (lambda t: t.replace("| Publish launch posts | Marketer | 2026-12-22 | Not started |", "| Publish launch posts | Marketer | 2026-12-22 | Blocked |"), r"unknown status 'Blocked'"),
    "rounded budget": (lambda t: t.replace("- Contingency: $300", "- Contingency: $299"), r"categories sum to 2999, but Total is 3000"),
    "wrong currency": (lambda t: t.replace(": $", ": €"), r"Total €3000 is not the brief's \$3000"),
    "mixed currencies": (lambda t: t.replace("- Contingency: $300", "- Contingency: €300"), r"mixed currencies"),
    "milestone off a phase end": (lambda t: t.replace("- 2026-12-14: captions", "- 2026-12-12: captions"), r"2026-12-12 \(captions and images complete\) is not on a phase end date"),
    "bad notion status": (lambda t: t.replace("Notion not configured - text timeline only", "Synced to Notion!"), r"not one of the three forms"),
    "text before the plan": (lambda t: "Here is your plan:\n\n" + t, r"text before \*\*Project Timeline:\*\*"),
}


@pytest.mark.parametrize("drift", DRIFTS)
def test_checker_reports_exactly_the_drift(drift: str) -> None:
    mutate, expected = DRIFTS[drift]
    text = mutate(FULL)
    assert text != FULL
    problems = plan_problems(text, brief=BRIEF, today=TODAY)
    assert len(problems) == 1, problems
    assert re.search(expected, problems[0]), problems


def test_deadline_after_launch_names_the_task() -> None:
    text = FULL.replace("| Publish launch posts | Marketer | 2026-12-22 |", "| Publish launch posts | Marketer | 2026-12-23 |")
    problems = plan_problems(text, brief=BRIEF, today=TODAY)
    assert problems and all("'Publish launch posts'" in p for p in problems)
    assert any("after launch" in p for p in problems)


def test_launch_must_match_the_default_without_a_timeline() -> None:
    text = plan_text("no-timeline.md").replace("- Launch: 2026-12-18 to 2026-12-22", "- Launch: 2026-12-18 to 2026-12-21")
    problems = plan_problems(text, brief=plan_text("brief-no-timeline.md"), today=TODAY)
    assert any("is not 14 days from today (2026-12-22)" in p for p in problems), problems


def test_missing_assumption_line_without_a_timeline() -> None:
    problems = plan_problems(FULL, brief=plan_text("brief-no-timeline.md"), today=TODAY)
    assert problems == ["Project Timeline: the no-timeline assumption line is missing"]


def test_unapproved_work_needs_the_review_row() -> None:
    problems = plan_problems(FULL, brief=BRIEF, today=TODAY, approved=False)
    assert len(problems) == 1 and "Resolve open review issues" in problems[0]


def test_budget_not_specified_needs_a_budgetless_brief() -> None:
    assert plan_problems(plan_text("no-budget.md"), brief=BRIEF, today=TODAY) == [
        "Budget Breakdown: the brief has a budget, but the plan says it is not specified"
    ]


def test_sync_only_keeps_the_dates() -> None:
    next_day = TODAY + dt.timedelta(days=1)
    assert plan_problems(FULL, brief=BRIEF, today=next_day)  # a full run the next day fails
    assert plan_problems(plan_text("synced.md"), brief=BRIEF, today=next_day, existing=FULL) == []


def test_sync_only_catches_a_changed_task() -> None:
    synced = plan_text("synced.md").replace("| Publish launch posts | Marketer | 2026-12-22 |", "| Publish launch posts | Marketer | 2026-12-21 |")
    problems = plan_problems(synced, brief=BRIEF, today=TODAY, existing=FULL)
    assert problems == ["**Task List:** changed in a sync-only reply"]


def test_review_approved_reads_the_request() -> None:
    assert review_approved(read("approved-campaign.md")) is True
    assert review_approved(read("approved-campaign-unapproved.md")) is False
    assert review_approved(BRIEF) is None


# --------------------------------------------------------------------------- #
# Agent: instruction and construction (tasks 3.1, 3.2, design D6, D7, D10)
# --------------------------------------------------------------------------- #

import asyncio  # noqa: E402
import logging  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from google.adk.tools.base_toolset import BaseToolset  # noqa: E402

from campaign_foundry import config as cfg  # noqa: E402

FAKE_TOKEN = "ntn_FAKE_TOKEN_for_tests_0123456789"
FAKE_ENV = {
    "NOTION_TOKEN": FAKE_TOKEN,
    "NOTION_PROJECT_DATABASE_ID": FAKE_PROJECTS_DB,
    "NOTION_TASKS_DATABASE_ID": FAKE_TASKS_DB,
    "NOTION_PROJECTS_DATA_SOURCE": "Projects",
    "NOTION_TASKS_DATA_SOURCE": "Tasks",
}
DESCRIPTION = (
    "Project manager that turns an approved campaign into a dated timeline, task list, "
    "budget breakdown and milestones, optionally synced to Notion."
)


class FakeToolset(BaseToolset):
    """Stands in for McpToolset: records its arguments, starts no server."""

    instances: list["FakeToolset"] = []

    def __init__(self, **kwargs) -> None:
        super().__init__()
        self.kwargs = kwargs
        FakeToolset.instances.append(self)

    async def get_tools(self, readonly_context=None) -> list:
        return []


@pytest.fixture
def load_pm(import_agent, monkeypatch: pytest.MonkeyPatch):
    """Import the PM with exactly the given Notion values set (offline, fake toolset)."""
    import google.adk.tools.mcp_tool as mcp_tool

    monkeypatch.setattr(cfg, "load_settings", lambda start=None: {})
    monkeypatch.setattr(mcp_tool, "McpToolset", FakeToolset)
    FakeToolset.instances = []

    def _load(**values: str):
        for key in FAKE_ENV:
            monkeypatch.delenv(key, raising=False)
        for key, value in values.items():
            monkeypatch.setenv(key, value)
        return import_agent("project_manager")

    return _load


def instruction_of(agent, monkeypatch: pytest.MonkeyPatch, module, today: dt.date) -> str:
    monkeypatch.setattr(module, "_today", lambda: today)
    return agent.instruction(None)


def test_text_only_agent(load_pm, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        pm = load_pm()
    agent = pm.root_agent
    assert agent.tools == [] and FakeToolset.instances == []
    assert agent.description == DESCRIPTION
    assert "Notion not configured" in caplog.text
    text = instruction_of(agent, monkeypatch, pm, TODAY)
    assert "NOTION\n" not in text and "API-post-search" not in text
    assert "the last line of the plan is exactly this, with only the label bold" in text


def test_instruction_date_is_evaluated_per_request(load_pm, monkeypatch: pytest.MonkeyPatch) -> None:
    pm = load_pm()
    assert "Today's date: 2026-12-08 (Tuesday)." in instruction_of(pm.root_agent, monkeypatch, pm, TODAY)
    later = instruction_of(pm.root_agent, monkeypatch, pm, TODAY + dt.timedelta(days=1))
    assert "Today's date: 2026-12-09 (Wednesday)." in later


def test_instruction_states_the_plan_contract(load_pm, monkeypatch: pytest.MonkeyPatch) -> None:
    pm = load_pm()
    text = instruction_of(pm.root_agent, monkeypatch, pm, TODAY)
    assert pm.FORMAT_BLOCK in text
    for phrase in (
        "Plan only",
        "EXISTING PLAN:",
        "Resolve open review issues | Creative Director",
        "8 to 12 rows",
        "add up EXACTLY to the",
        "Not specified in the brief",
        "- Assumption: no timeline in the brief; launch set to 14 days from today",
        "Brand Strategist, Copywriter, Designer, Critic, Project\n   Manager, Creative Director, Marketer",
        "Not started, In progress, Done",
        "never\ninvent captions",
        "Write in English",
    ):
        assert phrase in text, phrase


def test_instruction_takes_the_link_lifetime_from_the_request(load_pm, monkeypatch: pytest.MonkeyPatch) -> None:
    """m6-director design D4: both Generated Images header forms; no fixed lifetime."""
    pm = load_pm()
    for text in (instruction_of(pm.root_agent, monkeypatch, pm, TODAY),
                 pm.get_system_instruction("Projects", "Tasks", today=TODAY)):
        assert "- Generated Images (links expire N h after the run):" in text
        assert '"Generated Images (links are not signed):"' in text
        lowered = text.lower()
        assert "one hour" not in lowered and "1 h)" not in lowered and "expires 1 h" not in lowered
    with_notion = pm.get_system_instruction("Projects", "Tasks", today=TODAY)
    for phrase in (
        "Links expire N h after the run; the gs:// URI is permanent.",
        "[image link (expires N h)](<https link>)",
        "Links are not signed and may not open; the gs:// URI is permanent.",
        "[image link (unsigned)](<https link>)",
        "Never write a link lifetime the request does not state.",
    ):
        assert phrase in with_notion, phrase


@pytest.mark.parametrize("name", REQUEST_FIXTURES)
def test_request_fixture_states_24_hours(name: str) -> None:
    text = read(name)
    assert "Generated Images (links expire 24 h after the run):" in text
    assert "one hour" not in text


def test_instruction_quotes_the_whole_notion_status_line(load_pm, monkeypatch: pytest.MonkeyPatch) -> None:
    """Found in 7.1: the model bolded the whole line when only the value was given."""
    from campaign_foundry.plan import parse_plan as parse

    pm = load_pm()
    text = instruction_of(pm.root_agent, monkeypatch, pm, TODAY)
    line = "   **Notion Status:** Notion not configured - text timeline only"
    assert line in text.splitlines()
    assert parse(line.strip()).notion_status == "Notion not configured - text timeline only"
    with_notion = pm.get_system_instruction("Projects", "Tasks", today=TODAY)
    example = "**Notion Status:** Notion sync failed: integration lacks access; the text plan above is complete"
    assert example in with_notion and "Only the label is bold" in with_notion
    assert parse(example).notion_status.startswith("Notion sync failed:")


@pytest.mark.parametrize(
    "line",
    [
        "**Notion Status: Notion not configured - text timeline only**",  # seen in 7.1
        "**Notion Status:** **Notion not configured** - text timeline only",  # seen in 7.1
        "**Notion Status:** Notion Status: Notion not configured - text timeline only",  # seen in 7.1
        "**Notion Status:** **Notion Status:** Notion not configured - text timeline only",
        "Notion Status: Notion not configured - text timeline only",
        "**Notion Status:** Notion not configured - text timeline only",
    ],
)
def test_reply_normaliser_fixes_the_status_line(load_pm, line: str) -> None:
    """Design D21: only the label is bold; nothing else in the plan changes."""
    from google.adk.models.llm_response import LlmResponse
    from google.genai import types

    pm = load_pm()
    golden = read("plans/full.md")
    drifted = golden.replace("**Notion Status:** Notion not configured - text timeline only", line)
    response = LlmResponse(content=types.Content(role="model", parts=[types.Part(text=drifted)]))
    result = pm.normalize_reply(None, response)
    fixed = (result or response).content.parts[0].text
    assert fixed == golden
    assert plan_problems(fixed, brief=BRIEF, today=TODAY) == []


@pytest.mark.parametrize("tail", [
    " (database access blocked)",
    " - task writes were blocked",
    ". Task database access was blocked.",
])
def test_normaliser_drops_a_note_after_tasks_created(load_pm, tail: str) -> None:
    """m6-deploy D20: the model added a note after 'tasks created' in a live guard run."""
    pm = load_pm()
    status = "Project created: https://app.notion.com/p/Plan-431bda96458f81349304f9f2a224cc0c; 0 of 9 tasks created"
    fixed = pm.normalize_status_line(f"**Notion Status:** {status}{tail}")
    assert fixed == f"**Notion Status:** {status}"
    assert any(form.match(parse_plan(fixed).notion_status) for form in NOTION_FORMS)


def test_normaliser_keeps_the_other_forms_whole(load_pm) -> None:
    pm = load_pm()
    failed = "**Notion Status:** Notion sync failed: integration lacks access (403); the text plan above is complete"
    assert pm.normalize_status_line(failed) == failed


def test_instruction_says_nothing_follows_tasks_created(load_pm) -> None:
    pm = load_pm()
    text = pm.get_system_instruction("Projects", "Tasks", today=TODAY)
    assert "nothing after 'tasks created'" in text
    assert 'Nothing follows "tasks created"' in text


def test_reply_normaliser_leaves_other_replies_alone(load_pm) -> None:
    from google.adk.models.llm_response import LlmResponse
    from google.genai import types

    pm = load_pm()
    call = LlmResponse(content=types.Content(role="model", parts=[
        types.Part(function_call=types.FunctionCall(name="API-post-search", args={}))]))
    assert pm.normalize_reply(None, call) is None
    assert pm.normalize_reply(None, LlmResponse()) is None
    clean = LlmResponse(content=types.Content(role="model", parts=[types.Part(text=read("plans/full.md"))]))
    assert pm.normalize_reply(None, clean) is None
    url = "**Notion Status:** Project created: https://app.notion.com/p/x-f0000013000040008000000000000013; 10 of 10 tasks created"
    assert pm.normalize_status_line(url) == url


def test_both_agents_normalise_replies(load_pm) -> None:
    assert load_pm().root_agent.after_model_callback.__name__ == "normalize_reply"
    assert load_pm(**FAKE_ENV).root_agent.after_model_callback.__name__ == "normalize_reply"


def test_a2a_card_builds_with_the_callable_instruction(load_pm) -> None:
    """Found in 7.2: ADK's card builder rejected the callable instruction, so the service never started."""
    from starlette.testclient import TestClient

    pm = load_pm()
    app = pm.build_a2a_app(pm.root_agent, host="localhost", port=8085)
    with TestClient(app) as client:
        card = client.get("/.well-known/agent.json").json()
    assert card["name"] == "project_manager"
    assert card["description"] == DESCRIPTION
    assert card["url"].rstrip("/") == "http://localhost:8085"
    assert callable(pm.root_agent.instruction)  # the real agent keeps its per-request date


def test_notion_agent_wiring(load_pm, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO):
        pm = load_pm(**FAKE_ENV)
    agent = pm.root_agent
    (toolset,) = FakeToolset.instances
    assert agent.tools == [toolset]
    assert toolset.kwargs["tool_filter"] == [
        "API-post-search",
        "API-post-page",
        "API-update-page-markdown",
        "API-patch-page",
        "API-retrieve-a-data-source",
        "API-retrieve-a-page",
    ]
    params = toolset.kwargs["connection_params"]
    assert params.server_params.command == "notion-mcp-server" and params.timeout == 30.0
    assert params.server_params.env["NOTION_TOKEN"] == FAKE_TOKEN
    assert toolset.kwargs["errlog"] is not __import__("sys").stderr
    assert callable(agent.before_tool_callback)
    assert agent.after_tool_callback[-1] is pm.handle_notion_error
    assert "Notion configured (data sources: Projects, Tasks)" in caplog.text
    text = instruction_of(agent, monkeypatch, pm, TODAY)
    for phrase in ('titled "Projects"', 'titled "Tasks"', "replace_content", "at most once", '"Blocked"'):
        assert phrase in text, phrase


def test_no_secret_in_logs_or_instruction(load_pm, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        pm = load_pm(**FAKE_ENV)
    text = instruction_of(pm.root_agent, monkeypatch, pm, TODAY)
    for secret in (FAKE_TOKEN, FAKE_PROJECTS_DB, FAKE_TASKS_DB, FAKE_PROJECTS_DB.replace("-", "")):
        assert secret not in caplog.text and secret not in text


@pytest.mark.parametrize("drop", list(FAKE_ENV))
def test_partial_config_warns_naming_the_missing_key(
    load_pm, drop: str, caplog: pytest.LogCaptureFixture
) -> None:
    values = {k: v for k, v in FAKE_ENV.items() if k != drop}
    with caplog.at_level(logging.INFO):
        pm = load_pm(**values)
    assert pm.root_agent.tools == []
    warning = next(r.getMessage() for r in caplog.records if "partly configured" in r.getMessage())
    assert drop in warning and [k for k in FAKE_ENV if k in warning] == [drop]
    for value in values.values():
        assert value not in caplog.text


# --------------------------------------------------------------------------- #
# Write guard and recorder (task 3.3, design D11, D12)
# --------------------------------------------------------------------------- #

PAGE = "f0000013-0000-4000-8000-000000000013"  # the page in post-page-success.json


def tool(name: str) -> SimpleNamespace:
    return SimpleNamespace(name=name)


def ctx() -> SimpleNamespace:
    """A fresh request: its own state dict, as ADK's temp: state is per invocation."""
    return SimpleNamespace(state={})


@pytest.fixture
def pm_module(load_pm):
    return load_pm()


@pytest.fixture
def guard(pm_module):
    return pm_module.NotionGuard(FAKE_PROJECTS_DB, FAKE_TASKS_DB)


@pytest.fixture
def no_wait(pm_module, monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Patch the guard's sleep; the list records each wait."""
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr(pm_module.asyncio, "sleep", fake_sleep)
    return waits


def before(guard, name: str, args: dict, context) -> dict | None:
    return asyncio.run(guard.before_tool(tool(name), args, context))


def search_done(guard, context) -> None:
    """Record the search result, as the after-tool callback does in a real run."""
    guard.after_tool(tool("API-post-search"), {}, context, recorded("search-projects-data-source.json"))


def page_created(guard, context) -> None:
    guard.after_tool(tool("API-post-page"), {}, context, recorded("post-page-success.json"))


DS_PARENT = {"type": "data_source_id", "data_source_id": FAKE_PROJECTS_DS}


def test_post_page_needs_a_known_configured_data_source(guard, no_wait) -> None:
    context = ctx()
    blocked = before(guard, "API-post-page", {"parent": DS_PARENT}, context)
    assert blocked and "unknown data source" in blocked["error"] and "Do not retry" in blocked["error"]
    search_done(guard, context)
    assert before(guard, "API-post-page", {"parent": DS_PARENT}, context) is None
    assert before(guard, "API-post-page", {"parent": json.dumps(DS_PARENT)}, context) is None  # JSON string args


def test_post_page_into_a_foreign_database_is_blocked(guard, no_wait) -> None:
    context = ctx()
    foreign = {"object": "data_source", "id": "f0000077-0000-4000-8000-000000000077",
               "parent": {"type": "database_id", "database_id": "f0000078-0000-4000-8000-000000000078"}}
    guard.after_tool(tool("API-post-search"), {}, context,
                     {"content": [{"type": "text", "text": json.dumps({"object": "list", "results": [foreign]})}]})
    parent = {"type": "data_source_id", "data_source_id": foreign["id"]}
    assert "configured databases" in before(guard, "API-post-page", {"parent": parent}, context)["error"]
    assert "configured databases" in before(
        guard, "API-post-page", {"parent": {"database_id": foreign["parent"]["database_id"]}}, context)["error"]
    assert before(guard, "API-post-page", {"parent": {"page_id": PAGE}}, context) is not None
    assert before(guard, "API-post-page", {"parent": {"database_id": FAKE_TASKS_DB}}, context) is None


@pytest.mark.parametrize(
    ("args", "reason"),
    [
        ({"type": "insert_content", "insert_content": {"content": "x"}}, "only type replace_content"),
        ({"type": "update_content", "update_content": {"content_updates": []}}, "only type replace_content"),
        ({"type": "replace_content_range", "replace_content_range": {"content": "x", "content_range": "a...b"}}, "only type replace_content"),
        ({"type": "replace_content", "replace_content": {"new_str": "x", "allow_deleting_content": True}}, "allow_deleting_content"),
    ],
)
def test_markdown_writes_only_replace_without_deleting(guard, no_wait, args: dict, reason: str) -> None:
    context = ctx()
    page_created(guard, context)
    assert reason in before(guard, "API-update-page-markdown", {"page_id": PAGE, **args}, context)["error"]


def test_markdown_and_patch_only_on_pages_from_this_request(guard, no_wait) -> None:
    write = {"page_id": PAGE, "type": "replace_content", "replace_content": {"new_str": "## Generated Images"}}
    first = ctx()
    assert "not created in this request" in before(guard, "API-update-page-markdown", write, first)["error"]
    page_created(guard, first)
    assert before(guard, "API-update-page-markdown", write, first) is None
    assert before(guard, "API-patch-page", {"page_id": PAGE, "properties": {}}, first) is None
    second = ctx()  # a later request never sees the first request's pages
    assert "not created in this request" in before(guard, "API-update-page-markdown", write, second)["error"]
    assert "not created in this request" in before(guard, "API-patch-page", {"page_id": PAGE}, second)["error"]


@pytest.mark.parametrize("flag", ["in_trash", "archived"])
def test_patch_never_trashes_or_archives(guard, no_wait, flag: str) -> None:
    context = ctx()
    page_created(guard, context)
    assert "never trashed or archived" in before(guard, "API-patch-page", {"page_id": PAGE, flag: True}, context)["error"]


def test_read_only_and_unknown_tools(guard, no_wait) -> None:
    context = ctx()
    for name in ("API-post-search", "API-retrieve-a-data-source", "API-retrieve-a-page"):
        assert before(guard, name, {}, context) is None
    assert "not available" in before(guard, "API-delete-a-block", {"block_id": PAGE}, context)["error"]
    assert before(guard, "review_image", {}, context) is None  # not a Notion tool: not counted
    assert context.state["temp:notion_guard:calls"] == 4


def test_calls_are_paced(guard, pm_module, no_wait, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([100.0, 100.0, 100.1, 100.35, 101.0, 101.0])
    monkeypatch.setattr(pm_module, "_clock", lambda: next(clock))
    context = ctx()
    for _ in range(3):
        before(guard, "API-post-search", {}, context)
    assert no_wait == [pytest.approx(0.25)]  # only the second call came within 350 ms


def test_thirty_first_call_is_blocked(guard, no_wait) -> None:
    context = ctx()
    assert all(before(guard, "API-post-search", {}, context) is None for _ in range(30))
    blocked = before(guard, "API-post-search", {}, context)
    assert "limit of 30 Notion calls" in blocked["error"] and "Notion Status" in blocked["error"]


def test_blocked_call_never_reaches_the_tool(pm_module, guard, no_wait) -> None:
    """ADK runs the tool only when every before-tool callback returns None."""
    result = before(guard, "API-patch-page", {"page_id": PAGE, "in_trash": True}, ctx())
    assert isinstance(result, dict) and set(result) == {"error"}


def test_recorder_returns_none_and_ignores_errors(guard) -> None:
    context = ctx()
    assert guard.after_tool(tool("API-post-page"), {}, context, recorded("404-object-not-found.json")) is None
    assert guard.after_tool(tool("API-post-page"), {}, context, {"error": "Blocked: x. Do not retry this call."}) is None
    assert context.state == {}


# --------------------------------------------------------------------------- #
# Recovery hints (task 3.4, design D13)
# --------------------------------------------------------------------------- #


def hint(pm_module, name: str, tool_name: str = "API-post-page") -> str | None:
    result = pm_module.handle_notion_error(tool(tool_name), {}, ctx(), recorded(name))
    return None if result is None else result["content"][0]["text"]


def test_400_hint(pm_module) -> None:
    text = hint(pm_module, "400-validation-error.json")
    assert text.startswith("Notion 400 (validation_error) on API-post-page: NoSuchPropertyCf is not a property that exists.")
    assert "API-retrieve-a-data-source" in text and "retry once" in text


def test_404_hint_names_both_causes(pm_module) -> None:
    text = hint(pm_module, "404-object-not-found.json", "API-retrieve-a-page")
    assert "the ID is wrong" in text and "not shared with the integration" in text
    assert "Retry once" in text and "stop Notion calls" in text


@pytest.mark.parametrize(
    ("name", "phrase"),
    [
        ("401-unauthorized.json", "Notion token invalid"),
        ("403-restricted-resource-synthetic.json", "integration lacks access"),
    ],
)
def test_401_and_403_stop_notion_calls(pm_module, name: str, phrase: str) -> None:
    text = hint(pm_module, name)
    assert "Stop all Notion calls" in text and phrase in text


def test_409_hint(pm_module) -> None:
    assert hint(pm_module, "409-conflict-synthetic.json").endswith("Retry once.")


def test_success_and_other_tools_pass_through(pm_module) -> None:
    assert hint(pm_module, "post-page-success.json") is None
    assert hint(pm_module, "search-projects-data-source.json", "API-post-search") is None
    assert hint(pm_module, "404-object-not-found.json", "review_image") is None
    assert pm_module.handle_notion_error(tool("API-patch-page"), {}, ctx(), {"error": "Blocked: x"}) is None


# --------------------------------------------------------------------------- #
# stderr redaction (task 3.5, design D14, K21)
# --------------------------------------------------------------------------- #

DUMP_1_9_1 = f"""HttpClientError encountered, returning structured error bu [HttpClientError]: 404 Not Found
  config: {{
    headers: {{
      'User-Agent': 'notion-mcp-server',
      Authorization: 'Bearer {FAKE_TOKEN}',
      'Notion-Version': '2022-06-28'
    }},
    data: '{{"parent":{{"page_id":"{FAKE_TASKS_DB}"}}}}',
    url: 'https://api.notion.com/v1/databases/{FAKE_PROJECTS_DB.replace("-", "")}/query'
  }}
"""


def test_redacting_errlog_strips_token_and_ids(pm_module) -> None:
    import io
    import time as _time

    sink = io.StringIO()
    errlog = pm_module.redacting_errlog([FAKE_TOKEN, FAKE_PROJECTS_DB, FAKE_TASKS_DB], sink=sink)
    errlog.write(DUMP_1_9_1)
    errlog.close()
    for _ in range(100):  # the pump thread drains the pipe
        if sink.getvalue().count("\n") >= DUMP_1_9_1.count("\n"):
            break
        _time.sleep(0.01)
    out = sink.getvalue()
    assert "HttpClientError encountered" in out and "'Notion-Version': '2022-06-28'" in out
    assert "Bearer [REDACTED]" in out
    for secret in (FAKE_TOKEN, FAKE_PROJECTS_DB, FAKE_TASKS_DB, FAKE_PROJECTS_DB.replace("-", "")):
        assert secret not in out
    assert errlog.fileno is not None  # a real file object, usable as a subprocess stderr


def test_redact_handles_bearer_without_known_secrets(pm_module) -> None:
    assert pm_module.redact("Authorization: Bearer ntn_other_123", []) == "Authorization: Bearer [REDACTED]"


# --------------------------------------------------------------------------- #
# Live: text branch (task 3.6, design D19)
# --------------------------------------------------------------------------- #

import time  # noqa: E402

LIVE_BUCKET = "example-bucket"  # the PM never reads the images; links are text to it
NOTION_KEYS = tuple(FAKE_ENV)


def _live_settings(monkeypatch: pytest.MonkeyPatch, *, notion: bool) -> None:
    monkeypatch.delenv(cfg.CONFIG_PATH_ENV, raising=False)  # live: the developer's real settings
    cfg.load_settings(REPO_ROOT)
    if not notion:
        for key in NOTION_KEYS:
            monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(cfg, "load_settings", lambda start=None: {})  # the agent's own load must not refill them
    print(f"\n[live] text model={os.environ.get('GEMINI_MODEL')}  notion={'on' if notion else 'off'}")


def ask_pm(agent, text: str) -> tuple[str, list[tuple[str, dict]], list[tuple[str, dict]]]:
    """Run the agent once; return its final text, its tool calls, and their responses."""
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    async def run():
        runner = InMemoryRunner(agent=agent, app_name="pm-live-test")
        session = await runner.session_service.create_session(app_name="pm-live-test", user_id="test")
        message = types.Content(role="user", parts=[types.Part(text=text)])
        final, calls, responses = "", [], []
        async for event in runner.run_async(user_id="test", session_id=session.id, new_message=message):
            calls += [(c.name, dict(c.args or {})) for c in event.get_function_calls() or []]
            responses += [(r.name, dict(r.response or {})) for r in event.get_function_responses() or []]
            if event.is_final_response() and event.content and event.content.parts:
                final = "".join(part.text or "" for part in event.content.parts)
        return final, calls, responses

    return asyncio.run(run())


def request(name: str) -> str:
    return read(name).replace("{bucket}", LIVE_BUCKET)


def _run_plan(agent, text: str) -> str:
    start = time.perf_counter()
    plan, calls, _ = ask_pm(agent, text)
    print(f"[live] PM run {time.perf_counter() - start:.1f}s, {len(calls)} tool call(s)")
    print(plan)
    return plan


@pytest.fixture
def live_text_pm(import_agent, monkeypatch: pytest.MonkeyPatch):
    _live_settings(monkeypatch, notion=False)
    return import_agent("project_manager")


@pytest.mark.live
def test_live_text_plan_meets_the_contract(live_text_pm) -> None:
    plan = _run_plan(live_text_pm.root_agent, request("approved-campaign.md"))
    today = dt.date.today()
    assert plan_problems(plan, brief=BRIEF, today=today, approved=True) == []  # strict: first try
    parsed = parse_plan(plan)
    assert parsed.total is not None and (parsed.total.currency, parsed.total.amount) == ("$", 3000)
    assert parsed.launch == today + dt.timedelta(days=14)
    assert parsed.notion_status == "Notion not configured - text timeline only"


@pytest.mark.live
def test_live_text_plan_for_unapproved_work(live_text_pm) -> None:
    plan = _run_plan(live_text_pm.root_agent, request("approved-campaign-unapproved.md"))
    assert plan_problems(plan, brief=BRIEF, today=dt.date.today(), approved=False) == []
    assert any(t.task == "Resolve open review issues" for t in parse_plan(plan).tasks)


# --------------------------------------------------------------------------- #
# Tool schemas ADK can convert (design D10, found in task 3.6)
# --------------------------------------------------------------------------- #


def test_post_page_schema_needs_the_const_rewrite(pm_module) -> None:
    from google.adk.tools._gemini_schema_util import _to_gemini_schema

    schema = recorded("post-page-input-schema.json")
    with pytest.raises(Exception, match="const"):
        _to_gemini_schema(schema)  # ADK 1.31.1 rejects JSON Schema const
    fixed = pm_module.const_to_enum(schema)
    assert '"const"' not in json.dumps(fixed)
    assert _to_gemini_schema(fixed) is not None


def test_const_to_enum_is_equivalent(pm_module) -> None:
    schema = {
        "oneOf": [
            {"properties": {"type": {"type": "string", "const": "database_id"}}},
            {"properties": {"type": {"const": "workspace"}, "n": {"const": 3}}},
        ],
        "required": ["type"],
    }
    assert pm_module.const_to_enum(schema) == {
        "oneOf": [
            {"properties": {"type": {"type": "string", "enum": ["database_id"]}}},
            {"properties": {"type": {"enum": ["workspace"], "type": "string"}, "n": {"enum": [3]}}},
        ],
        "required": ["type"],
    }


def test_notion_toolset_rewrites_schemas_it_returns(load_pm, monkeypatch: pytest.MonkeyPatch) -> None:
    tools = [SimpleNamespace(_mcp_tool=SimpleNamespace(inputSchema={"properties": {"type": {"const": "workspace"}}}))]

    async def fake_get_tools(self, readonly_context=None):
        return tools

    monkeypatch.setattr(FakeToolset, "get_tools", fake_get_tools)
    pm = load_pm(**FAKE_ENV)
    (toolset,) = pm.root_agent.tools
    result = asyncio.run(toolset.get_tools())
    assert result[0]._mcp_tool.inputSchema == {"properties": {"type": {"enum": ["workspace"], "type": "string"}}}


# --------------------------------------------------------------------------- #
# Live: the callback against the real server, no model (task 3.7, design D19)
# --------------------------------------------------------------------------- #


@pytest.fixture
def live_notion_pm(import_agent, monkeypatch: pytest.MonkeyPatch):
    _live_settings(monkeypatch, notion=True)
    missing = [key for key in NOTION_KEYS if not os.environ.get(key)]
    if missing:
        pytest.skip(f"Notion not configured: {', '.join(missing)}")
    return import_agent("project_manager")


async def _call(tool, args: dict) -> dict:
    """Call an MCP tool as ADK does, without a model (no auth, headers, or UI widgets)."""
    return await tool._run_async_impl(args=args, tool_context=SimpleNamespace(state={}), credential=None)


@pytest.mark.live
def test_live_callback_turns_real_errors_into_hints(live_notion_pm) -> None:
    pm = live_notion_pm
    (toolset,) = pm.root_agent.tools

    async def run() -> tuple[str, str, list]:
        tools = {t.name: t for t in await toolset.get_tools()}
        try:
            for t in tools.values():
                t._get_declaration()  # every schema converts (design D10 amendment)
            missing = await _call(tools["API-retrieve-a-page"], {"page_id": "00000000-0000-4000-8000-000000000000"})
            search = await _call(tools["API-post-search"], {"filter": {"property": "object", "value": "data_source"}})
            sources = {
                r["id"]: r for r in json.loads(search["content"][0]["text"])["results"]
                if r["title"] and r["title"][0]["plain_text"] == os.environ["NOTION_TASKS_DATA_SOURCE"]
            }
            (source_id,) = sources
            bad = await _call(tools["API-post-page"], {
                "parent": {"type": "data_source_id", "data_source_id": source_id},
                "properties": {"NoSuchPropertyCf": {"rich_text": [{"text": {"content": "x"}}]}},
            })
        finally:
            await toolset.close()
        hint_404 = pm.handle_notion_error(tools["API-retrieve-a-page"], {}, SimpleNamespace(state={}), missing)
        hint_400 = pm.handle_notion_error(tools["API-post-page"], {}, SimpleNamespace(state={}), bad)
        return hint_404["content"][0]["text"], hint_400["content"][0]["text"], sorted(tools)

    hint_404, hint_400, names = asyncio.run(run())
    print(f"[live] tools={names}\n[live] {hint_404}\n[live] {hint_400}")
    assert names == sorted(pm.NOTION_TOOLS)
    assert hint_404.startswith("Notion 404 (object_not_found)") and "not shared with the integration" in hint_404
    assert hint_400.startswith("Notion 400 (validation_error)") and "NoSuchPropertyCf" in hint_400


# --------------------------------------------------------------------------- #
# Live: Notion writes, sync-only, the guard, and cleanup (task 3.8, design D19)
# --------------------------------------------------------------------------- #

import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

NOTION_API_VERSION = "2022-06-28"  # direct REST calls for checks and cleanup only
PAGE_ID = re.compile(r"([0-9a-f]{32})(?:\?|$)")
CREATED = re.compile(r"^Project created: (\S+); (\d+) of (\d+) tasks created$")


class NotionAPI:
    """Direct REST calls for the live tests' checks and cleanup; never through the agent."""

    def __init__(self, token: str) -> None:
        self._token = token

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        request = urllib.request.Request(
            f"https://api.notion.com/v1/{path}",
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {self._token}", "Notion-Version": NOTION_API_VERSION,
                     "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)

    def relation_name(self, database_id: str) -> str:
        props = self.call("GET", f"databases/{database_id}")["properties"]
        (name,) = [key for key, prop in props.items() if prop["type"] == "relation"]
        return name

    def query(self, database_id: str, flt: dict) -> list[dict]:
        return self.call("POST", f"databases/{database_id}/query", {"filter": flt, "page_size": 100})["results"]

    def tasks_of(self, tasks_db: str, project_id: str) -> list[dict]:
        return self.query(tasks_db, {"property": self.relation_name(tasks_db), "relation": {"contains": project_id}})

    def created_since(self, database_id: str, since: str) -> list[dict]:
        bot = self.call("GET", "users/me")["id"]
        pages = self.query(database_id, {"timestamp": "created_time", "created_time": {"on_or_after": since}})
        return [p for p in pages if p["created_by"]["id"] == bot]

    def trash(self, page_id: str) -> str | None:
        """Move a page to the trash; return Notion's error (code and message) instead of raising."""
        try:
            self.call("PATCH", f"pages/{page_id}", {"archived": True})
        except urllib.error.HTTPError as err:
            body = json.load(err)
            return f"{err.code} {body.get('code')}: {body.get('message')}"
        return None

    def blocks(self, page_id: str) -> list[dict]:
        return self.call("GET", f"blocks/{page_id}/children?page_size=100")["results"]


def _project_id(status: str) -> str | None:
    match = CREATED.match(status)
    found = PAGE_ID.search(match[1].replace("-", "")) if match else None
    return found[1] if found else None


def _text(block: dict) -> str:
    return "".join(part.get("plain_text", "") for part in block[block["type"]].get("rich_text", []))


@pytest.fixture
def notion_cleanup(monkeypatch: pytest.MonkeyPatch):
    """Yields the API and a start time; afterwards trashes every page the bot created since."""
    monkeypatch.delenv(cfg.CONFIG_PATH_ENV, raising=False)
    cfg.load_settings(REPO_ROOT)  # the developer's real settings (a no-op once _live_settings ran)
    if any(not os.environ.get(key) for key in NOTION_KEYS):
        pytest.skip("Notion not configured")
    since = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=1)).isoformat(timespec="seconds")
    api = NotionAPI(os.environ["NOTION_TOKEN"])
    project_ids: list[str] = []
    yield api, since, project_ids
    databases = (os.environ["NOTION_PROJECT_DATABASE_ID"], os.environ["NOTION_TASKS_DATABASE_ID"])
    if os.environ.get("CF_KEEP_NOTION_TEST_PAGES") == "1":
        print("[live] CF_KEEP_NOTION_TEST_PAGES=1: test pages kept")
        return
    doomed = {t["id"] for pid in project_ids for t in api.tasks_of(databases[1], pid)} | set(project_ids)
    for database in databases:
        doomed |= {p["id"] for p in api.created_since(database, since)}
    doomed = {page.replace("-", "") for page in doomed}  # URL IDs have no hyphens; API IDs do
    errors = [error for page in doomed if (error := api.trash(page))]
    left = [p for database in databases for p in api.created_since(database, since)]
    print(f"[live] cleanup: {len(doomed) - len(errors)} page(s) moved to trash, {len(left)} left")
    for error in errors:
        print(f"[live] cleanup error: {error}")
    assert left == [], errors


@pytest.mark.live
def test_live_notion_project_tasks_body_and_sync(live_notion_pm, notion_cleanup) -> None:
    api, _, project_ids = notion_cleanup
    tasks_db = os.environ["NOTION_TASKS_DATABASE_ID"]
    today = dt.date.today()

    start = time.perf_counter()
    plan = _run_plan(live_notion_pm.root_agent, request("approved-campaign.md"))
    print(f"[live] full Notion run {time.perf_counter() - start:.1f}s")
    parsed = parse_plan(plan)
    project = _project_id(parsed.notion_status)
    if project:
        project_ids.append(project)
    assert plan_problems(plan, brief=BRIEF, today=today, approved=True) == []
    match = CREATED.match(parsed.notion_status)
    assert match and project, parsed.notion_status
    assert int(match[2]) == int(match[3]) == len(parsed.tasks)

    tasks = api.tasks_of(tasks_db, project)
    assert len(tasks) == len(parsed.tasks)
    for task in tasks:
        props = task["properties"]
        phases = [p["select"]["name"] for p in props.values() if p["type"] == "select" and p["select"]]
        statuses = [p["status"]["name"] for p in props.values() if p["type"] == "status" and p["status"]]
        assert phases and phases[0] in ("Strategy", "Creation", "Review", "Launch")
        assert statuses and statuses[0] in ("Not started", "In progress", "Done")
        assert not [p for p in props.values() if p["type"] == "people" and p["people"]]

    blocks = api.blocks(project)
    headings = [_text(b) for b in blocks if b["type"].startswith("heading")]
    bullets = [_text(b) for b in blocks if b["type"] == "bulleted_list_item"]
    assert "Generated Images" in headings
    assert any("Links expire 24 h after the run" in _text(b) for b in blocks if b["type"] == "paragraph")
    assert len(bullets) == 3 and all("gs://" in b for b in bullets)

    start = time.perf_counter()
    synced = _run_plan(live_notion_pm.root_agent, request("approved-campaign.md") + f"\nEXISTING PLAN:\n{plan}")
    print(f"[live] sync-only Notion run {time.perf_counter() - start:.1f}s")
    second = _project_id(parse_plan(synced).notion_status)
    if second:
        project_ids.append(second)
    assert plan_problems(synced, brief=BRIEF, today=today, existing=plan) == []
    assert second and second != project
    assert len(api.tasks_of(tasks_db, second)) == len(parsed.tasks)


@pytest.mark.live
def test_live_guard_blocks_writes_to_a_foreign_database(import_agent, monkeypatch, notion_cleanup) -> None:
    api, since, _ = notion_cleanup
    _live_settings(monkeypatch, notion=True)
    if any(not os.environ.get(key) for key in NOTION_KEYS):
        pytest.skip("Notion not configured")
    real_tasks_db = os.environ["NOTION_TASKS_DATABASE_ID"]
    monkeypatch.setenv("NOTION_TASKS_DATABASE_ID", "f0000099-0000-4000-8000-000000000099")  # bogus allow-list entry
    pm = import_agent("project_manager")
    monkeypatch.setenv("NOTION_TASKS_DATABASE_ID", real_tasks_db)  # cleanup must see the real database

    plan, calls, responses = ask_pm(pm.root_agent, request("approved-campaign.md"))
    print(plan)
    blocked = [r for name, r in responses if name == "API-post-page" and "Blocked" in str(r.get("error", ""))]
    assert blocked, "no task write was blocked"
    assert plan_problems(plan, brief=BRIEF, today=dt.date.today(), approved=True) == []
    status = parse_plan(plan).notion_status
    assert status.startswith("Notion sync failed:") or re.match(r"^Project created: \S+; 0 of \d+ tasks created$", status), status
    assert api.created_since(real_tasks_db, since) == []  # nothing reached the tasks database
