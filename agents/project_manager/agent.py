"""Project Manager: a dated campaign plan, optionally written to Notion through MCP.

m5-project-manager design D1-D20 (spec project-manager). The text plan is the primary
deliverable and is always returned. With all five Notion values set, the agent also
writes the project and its tasks to two Notion data sources through
@notionhq/notion-mcp-server 2.6.1, behind a write guard that lets it touch only pages
it created in the same request.
"""

import asyncio
import datetime
import json
import logging
import os
import pathlib
import re
import sys
import threading
import time
from typing import Any, TextIO

from google.adk.agents import Agent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from dotenv import load_dotenv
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

logger = logging.getLogger("ai_creative_studio.project_manager")
if __name__ == "__main__":  # as the A2A server (Cloud Run, cfoundry dev): INFO lines reach the log (m6-deploy D11)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("ai_creative_studio").setLevel(logging.INFO)

DESCRIPTION = (
    "Project manager that turns an approved campaign into a dated timeline, task list, "
    "budget breakdown and milestones, optionally synced to Notion."
)

# The five values that switch Notion on (design D7): three secrets from .env, two
# data source names from config.yaml (D9). No defaults: a missing value means text-only.
NOTION_SECRETS = ("NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID")
NOTION_NAMES = ("NOTION_PROJECTS_DATA_SOURCE", "NOTION_TASKS_DATA_SOURCE")
NOTION_KEYS = NOTION_SECRETS + NOTION_NAMES

# The only Notion tools the agent sees (design D10).
NOTION_TOOLS = (
    "API-post-search",
    "API-post-page",
    "API-update-page-markdown",
    "API-patch-page",
    "API-retrieve-a-data-source",
    "API-retrieve-a-page",
)
MCP_COMMAND = "notion-mcp-server"  # @notionhq/notion-mcp-server@2.6.1, installed globally (D8)
MCP_TIMEOUT_S = 30.0

# Write guard limits (design D12): constants, not settings.
PACING_S = 0.35
MAX_NOTION_CALLS = 30

_GUARD = "temp:notion_guard:"  # per-request state, never persisted or shared (D11)


def _today() -> datetime.date:
    """Today's date; a function so tests can freeze it."""
    return datetime.date.today()


def _clock() -> float:
    """The guard's clock; a function so tests can drive the pacing."""
    return time.monotonic()


# --------------------------------------------------------------------------- #
# Instruction (design D6)
# --------------------------------------------------------------------------- #

FORMAT_BLOCK = """**Project Timeline:**
- Strategy: YYYY-MM-DD to YYYY-MM-DD - <one-line scope>
- Creation: YYYY-MM-DD to YYYY-MM-DD - <one-line scope>
- Review: YYYY-MM-DD to YYYY-MM-DD - <one-line scope>
- Launch: YYYY-MM-DD to YYYY-MM-DD - <one-line scope>

**Task List:**
| Task | Owner | Deadline | Status |
| --- | --- | --- | --- |
| <task> | <owner> | YYYY-MM-DD | <status> |

**Budget Breakdown:**
- <Category>: <amount>
- Total: <amount>

**Milestones:**
- YYYY-MM-DD: <checkpoint>

**Notion Status:** <one of the three forms>"""

TEXT_ONLY_STATUS = "Notion not configured - text timeline only"


