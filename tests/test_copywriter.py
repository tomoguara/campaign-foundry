"""Copywriter contract (m2-copywriter design D2-D12, spec copywriter).

Offline tests check the Skill files, the toolset wiring, the instruction, and the
caption format checker. The `live` tests call the model through an in-process ADK
runner (a few cents each; the chain test also runs the Brand Strategist and search).
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from campaign_foundry import config as cfg

# Caption format checker (m2-copywriter design D12), moved to the library in m4-critic D7.
from campaign_foundry.captions import REGISTERS
from campaign_foundry.captions import check_captions as caption_format_problems

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "agents" / "copywriter" / "skills" / "instagram-copywriting"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
STARTER_DESCRIPTION = "Expert social media copywriter for creating engaging captions and copy"


GOOD_SAMPLE = """**Caption 1: The Bottle That Thinks (Inspirational)**
Imagine ending the day with your focus still sharp at 4 p.m.
Your bottle kept count, so you didn't have to.
.
#hydration #wellnesstech #smartbottle #healthyhabits #ecoflow #mindfulliving
CTA: Save this for the morning you start your reset.

**Caption 2: Cold for 24 Hours (Educational)**
Most bottles lose the chill by lunch. This one holds it for a full day.
Here is why cold water makes it easier to drink enough.
.
#hydrationtips #sciencebacked #ecoflow #wellnessroutine #smartwaterbottle
CTA: Send this to the friend who forgets to drink water.

