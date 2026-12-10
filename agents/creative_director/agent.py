import logging
import os
import pathlib
from typing import NamedTuple

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent
from google.adk.apps import App
from google.adk.apps.app import EventsCompactionConfig
from google.adk.apps.llm_event_summarizer import LlmEventSummarizer
from google.adk.models import Gemini
from google.adk.plugins.logging_plugin import LoggingPlugin
from google.adk.tools import FunctionTool
from google.adk.tools.agent_tool import AgentTool
from google.genai import types
try:
    from .retry import RETRY_CONFIG
    from .model_check import require_text_model
    from .display_image_tool import display_image
    from .get_image_links_tool import get_image_links
    from .revision_guard import after_tool_callback, before_tool_callback
    from . import link_repair
except ImportError:
    from retry import RETRY_CONFIG
    from model_check import require_text_model
    from display_image_tool import display_image
    from get_image_links_tool import get_image_links
    from revision_guard import after_tool_callback, before_tool_callback
    import link_repair

try:
    from .prompt import SYSTEM_INSTRUCTION_TEMPLATE
except ImportError:
    from prompt import SYSTEM_INSTRUCTION_TEMPLATE  # direct execution fallback

# Settings (D6): .env (secrets) and config.yaml (settings) fill os.environ without
# overriding it. Deployed containers have no campaign_foundry package; their env
# vars come from the deploy, so a plain load_dotenv() (a no-op there) is enough.
try:
    from campaign_foundry.config import load_settings
except ImportError:
    load_dotenv()
else:
    load_settings(pathlib.Path(__file__).resolve().parent)

logger = logging.getLogger("ai_creative_studio.creative_director")
logger.setLevel(logging.INFO)


class Specialist(NamedTuple):
    """One remote specialist (m6-director design D1)."""

    tool_name: str
    url_env: str
    description: str  # the specialist's own agent-card description (drift-tested)
    summary_line: str  # one-line role for the prompt's available-agents list


# Pipeline order. The URL variables must match cfoundry's URL_ENV, and each
# description must equal the specialist's agent card; tests/test_director.py checks both.
SPECIALISTS: tuple[Specialist, ...] = (
    Specialist(
        "brand_strategist",
        "STRATEGIST_AGENT_URL",
        "Market research and competitive insights",
        "Researches market trends, competitors, and audience insights",
    ),
    Specialist(
        "copywriter",
        "COPYWRITER_AGENT_URL",
        "Expert social media copywriter for creating engaging captions and copy",
        "Writes three Instagram captions from the brief and the research",
    ),
    Specialist(
        "designer",
        "DESIGNER_AGENT_URL",
        "Creative visual designer for generating social media image concepts",
        "Creates one visual concept and one generated image per caption",
    ),
    Specialist(
        "critic",
        "CRITIC_AGENT_URL",
        "Creative critic for reviewing campaign materials and providing constructive feedback",
        "Reviews the captions and images and gives a verdict per item",
    ),
    Specialist(
        "project_manager",
        "PM_AGENT_URL",
        "Project manager that turns an approved campaign into a dated timeline, task list, "
        "budget breakdown and milestones, optionally synced to Notion.",
        "Turns the approved campaign into a dated plan, optionally synced to Notion",
    ),
)

# Compaction summary (m6-director D2, amended in task 8.4): the summary replaces the history,
# so it must keep the latest deliverables word for word, or a later revision, re-review, or
# re-plan has nothing to work from. The only placeholder is {conversation_history}.
COMPACTION_PROMPT = """You compact the history of a Creative Director agent that runs Instagram campaigns by
calling specialist agents. The Director will read your summary INSTEAD of this history, so it
must still be able to revise, re-review, and re-plan the latest work without asking any
specialist to recreate it.

Copy these VERBATIM, character for character, for the LATEST version of each only:
1. The campaign brief, exactly as the user wrote it.
2. The Key Strategic Insights section of the research.
3. The three Instagram captions: each "**Caption N: Title (Register)**" heading, the body, the
   hashtags, and the CTA line.
4. Every designer block: its Concept name, Prompt, Generated (the gs:// URI or the ERROR), and
   Format lines.
5. The last critic verdict's OVERALL ASSESSMENT block, the POSTS and VISUALS scores and
   statuses, and how many revision rounds ran.
6. The project plan, including its Notion Status line.
7. The image links, with their Generated Images header (the link lifetime).
Then, briefly: what the user asked after the campaign and what was done, and any open question.
Leave out superseded versions, progress messages, and the rest of the market research.

{conversation_history}"""