def _notion_section(projects_name: str, tasks_name: str) -> str:
    return f"""
NOTION
Also write the project and its tasks to Notion with the Notion tools. Their names start
with `API-`: call them directly by name, never wrapped in print() or prefixed with
default_api.

1. Find the data sources with ONE call: API-post-search with
   {{"filter": {{"property": "object", "value": "data_source"}}}}.
   Use the data source titled "{projects_name}" for the project
   and the data source titled "{tasks_name}" for the tasks.
   The result gives each one's id and its columns (properties). Use only ids from tool
   results; never compose an id.
2. Create the project page: API-post-page with
   {{"parent": {{"type": "data_source_id", "data_source_id": "<{projects_name} id>"}}}}.
   Set the title column to "<product> - Instagram campaign - <today's date>" and, where
   such columns exist: the description, the start date (today), the launch date, the
   budget (a number: the Total), and the status (the existing option for planning).
3. After the project page exists, create ALL task pages in ONE step (parallel calls),
   each with the "{tasks_name}" data source as parent: the title is the task; the phase
   select is the task's phase; the owner text is the owner; the deadline date is the
   deadline; the status is the task's status; and the relation to the project is
   {{"relation": [{{"id": "<project page id>"}}]}}.
4. If the request lists Generated Images, write the project page body ONCE with
   API-update-page-markdown, "type": "replace_content",
   "replace_content": {{"new_str": "<markdown>"}}, where the markdown is:
   ## Generated Images
   Links expire N h after the run; the gs:// URI is permanent.
   - <concept name>: [image link (expires N h)](<https link>) - <gs:// URI>
   N is the number of hours in the request's header "Generated Images (links expire N h
   after the run):". If the header is "Generated Images (links are not signed):", the
   note and the label are instead:
   Links are not signed and may not open; the gs:// URI is permanent.
   - <concept name>: [image link (unsigned)](<https link>) - <gs:// URI>
   Never write a link lifetime the request does not state.

Property rules:
- Use only columns, and select or status options, that exist in the schema the search
  returned; write option names exactly.
- Never set a people property.
- Dates are {{"date": {{"start": "YYYY-MM-DD"}}}}.

When a Notion call fails:
- Follow the hint it returns. Retry a failed call at most once.
- A call that returns "Blocked" must not be retried.
- Continue regardless: the text plan is always the deliverable. Say what happened in
  the Notion Status line.

Write your reply only after all Notion calls are done or have failed. On success the
Notion Status line is: Project created: <the project page url from the API-post-page
result>; <n> of <m> tasks created
Nothing follows "tasks created", even when some tasks failed or were blocked.
"""


def get_system_instruction(
    projects_name: str | None = None,
    tasks_name: str | None = None,
    today: datetime.date | None = None,
) -> str:
    """The full instruction; the Notion section only when both names are given."""
    today = today or _today()
    notion = bool(projects_name and tasks_name)
    status_rule = (
        "Notion Status: one line. Only the label is bold; the value after it is plain text, one of:\n"
        f"   - {TEXT_ONLY_STATUS}\n"
        "   - Project created: <page URL>; <n> of <m> tasks created\n"
        "     (nothing after 'tasks created': no note in brackets, even when tasks failed)\n"
        "   - Notion sync failed: <reason>; the text plan above is complete\n"
        "   For example: **Notion Status:** Notion sync failed: integration lacks access; the text plan above is complete"
        if notion
        else "Notion Status: Notion is not configured, so the last line of the plan is exactly this, "
        f"with only the label bold:\n   **Notion Status:** {TEXT_ONLY_STATUS}"
    )
    sync_notion = " and write it to Notion as a new project" if notion else ""
    return f"""You are the Project Manager for Instagram campaigns.

Your role: turn a campaign into a dated project plan: timeline, task list, budget
breakdown, and milestones. Plan only: do not rewrite captions, design images, or review
the work.

Today's date: {today.isoformat()} ({today.strftime("%A")}). Every date in the plan is
counted from today.

YOUR INPUT is one request with these sections:
- CAMPAIGN BRIEF: the brief, verbatim. Its Budget and Timeline drive the plan.
- INSTAGRAM CAPTIONS: the captions.
- VISUAL CONCEPTS: "- Caption N - <concept name> - <Format>" lines.
- REVIEW: the last review's OVERALL ASSESSMENT block.
- Generated Images (links expire N h after the run): "- <concept name>: <https link> - <gs:// URI>"
  lines, where N is the link lifetime in hours stated by the sender. When the links are
  not signed, the header is "Generated Images (links are not signed):" instead.
Every section other than CAMPAIGN BRIEF is optional: plan from what is given, and never
invent captions, concepts, or image links.

SYNC-ONLY REQUESTS: if the request contains an "EXISTING PLAN:" section, do not re-plan.
Return that plan exactly as given, every section and every date unchanged, with only a
new Notion Status line{sync_notion}.

PLAN RULES:
1. Project Timeline: exactly four lines, in this order, for Strategy, Creation, Review,
   and Launch: "- <Phase>: <YYYY-MM-DD> to <YYYY-MM-DD> - <one-line scope>". Strategy
   starts today. Each phase starts on or after the previous phase's end date.
2. The launch date is the Launch phase's end date. If the brief's Timeline says "Launch
   in N days" or "Launch in N weeks", the launch date is today plus that period. If the
   brief has no Timeline, launch 14 days from today and add this exact line after the
   four phases:
   - Assumption: no timeline in the brief; launch set to 14 days from today
3. Task List: a Markdown table with the header "| Task | Owner | Deadline | Status |"
   and 8 to 12 rows. Every deadline is a YYYY-MM-DD date inside one phase and on or
   before the launch date.
4. Owner: exactly one of Brand Strategist, Copywriter, Designer, Critic, Project
   Manager, Creative Director, Marketer. Use Marketer for human steps: approving,
   scheduling, publishing, and monitoring.
5. Status: exactly one of Not started, In progress, Done. Work already done when you
   run (research, captions, images, review) is Done.
6. If the REVIEW says "All Approved: NO", add this row, with a deadline in the Review
   phase, and never describe that work as approved:
   | Resolve open review issues | Creative Director | <date> | Not started |
7. Budget Breakdown: one line per category, "- <Category>: <amount>", then
   "- Total: <amount>". Write amounts in the brief's currency, like $1,500, with no
   percentages or notes. Choose round figures so the categories add up EXACTLY to the
   Total, and the Total equals the brief's Budget. If the brief has no budget, the
   section is the single line: Not specified in the brief
8. Milestones: 3 to 5 lines, "- <YYYY-MM-DD>: <checkpoint>", each dated on a phase end
   date or the launch date.
9. {status_rule}

Write the complete plan: it is the primary deliverable. Return only the format below:
no introduction and no closing remarks. Write in English.

{FORMAT_BLOCK}
{_notion_section(projects_name, tasks_name) if notion else ""}"""


