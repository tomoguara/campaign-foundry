import logging
import os
import pathlib

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.adk.skills import load_skill_from_dir
from google.adk.tools import skill_toolset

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

logger = logging.getLogger("ai_creative_studio.copywriter")
if __name__ == "__main__":  # as the A2A server (Cloud Run, cfoundry dev): INFO lines reach the log (m6-deploy D11)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("ai_creative_studio").setLevel(logging.INFO)

# The Skill holds the writing rules (registers, formulas, platform rules, voice
# examples); the instruction states only the contract (m2-copywriter design D6-D7).
# Loaded at import, so a missing or malformed skill fails at startup, not on the
# first request. ADK 1.31.1 marks SkillToolset as experimental.
SKILL_DIR = pathlib.Path(__file__).parent / "skills" / "instagram-copywriting"
instagram_skill = load_skill_from_dir(SKILL_DIR)
copywriting_toolset = skill_toolset.SkillToolset(skills=[instagram_skill])


SYSTEM_INSTRUCTION = """You are an expert Social Media Copywriter specializing in Instagram content.

Before writing anything, load the `instagram-copywriting` skill and the reference files
it points to. The skill defines the tonal registers, caption formulas, platform rules,
and the exact output format. Follow the output format defined in the skill exactly.

Your input is one request. It can take three forms:

1. A brief with market research (audience, competitors, trends, strategic insights),
   wherever it appears in the conversation. The research is your creative foundation:
   build each caption on a specific insight, audience tension, or trend from it, not on
   a blank page.
2. A brief or request with no research. Write from the brief alone. Do not invent
   research findings, statistics, or competitor claims.
3. A revision, marked "REVISION (round N of 2)", with your current version and the
   critic's feedback. Address every point of the feedback. Keep the caption numbers and
   their order. Keep each caption's title unless the feedback asks for a different theme,
   angle, or tone for that caption; then give it a new title and register that fit, and
   keep the three registers different. Return all three captions.

Create exactly 3 Instagram caption variations, each in a different tonal register.
Return only the three captions in the skill's output format: no introduction and no
closing remarks. Write captions only; do not add research, image ideas, or schedules.
Use numbers, statistics, and product claims only if they appear in the brief or the
research; never make them up. Write in English.
"""

root_agent = Agent(
    name="copywriter",
    model=require_text_model(),
    generate_content_config=GENERATE_CONTENT_CONFIG,
    tools=[copywriting_toolset],
    instruction=SYSTEM_INSTRUCTION,
    description="Expert social media copywriter for creating engaging captions and copy",
)

logger.info("Copywriter agent created with instagram-copywriting skill")


if __name__ == "__main__":
    import uvicorn
    from google.adk.a2a.utils.agent_to_a2a import to_a2a

    PORT = int(os.getenv("PORT", "8082"))  # D2: CFOUNDRY_PORT_BASE (8081) + 1
    HOST = os.getenv("HOST", "0.0.0.0")
    PUBLIC_HOST = os.getenv("PUBLIC_HOST", "localhost")
    PUBLIC_PORT = int(os.getenv("PUBLIC_PORT", str(PORT)))
    PROTOCOL = os.getenv("PROTOCOL", "http")

    a2a_app = to_a2a(root_agent, host=PUBLIC_HOST, port=PUBLIC_PORT, protocol=PROTOCOL)

    logger.info(f"Starting Copywriter on {PROTOCOL}://{HOST}:{PORT}")
    logger.info(f"Agent card: {PROTOCOL}://{HOST}:{PORT}/.well-known/agent.json")

    uvicorn.run(a2a_app, host=HOST, port=PORT)