class DeliverableSummarizer(LlmEventSummarizer):
    """Summarizer that also reads tool calls and specialist replies.

    ADK's LlmEventSummarizer formats only text parts, but the captions, designer blocks,
    verdicts, and plan reach the Director as function responses.
    """

    def _format_events_for_prompt(self, events) -> str:
        lines: list[str] = []
        for event in events:
            for part in (event.content.parts if event.content and event.content.parts else []):
                if part.text and not part.thought:
                    lines.append(f"{event.author}: {part.text}")
                elif part.function_call:
                    lines.append(f"{event.author} called {part.function_call.name}")
                elif part.function_response:
                    response = part.function_response.response or {}
                    body = response.get("result", response) if isinstance(response, dict) else response
                    lines.append(f"{part.function_response.name} returned: {body}")
        return "\n".join(lines)


AGENT_CARD_PATH = "/.well-known/agent.json"
NO_SPECIALISTS_TEXT = "No specialist agents configured. Set agent URLs in environment variables."


def build_specialist_tools() -> tuple[list[AgentTool], str]:
    """Return one AgentTool per specialist whose URL is set, and the available-agents text.

    RemoteA2aAgent reads its card on first use, so this makes no network call.
    """
    tools: list[AgentTool] = []
    lines: list[str] = []
    missing: list[str] = []
    for spec in SPECIALISTS:
        url = (os.getenv(spec.url_env) or "").strip().rstrip("/")
        if not url:
            missing.append(spec.url_env)
            continue
        remote = RemoteA2aAgent(
            name=spec.tool_name,
            description=spec.description,
            agent_card=f"{url}{AGENT_CARD_PATH}",
        )
        tools.append(AgentTool(agent=remote))
        lines.append(f"- **{spec.tool_name}**: {spec.summary_line}")
    if missing:
        logger.warning("Specialist URL variables not set (no tool for them): %s", ", ".join(missing))
    return tools, ("\n".join(lines) if lines else NO_SPECIALISTS_TEXT)


def create_creative_director():
    """Create the Creative Director orchestrator and its App.

    Reads the specialist URLs and GEMINI_MODEL from the environment, so they must be
    set before this module is imported (D3 rule 3).
    """
    model = require_text_model()
    specialist_tools, available_agents_text = build_specialist_tools()
    agent_tools = [
        FunctionTool(func=display_image),
        FunctionTool(func=get_image_links),
        *specialist_tools,
    ]

    system_instruction = SYSTEM_INSTRUCTION_TEMPLATE.format(
        available_agents=available_agents_text
    )

    generation_config = types.GenerateContentConfig(
        max_output_tokens=20000,
        temperature=0.2,
        http_options=types.HttpOptions(
            retry_options=RETRY_CONFIG,
            timeout=120_000,  # 120 second timeout for model calls
        ),
    )

    agent = Agent(
        name="creative_director",
        model=model,
        description="Creative Director orchestrator that coordinates specialist agents",
        instruction=system_instruction,
        tools=agent_tools,
        generate_content_config=generation_config,
        # D5: hard cap on revision rounds (see revision_guard.py).
        # D16: signed image links repaired from the tool's own output (see link_repair.py).
        before_tool_callback=[before_tool_callback, link_repair.before_tool_callback],
        after_tool_callback=[after_tool_callback, link_repair.after_tool_callback],
        after_model_callback=link_repair.after_model_callback,
    )

    # Compaction (m6-director design D2): summarise older events with the same model,
    # keeping the latest deliverables verbatim (COMPACTION_PROMPT).
    compaction_config = EventsCompactionConfig(
        summarizer=DeliverableSummarizer(llm=Gemini(model=model), prompt_template=COMPACTION_PROMPT),
        compaction_interval=3,
        overlap_size=1,
    )
    app = App(
        name="creative_director",
        root_agent=agent,
        events_compaction_config=compaction_config,
        plugins=[LoggingPlugin()],
    )
    return agent, app


root_agent, root_app = create_creative_director()