def make_instruction_provider(projects_name: str | None = None, tasks_name: str | None = None):
    """A callable instruction, evaluated per request so today's date is current (K6)."""

    def provide(_ctx: ReadonlyContext) -> str:
        return get_system_instruction(projects_name, tasks_name, today=_today())

    return provide


# --------------------------------------------------------------------------- #
# Reply normalisation (design D21)
# --------------------------------------------------------------------------- #

_STATUS_LINE = re.compile(r"^\s*\**\s*Notion Status\s*:?\s*\**\s*:?\s*(.*?)\s*$")
_REPEATED_LABEL = re.compile(r"Notion Status\s*:\s*")
_CREATED_TAIL = re.compile(r"^(Project created: \S+; \d+ of \d+ tasks created)\b.+$")


def normalize_status_line(text: str) -> str:
    """Rewrite any Notion Status line as `**Notion Status:** <value>`, with no bold in the value.

    The model sometimes bolds the whole line or the value, or repeats the label (found
    in task 7.1), or adds a note after "tasks created" such as "(database access
    blocked)" (m6-deploy D20); the plan contract has only the label bold and nothing
    after "tasks created". Every other line is left as it is.
    """
    lines = text.split("\n")
    for i, line in enumerate(lines):
        match = _STATUS_LINE.match(line)
        if match:
            value = match[1].replace("**", "").strip()
            while (repeat := _REPEATED_LABEL.match(value)):  # the label written twice (7.1)
                value = value[repeat.end():].strip()
            value = _CREATED_TAIL.sub(r"\1", value)  # a trailing note after "tasks created" (D20)
            lines[i] = f"**Notion Status:** {value}"
    return "\n".join(lines)


def normalize_reply(callback_context: Any, llm_response: Any) -> Any:
    """after_model_callback: normalise the Notion Status line in a text reply; else no change."""
    content = getattr(llm_response, "content", None)
    if not content or not content.parts:
        return None
    changed = False
    for part in content.parts:
        if part.text and "Notion Status" in part.text:
            fixed = normalize_status_line(part.text)
            changed = changed or fixed != part.text
            part.text = fixed
    return llm_response if changed else None


# --------------------------------------------------------------------------- #
# Notion responses
# --------------------------------------------------------------------------- #


def _norm(notion_id: Any) -> str:
    return str(notion_id or "").replace("-", "").lower()


def _body(tool_response: Any) -> dict | None:
    """The Notion JSON inside an MCP tool result, or None."""
    if not isinstance(tool_response, dict):
        return None
    content = tool_response.get("content") or [{}]
    try:
        data = json.loads(content[0].get("text", ""))
    except (TypeError, ValueError, AttributeError, IndexError):
        return None
    return data if isinstance(data, dict) else None


