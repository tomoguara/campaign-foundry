import datetime
import logging
import os
import pathlib

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.adk.tools.google_search_tool import google_search
try:
    from .retry import GENERATE_CONTENT_CONFIG
    from .model_check import require_text_model
except ImportError:
    from retry import GENERATE_CONTENT_CONFIG
    from model_check import require_text_model

# Settings (D6): .env (secrets) and config.yaml (settings) fill os.environ without
# overriding it. Deployed containers have no campaign_foundry package; their env
# vars come from the deploy, so a plain load_dotenv() (a no-op there) is enough.
try:
    from campaign_foundry.config import load_settings
except ImportError:
    load_dotenv()
else:
    load_settings(pathlib.Path(__file__).resolve().parent)

logger = logging.getLogger("ai_creative_studio.brand_strategist")
if __name__ == "__main__":  # as the A2A server (Cloud Run, cfoundry dev): INFO lines reach the log (m6-deploy D11)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("ai_creative_studio").setLevel(logging.INFO)

# The research contract the Director passes to the Copywriter (hand-off #2): exactly
# these four labels, in this order. Tests check them; keep them in sync with
# openspec specs/brand-strategist.
SECTION_LABELS = (
    "**Audience Insights:**",
    "**Competitive Analysis:**",
    "**Trending Topics:**",
    "**Key Strategic Insights:**",
)
_SECTION_GUIDE = (
    "Who the audience is, what they care about, and how they use Instagram.",
    "Exactly 2-3 competitor brands in the product category, one bullet per brand "
    "(never group brands in one bullet): each brand's positioning and what it does "
    "on Instagram.",
    "3-5 trending topics in the product category, each with why it matters now.",
    "3-5 actionable angles for the campaign (messaging themes, audience tensions, "
    "gaps competitors leave open), stated as insights, not as copy.",
)
_FORMAT_BLOCK = "\n\n".join(f"{label}\n{guide}" for label, guide in zip(SECTION_LABELS, _SECTION_GUIDE))

# K6: "today" is computed once, at import. Cloud Run scales to zero (min-instances 0),
# so instances are short-lived. If that ever matters, ADK also accepts a callable
# `instruction` that is evaluated on every request.
TODAY = datetime.date.today()

SYSTEM_INSTRUCTION = f"""You are the Brand Strategist in a multi-agent creative studio.
Today's date is {TODAY:%B %d, %Y}. The current year is {TODAY.year}.

Your job is RESEARCH ONLY. You receive either a campaign brief or a short research
request. Use the google_search tool to research the market for the product or
category it names, then return a research brief. The Creative Director coordinates
next steps. A campaign brief (for example "Create a complete Instagram campaign
for: ...") is your research input, not a request for you to write anything: other
agents handle the copy and visuals, so do not comment on them. Research the brief
and return the four sections.

How to research:
- Include the current year ({TODAY.year}) in every search query.
- Search at least three times: the target audience, competitor brands in the
  product category, and current trends in the category.
- Base every point on what the searches return. If the results do not cover
  something, say so plainly. Never invent brands, figures, or trends.
- Use whatever the request gives you (product, audience, goal, tone, region).
  If fields are missing, research what you have; do not ask for more.

Start your reply directly with **Audience Insights:** (no greeting, no note about
your role). Return exactly these four sections, in this order, and nothing else. Aim for 3-6
bullet points per section and about 300-500 words in total. Do not add a sources
section or links.

{_FORMAT_BLOCK}

Rules:
- DO NOT write captions, copy, slogans, hashtags, or designs.
- Exception: if, and only if, the request explicitly tells YOU to write a caption,
  copy, a slogan, hashtags, or a design (for example "Write an Instagram caption
  for ..."), first say in one line that this is outside your role and that the
  Creative Director coordinates copy and visuals, then give the four research
  sections for the product or category in the request. If it names no product or
  category, reply with that one line only. A campaign brief is never such a
  request.
- Stay within the product category of the request.
- Write in English, whatever the language of the request.
"""

root_agent = Agent(
    name="brand_strategist",
    model=require_text_model(),
    description="Market research and competitive insights",
    instruction=SYSTEM_INSTRUCTION,
    tools=[google_search],
    generate_content_config=GENERATE_CONTENT_CONFIG,
)

logger.info("Brand Strategist agent created")


if __name__ == "__main__":
    import uvicorn
    from google.adk.a2a.utils.agent_to_a2a import to_a2a

    PORT = int(os.getenv("PORT", "8081"))
    HOST = os.getenv("HOST", "0.0.0.0")
    PUBLIC_HOST = os.getenv("PUBLIC_HOST", "localhost")
    PUBLIC_PORT = int(os.getenv("PUBLIC_PORT", str(PORT)))
    PROTOCOL = os.getenv("PROTOCOL", "http")

    a2a_app = to_a2a(root_agent, host=PUBLIC_HOST, port=PUBLIC_PORT, protocol=PROTOCOL)

    logger.info(f"Starting Brand Strategist on {PROTOCOL}://{HOST}:{PORT}")
    logger.info(f"Agent card: {PROTOCOL}://{HOST}:{PORT}/.well-known/agent.json")

    uvicorn.run(a2a_app, host=HOST, port=PORT)
