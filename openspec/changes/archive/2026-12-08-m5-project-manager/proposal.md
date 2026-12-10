# Proposal: M5 — Project Manager and Notion (MCP)

## Why

The Project Manager is still the starter: TODO 1–3 in `agents/project_manager/agent.py` are open, so both branches build an agent with no instruction and no tools. That fails M5 and the rubric's "Skills & MCP Integration" criterion. The explore also found that the starter is unsafe to finish as written:
- the pinned `notion-mcp-server@1.9.1` writes the Notion token to stderr on every failed call;
- the starter logs both database IDs;
- the error callback blames the wrong cause for a 404 and ignores 401, 403 and 409;
- nothing stops the model from overwriting or trashing any page the integration can reach;
- the Director's prompt stops the whole campaign when the PM fails, although the project rule says a PM failure is non-fatal.

Source: the author's explore notes (not published; explore complete 2026-12-08, with probes of the 1.9.1 and 2.6.1 servers).

## What Changes

- **Project Manager agent** (`agents/project_manager/agent.py`):
  - A full instruction (TODO 1), built by a callable instruction so today's date is current on every request (K6). The instruction holds no database IDs.
  - A strict plan format: five sections, ISO dates, 8–12 tasks, fixed owners and statuses, and a budget that sums exactly to the brief.
  - At the revision cap with unapproved work, a "Resolve open review issues" task owned by the Creative Director.
  - A sync-only request (`EXISTING PLAN:`) writes a given plan to Notion without re-planning.
  - Both branches finished (TODO 2, TODO 3) with the decided `description` and a local port default of 8085.
  - Notion is used only when all five values are set: 3 secrets and 2 data source names. Otherwise the agent warns, naming the missing keys, and runs text-only.
  - The startup log names data sources, never IDs (K20).
- **Notion through MCP**:
  - `@notionhq/notion-mcp-server` **2.6.1**, a deliberate move from the course's 1.9.1.
  - Six tools through `tool_filter`; the agent finds the data sources by name.
  - A write guard (`before_tool_callback`):
    - pages may be created only in the configured databases;
    - the body may be written, and properties changed, only on pages created in the same request;
    - no trash or archive, and no content deletion;
    - Notion calls are paced 350 ms apart, with a cap of 30 per request.
  - The error callback gives a recovery hint for 400, 404, 401, 403 and 409 (K15, K16).
  - The server's stderr passes through a redacting pipe (K21).
  - The project page body lists the Generated Images: links marked as expiring, plus their `gs://` URIs.
- **Plan checker** (`src/campaign_foundry/plan.py`, new): validates a plan against the format, with a sync-only mode.
- **Settings and deploy**:
  - Two new `config.yaml` keys for the data source names, with no code default.
  - The deploy forwards the two names to the PM, and stores the three Notion secrets all or none (K18).
  - The PM Dockerfile pins 2.6.1.
- **Creative Director prompt** (`agents/creative_director/prompt.py`), doc-and-test only:
  - STEP 5 sends the decided request shape, pairing each image link with its `gs://` URI.
  - A PM failure continues to the final presentation (K22).
  - The retry wording offers "sync this plan" (preferred) or "re-plan from scratch".
- **`cfoundry agent pm`**: the contract is designed only (`--no-notion`, `--plan`; exit 0 whenever a plan is written). The CLI stub is unchanged.
- **Docs**:
  - a PM how-to guide, with the explore diagram moved and updated;
  - the setup guide's Notion section;
  - the CLI index row;
  - README;
  - `project_context.md` (including K20–K22).

## Capabilities

### New Capabilities

- `project-manager`: the planning specialist. Covers:
  - its request shapes, including the Director's STEP 5 and the sync-only request;
  - the plan format and the plan checker;
  - the instruction and today's date;
  - the Notion switch and the text-only branch;
  - Notion access through MCP: server, tools, discovery by name, the project page body;
  - the write guard, error recovery hints, and stderr redaction;
  - the Director's non-fatal PM step and retry offers;
  - the `cfoundry agent pm` contract (design only);
  - its model configuration and local port.

### Modified Capabilities

- `settings-and-deploy`: adds requirements for:
  - the two Notion data source name settings;
  - the deploy forwarding them to the Project Manager;
  - the deploy storing the Notion secrets all or none (K18).

  No existing requirement changes.

## Impact

- **Code**:
  - `agents/project_manager/agent.py`;
  - `agents/project_manager/Dockerfile` (the 2.6.1 pin);
  - `agents/creative_director/prompt.py`;
  - `src/campaign_foundry/config.py` and `config.example.yaml`;
  - `deploy/deploy_all_specialists.py`;
  - new `src/campaign_foundry/plan.py`.
- **Tests**:
  - new `tests/test_project_manager.py` (offline, plus `live` text, Notion, callback and guard tests);
  - `tests/test_agent_ports.py` (`pm`);
  - `tests/test_director_prompt.py`;
  - `tests/test_deploy.py`;
  - `tests/test_config.py`;
  - fixtures: `tests/fixtures/approved-campaign.md`, `tests/fixtures/plans/`, and `tests/fixtures/notion/` (recorded 2.6.1 responses with IDs replaced).
  - `tests/test_notion.py` is unchanged.
- **External systems**:
  - The live Notion tests write to the owner's real workspace. They clean up after themselves through the API; `CF_KEEP_NOTION_TEST_PAGES=1` keeps the pages.
  - The live runs are text-model calls only; no image is generated.
  - Nothing is deployed.
- **Dependencies**:
  - Node and a global `npm install -g @notionhq/notion-mcp-server@2.6.1` on the developer machine.
  - No new Python dependency.
- **Not in scope**:
  - Director A2A wiring and the end-to-end run (M6);
  - the Cloud Run timeout for the PM (decided in M6 from the live test's timing);
  - longer-lived image links (an M6 option);
  - K19, the server binary on the container user's PATH (an M6 check);
  - implementing the `cfoundry agent` runner;
  - reading Notion back into the plan;
  - any deployment.
