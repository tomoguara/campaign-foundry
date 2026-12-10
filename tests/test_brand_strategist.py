"""Brand Strategist contract (m2-brand-strategist design D2-D5, spec brand-strategist).

Offline tests check the instruction and wiring; the `live` test calls the model
and Google Search through an in-process ADK runner (costs a few cents).
"""

from __future__ import annotations

import asyncio
import datetime
from pathlib import Path

import pytest

from campaign_foundry import config as cfg

REPO_ROOT = Path(__file__).resolve().parent.parent
LABELS = (
    "**Audience Insights:**",
    "**Competitive Analysis:**",
    "**Trending Topics:**",
    "**Key Strategic Insights:**",
)


@pytest.fixture
def strategist(import_agent, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(cfg, "load_settings", lambda start=None: {})  # offline: no developer files
    return import_agent("brand_strategist")


def test_section_labels_are_the_contract(strategist) -> None:
    assert strategist.SECTION_LABELS == LABELS


def test_instruction_lists_labels_in_order_with_current_year(strategist) -> None:
    text = strategist.SYSTEM_INSTRUCTION
    positions = [text.index(label) for label in LABELS]
    assert positions == sorted(positions)
    year = str(datetime.date.today().year)
    assert f"current year ({year}) in every search query" in text
    assert strategist.TODAY.strftime("%B %d, %Y") in text
    assert "{" not in text  # the f-string rendered


def test_instruction_states_scope_rules(strategist) -> None:
    text = strategist.SYSTEM_INSTRUCTION
    assert "RESEARCH ONLY" in text
    assert "DO NOT write captions, copy, slogans, hashtags, or designs" in text
    assert "Creative Director" in text
    assert "2-3 competitor brands" in text and "3-5 trending topics" in text
    assert "Write in English" in text
    for downstream in ("Copywriter", "Designer", "Critic", "Project Manager"):
        assert downstream not in text


def test_agent_wiring(strategist) -> None:
    from google.adk.tools.google_search_tool import google_search

    agent = strategist.root_agent
    assert agent.name == "brand_strategist"
    assert agent.description == "Market research and competitive insights"
    assert agent.instruction == strategist.SYSTEM_INSTRUCTION
    assert agent.tools == [google_search]
    assert agent.generate_content_config is strategist.GENERATE_CONTENT_CONFIG


@pytest.mark.live
def test_live_full_brief_returns_four_sections_in_order(import_agent, monkeypatch: pytest.MonkeyPatch) -> None:
    # Live: use the developer's real settings (ADC, project, model).
    monkeypatch.delenv(cfg.CONFIG_PATH_ENV, raising=False)
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    strategist = import_agent("brand_strategist")
    brief = (REPO_ROOT / "data" / "briefs" / "ecoflow.md").read_text(encoding="utf-8")

    async def ask() -> str:
        runner = InMemoryRunner(agent=strategist.root_agent, app_name="strategist-live-test")
        session = await runner.session_service.create_session(app_name="strategist-live-test", user_id="test")
        message = types.Content(role="user", parts=[types.Part(text=brief)])
        final = ""
        async for event in runner.run_async(user_id="test", session_id=session.id, new_message=message):
            if event.is_final_response() and event.content and event.content.parts:
                final = "".join(part.text or "" for part in event.content.parts)
        return final

    text = asyncio.run(ask())
    print(text)
    assert text.lstrip().startswith(LABELS[0]), "a campaign brief gets no decline line (design D3)"
    positions = [text.find(label) for label in LABELS]
    assert all(p >= 0 for p in positions), positions
    assert positions == sorted(positions)
    assert all(text.count(label) == 1 for label in LABELS)