**Caption 3: Your Desk, Your Ritual (Community)**
What sits on your desk from 9 to 5?
We are collecting the cleanest desk setups from our community.
.
#deskgoals #wellnesscommunity #ecoflow #hydrationcheck #millennialwellness #desksetup
CTA: Tell us in the comments what your daily water goal is."""


# --------------------------------------------------------------------------- #
# Format checker (task 5.1)
# --------------------------------------------------------------------------- #


def test_format_checker_accepts_good_sample() -> None:
    assert caption_format_problems(GOOD_SAMPLE) == []


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda s: s + "\n\n**Caption 4: Extra (Story)**\nMore.\n.\n#a #b #c #d #e\nCTA: Go.", "expected 3 caption titles"),
        (lambda s: s.replace("(Community)", "(Inspirational)"), "registers not distinct"),
        (lambda s: s.replace("(Community)", "(Funny)"), "unknown register"),
        (lambda s: s.replace("#smartwaterbottle", "#smartwaterbottle #a1 #a2 #a3 #a4 #a5 #a6"), "11 hashtags"),
        (lambda s: s.replace("CTA: Send this", "Send this"), "expected one 'CTA:' line"),
        (lambda s: "Here are your captions:\n\n" + s, "text before the first caption"),
        (lambda s: s + "\n\nLet me know if you want changes!", "text after the CTA line"),
        (lambda s: s.replace("Caption 2:", "Caption 5:"), "numbered"),
        (lambda s: s.replace("Most bottles", "x" * 2300), "max 2,200"),
    ],
    ids=["four-captions", "repeated-register", "unknown-register", "eleven-hashtags", "missing-cta",
         "preamble", "closing-remark", "bad-numbering", "too-long"],
)
def test_format_checker_flags_each_defect(mutate, expected: str) -> None:
    problems = caption_format_problems(mutate(GOOD_SAMPLE))
    assert any(expected in p for p in problems), problems


# --------------------------------------------------------------------------- #
# Skill content (task 1.3, design D8-D9)
# --------------------------------------------------------------------------- #


def test_skill_asks_for_exactly_three() -> None:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "exactly 3" in text
    assert "3-5" not in text


def test_skill_title_format_shows_register() -> None:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "**Caption [N]: [Theme Title] ([Register])**" in text
    assert "The `.` line appears exactly once per caption" in text
    for register in REGISTERS:  # the short names the checker accepts
        assert register in text


def test_skill_points_to_inputs_and_resources() -> None:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for resource in ("references/caption-formulas.md", "references/platform-guide.md", "assets/brand-voice-examples.md"):
        assert f"Load `{resource}`" in text
        assert (SKILL_DIR / resource).is_file()
    assert "conversation history" not in text
    assert "if you need" not in text
    assert "Without research, write from the brief" in text
    assert "Facts are real" in text


def test_platform_guide_signals_heading_is_undated() -> None:
    text = (SKILL_DIR / "references" / "platform-guide.md").read_text(encoding="utf-8")
    headings = [line for line in text.splitlines() if line.startswith("## Algorithm signals")]
    assert headings == ["## Algorithm signals"]


# --------------------------------------------------------------------------- #
# Wiring and instruction (tasks 2.1, 3.1, design D4-D7, D10)
# --------------------------------------------------------------------------- #


@pytest.fixture
def copywriter(import_agent, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(cfg, "load_settings", lambda start=None: {})  # offline: no developer files
    return import_agent("copywriter")


def test_skill_toolset_is_the_only_tool(copywriter) -> None:
    from google.adk.tools.skill_toolset import SkillToolset

    agent = copywriter.root_agent
    assert agent.name == "copywriter"
    assert agent.tools == [copywriter.copywriting_toolset]
    assert isinstance(copywriter.copywriting_toolset, SkillToolset)
    assert copywriter.SKILL_DIR == SKILL_DIR
    assert copywriter.instagram_skill.frontmatter.name == "instagram-copywriting"


def test_toolset_exposes_skill_tools(copywriter) -> None:
    tools = asyncio.run(copywriter.copywriting_toolset.get_tools())
    assert sorted(t.name for t in tools) == ["list_skills", "load_skill", "load_skill_resource", "run_skill_script"]


def test_agent_keeps_starter_description_and_config(copywriter) -> None:
    agent = copywriter.root_agent
    assert agent.description == STARTER_DESCRIPTION
    assert agent.instruction == copywriter.SYSTEM_INSTRUCTION
    assert agent.generate_content_config is copywriter.GENERATE_CONTENT_CONFIG


def test_instruction_states_the_contract(copywriter) -> None:
    text = copywriter.SYSTEM_INSTRUCTION
    for phrase in (
        "load the `instagram-copywriting` skill",
        "exactly 3 Instagram caption variations",
        "different tonal register",
        "wherever it appears in the conversation",
        "Do not invent",
        'REVISION (round N of 2)',
        "Keep the caption numbers and\n   their order",
        "unless the feedback asks for a different theme",
        "Return all three captions",
        "no introduction and no\nclosing remarks",
        "Write captions only",
        "never make them up",
        "Write in English",
    ):
        assert phrase in text, phrase


def test_instruction_leaves_rules_to_the_skill(copywriter) -> None:
    text = copywriter.SYSTEM_INSTRUCTION.lower()
    for rule in ("hashtag", "5-10", "2,200", "125", "fold", "emoji", "contrarian"):
        assert rule not in text, rule
    for downstream in ("designer", "critic agent", "project manager", "creative director"):
        assert downstream not in text, downstream


# --------------------------------------------------------------------------- #
# Live tests (tasks 5.2-5.3)
# --------------------------------------------------------------------------- #


def _ask(agent, text: str) -> str:
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    async def run() -> str:
        runner = InMemoryRunner(agent=agent, app_name="copywriter-live-test")
        session = await runner.session_service.create_session(app_name="copywriter-live-test", user_id="test")
        message = types.Content(role="user", parts=[types.Part(text=text)])
        final = ""
        async for event in runner.run_async(user_id="test", session_id=session.id, new_message=message):
            if event.is_final_response() and event.content and event.content.parts:
                final = "".join(part.text or "" for part in event.content.parts)
        return final

    return asyncio.run(run())


def _request(brief: str, research: str) -> str:
    return f"{brief.strip()}\n\nMARKET RESEARCH (from the Brand Strategist):\n\n{research.strip()}\n"


@pytest.mark.live
def test_live_copywriter_format_with_research_fixture(import_agent, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(cfg.CONFIG_PATH_ENV, raising=False)  # live: the developer's real settings
    copywriter = import_agent("copywriter")
    brief = (REPO_ROOT / "data" / "briefs" / "ecoflow.md").read_text(encoding="utf-8")
    research = (FIXTURES / "ecoflow-research.md").read_text(encoding="utf-8")

    text = _ask(copywriter.root_agent, _request(brief, research))
    print(text)
    assert caption_format_problems(text) == []


@pytest.mark.live
def test_live_copywriter_chain_after_strategist(import_agent, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(cfg.CONFIG_PATH_ENV, raising=False)
    strategist = import_agent("brand_strategist")
    copywriter = import_agent("copywriter")
    brief = (REPO_ROOT / "data" / "briefs" / "ecoflow.md").read_text(encoding="utf-8")

    research = _ask(strategist.root_agent, brief)
    assert research.lstrip().startswith("**Audience Insights:**"), research[:200]
    text = _ask(copywriter.root_agent, _request(brief, research))
    print(research, "\n\n=====\n\n", text)
    assert caption_format_problems(text) == []