def _arg(value: Any) -> Any:
    """Tool arguments may arrive as JSON strings; decode those."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


# --------------------------------------------------------------------------- #
# Error recovery hints (design D13: K15, K16 fixed; K17 not a defect)
# --------------------------------------------------------------------------- #

HINTS = {
    400: "Re-read the columns with API-retrieve-a-data-source, fix or drop that property, and retry once.",
    404: (
        "Either the ID is wrong (use an ID from an earlier tool result, never one you composed) "
        "or the page or data source is not shared with the integration. Retry once; if it fails "
        "again, stop Notion calls and say in Notion Status that the integration may not be shared."
    ),
    401: "The Notion token is invalid. Stop all Notion calls and report 'Notion token invalid' in Notion Status.",
    403: "The integration lacks access. Stop all Notion calls and report 'integration lacks access' in Notion Status.",
    409: "Retry once.",
}


def handle_notion_error(
    tool: BaseTool,
    args: dict,
    tool_context: ToolContext,
    tool_response: dict,
) -> dict | None:
    """Turn a Notion error into a recovery hint; anything else passes through unchanged."""
    if not tool.name.startswith("API-"):
        return None
    data = _body(tool_response)
    if not data or data.get("object") != "error" or data.get("status") not in HINTS:
        return None
    status, code, message = data["status"], data.get("code", ""), data.get("message", "")
    logger.warning("Notion %s (%s) on %s: injecting recovery hint", status, code, tool.name)
    return {
        "content": [{
            "type": "text",
            "text": f"Notion {status} ({code}) on {tool.name}: {message}\n\n{HINTS[status]}",
        }]
    }


# --------------------------------------------------------------------------- #
# Write guard (design D11, D12)
# --------------------------------------------------------------------------- #


def _blocked(reason: str) -> dict:
    return {"error": f"Blocked: {reason}. Do not retry this call."}


class NotionGuard:
    """Before-tool guard and after-tool recorder for the Notion tools.

    Every rule holds whatever the model does: pages are created only in the configured
    databases; the body and properties change only on pages created in this request;
    nothing is trashed, archived, or deleted; calls are paced and capped. State lives in
    per-request `temp:` keys, so requests never share it.
    """

    def __init__(self, project_database_id: str, tasks_database_id: str) -> None:
        self._databases = {_norm(project_database_id), _norm(tasks_database_id)}

    # -- per-request state ------------------------------------------------- #

    @staticmethod
    def _get(ctx: ToolContext, key: str, default: Any) -> Any:
        value = ctx.state.get(_GUARD + key)
        return default if value is None else value

    @staticmethod
    def _set(ctx: ToolContext, key: str, value: Any) -> None:
        ctx.state[_GUARD + key] = value

    # -- before ------------------------------------------------------------ #

    async def before_tool(self, tool: BaseTool, args: dict, tool_context: ToolContext) -> dict | None:
        if not tool.name.startswith("API-"):
            return None
        calls = self._get(tool_context, "calls", 0) + 1
        self._set(tool_context, "calls", calls)
        logger.info("Notion tool call %d: %s", calls, tool.name)  # the name only: no arguments, IDs or token
        if calls > MAX_NOTION_CALLS:
            return _blocked(
                f"this request reached the limit of {MAX_NOTION_CALLS} Notion calls; "
                "stop Notion calls and report in Notion Status"
            )
        reason = self._check(tool.name, args, tool_context)
        if reason:
            logger.warning("Notion guard blocked %s: %s", tool.name, reason)
            return _blocked(reason)
        await self._pace(tool_context)
        return None

    async def _pace(self, ctx: ToolContext) -> None:
        last = self._get(ctx, "last_call", None)
        now = _clock()
        if last is not None and now - last < PACING_S:
            await asyncio.sleep(PACING_S - (now - last))
        self._set(ctx, "last_call", _clock())

    def _check(self, name: str, args: dict, ctx: ToolContext) -> str | None:
        created = set(self._get(ctx, "created", []))
        if name == "API-post-page":
            return self._check_parent(_arg(args.get("parent")), ctx)
        if name == "API-update-page-markdown":
            if args.get("type") != "replace_content":
                return "only type replace_content is allowed"
            content = _arg(args.get("replace_content"))
            if isinstance(content, dict) and content.get("allow_deleting_content"):
                return "allow_deleting_content is not allowed"
            if _norm(args.get("page_id")) not in created:
                return "this page was not created in this request"
            return None
        if name == "API-patch-page":
            if args.get("in_trash") or args.get("archived"):
                return "pages are never trashed or archived by the agent"
            if _norm(args.get("page_id")) not in created:
                return "this page was not created in this request"
            return None
        if name in NOTION_TOOLS:
            return None  # read-only tools
        return "this Notion tool is not available"

    def _check_parent(self, parent: Any, ctx: ToolContext) -> str | None:
        if not isinstance(parent, dict):
            return "the parent must be a data source from the search result"
        if parent.get("database_id"):
            if _norm(parent["database_id"]) in self._databases:
                return None
            return "pages may be created only in the configured databases"
        source = _norm(parent.get("data_source_id"))
        mapped = self._get(ctx, "sources", {}).get(source)
        if mapped is None:
            return "unknown data source; find it with API-post-search first"
        if mapped not in self._databases:
            return "pages may be created only in the configured databases"
        return None

    # -- after (recorder; always returns None) ---------------------------- #

    def after_tool(self, tool: BaseTool, args: dict, tool_context: ToolContext, tool_response: Any) -> None:
        data = _body(tool_response)
        if data is None or data.get("object") == "error":
            return None
        sources = [data] if data.get("object") == "data_source" else [
            r for r in data.get("results", []) if isinstance(r, dict) and r.get("object") == "data_source"
        ]
        if sources:
            known = dict(self._get(tool_context, "sources", {}))
            for source in sources:
                parent = source.get("parent") or {}
                if parent.get("database_id"):
                    known[_norm(source.get("id"))] = _norm(parent["database_id"])
            self._set(tool_context, "sources", known)
        if tool.name == "API-post-page" and data.get("object") == "page" and data.get("id"):
            created = list(self._get(tool_context, "created", []))
            created.append(_norm(data["id"]))
            self._set(tool_context, "created", created)
        return None


# --------------------------------------------------------------------------- #
# MCP server stderr redaction (design D14, K21)
# --------------------------------------------------------------------------- #

BEARER = re.compile(r"Bearer\s+\S+")


def redact(line: str, secrets: list[str]) -> str:
    """Remove bearer tokens and every secret (IDs with and without hyphens) from a line."""
    line = BEARER.sub("Bearer [REDACTED]", line)
    for secret in secrets:
        if not secret:
            continue
        for form in {secret, secret.replace("-", "")}:
            line = re.sub(re.escape(form), "[REDACTED]", line, flags=re.I)
    return line


def redacting_errlog(secrets: list[str], sink: TextIO | None = None) -> TextIO:
    """A writable file whose lines reach ``sink`` (stderr) only after redaction.

    It is a real pipe, because the MCP server subprocess writes to its file descriptor.
    """
    read_fd, write_fd = os.pipe()
    out = sink or sys.stderr

    def pump() -> None:
        with os.fdopen(read_fd, "r", encoding="utf-8", errors="replace") as reader:
            for line in reader:
                out.write(redact(line, secrets))
                out.flush()

    threading.Thread(target=pump, name="notion-mcp-stderr", daemon=True).start()
    return os.fdopen(write_fd, "w", buffering=1, encoding="utf-8")


# --------------------------------------------------------------------------- #
# Agent construction (design D7)
# --------------------------------------------------------------------------- #


def const_to_enum(schema: Any) -> Any:
    """Rewrite every JSON Schema ``const: X`` as the equivalent ``enum: [X]``.

    ADK 1.31.1 cannot convert ``const`` into a Gemini function declaration, and
    notion-mcp-server 2.6.1's API-post-page uses it in ``parent`` (design D10).
    """
    if isinstance(schema, list):
        return [const_to_enum(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out = {key: const_to_enum(value) for key, value in schema.items() if key != "const"}
    if "const" in schema:
        out["enum"] = [schema["const"]]
        if "type" not in out and isinstance(schema["const"], str):
            out["type"] = "string"
    return out


def _notion_toolset(token: str, secrets: list[str]):
    from google.adk.tools.mcp_tool import McpToolset, StdioConnectionParams
    from mcp import StdioServerParameters

    class NotionToolset(McpToolset):
        """McpToolset whose tool schemas ADK can turn into Gemini declarations."""

        async def get_tools(self, readonly_context=None):
            tools = await super().get_tools(readonly_context)
            for tool in tools:
                mcp_tool = getattr(tool, "_mcp_tool", None)
                if mcp_tool is not None and mcp_tool.inputSchema:
                    mcp_tool.inputSchema = const_to_enum(mcp_tool.inputSchema)
            return tools

    server_params = StdioServerParameters(
        command=MCP_COMMAND,
        env={"NOTION_TOKEN": token, "PATH": os.environ.get("PATH", "")},
    )
    return NotionToolset(
        connection_params=StdioConnectionParams(server_params=server_params, timeout=MCP_TIMEOUT_S),
        tool_filter=list(NOTION_TOOLS),
        errlog=redacting_errlog(secrets),
    )


def create_project_manager_agent():
    """Create the Project Manager agent, with Notion MCP when all five values are set."""
    values = {key: os.getenv(key) or "" for key in NOTION_KEYS}
    missing = [key for key, value in values.items() if not value]
    common = dict(
        name="project_manager",
        model=require_text_model(),
        description=DESCRIPTION,
        generate_content_config=GENERATE_CONTENT_CONFIG,
        after_model_callback=normalize_reply,
    )

    if missing:
        if len(missing) == len(NOTION_KEYS):
            logger.warning("Notion not configured: running without Notion integration")
        else:
            logger.warning(
                "Notion partly configured, missing %s: running without Notion integration",
                ", ".join(missing),
            )
        return Agent(instruction=make_instruction_provider(), **common)

    projects_name = values["NOTION_PROJECTS_DATA_SOURCE"]
    tasks_name = values["NOTION_TASKS_DATA_SOURCE"]
    logger.info("Notion configured (data sources: %s, %s)", projects_name, tasks_name)
    guard = NotionGuard(values["NOTION_PROJECT_DATABASE_ID"], values["NOTION_TASKS_DATABASE_ID"])
    secrets = [values[key] for key in NOTION_SECRETS]
    return Agent(
        instruction=make_instruction_provider(projects_name, tasks_name),
        tools=[_notion_toolset(values["NOTION_TOKEN"], secrets)],
        before_tool_callback=guard.before_tool,
        after_tool_callback=[guard.after_tool, handle_notion_error],
        **common,
    )


root_agent = create_project_manager_agent()
logger.info("Project Manager agent created")


def build_a2a_app(agent, *, host: str, port: int, protocol: str = "http"):
    """``to_a2a`` for an agent with a callable instruction (design D6, found in task 7.2).

    ADK 1.31.1's agent-card builder needs a string instruction, so the card is built
    from a copy with no instruction (its description is then exactly DESCRIPTION),
    while requests run on the real agent, whose instruction is evaluated per request.
    """
    from google.adk.a2a.utils.agent_to_a2a import to_a2a
    from google.adk.artifacts import InMemoryArtifactService
    from google.adk.auth.credential_service.in_memory_credential_service import InMemoryCredentialService
    from google.adk.memory import InMemoryMemoryService
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService

    async def create_runner() -> Runner:
        return Runner(
            app_name=agent.name,
            agent=agent,
            artifact_service=InMemoryArtifactService(),
            session_service=InMemorySessionService(),
            memory_service=InMemoryMemoryService(),
            credential_service=InMemoryCredentialService(),
        )

    card_agent = agent.model_copy(update={"instruction": ""})
    return to_a2a(card_agent, host=host, port=port, protocol=protocol, runner=create_runner)


if __name__ == "__main__":
    import uvicorn

    PORT = int(os.getenv("PORT", "8085"))
    HOST = os.getenv("HOST", "0.0.0.0")
    PUBLIC_HOST = os.getenv("PUBLIC_HOST", "localhost")
    PUBLIC_PORT = int(os.getenv("PUBLIC_PORT", str(PORT)))
    PROTOCOL = os.getenv("PROTOCOL", "http")

    a2a_app = build_a2a_app(root_agent, host=PUBLIC_HOST, port=PUBLIC_PORT, protocol=PROTOCOL)

    logger.info(f"Starting Project Manager on {PROTOCOL}://{HOST}:{PORT}")
    logger.info(f"Agent card: {PROTOCOL}://{HOST}:{PORT}/.well-known/agent.json")

    uvicorn.run(a2a_app, host=HOST, port=PORT)
