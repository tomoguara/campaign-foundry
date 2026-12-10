# Design: M5 — Project Manager and Notion (MCP)

Decisions D1–D21 (D21 added during the apply) are numbered for this change only, separately from the project-level D1–D6 in `docs/design-docs/project_context.md` and from m4-critic's D1–D27 (cited as "m4-critic Dn"). The discussion is recorded in the author's explore notes (not published; explore complete 2026-12-08); its explore labels [A]–[M] are given after each decision.

## Context

See proposal.md for motivation. Current state:
- **`agents/project_manager/agent.py`** is the starter. It has:
  - the D6 settings block;
  - `handle_notion_error` (400/404 only, with a 404 rewrite that always blames "a database ID passed as page_id");
  - a Notion section written for the 1.9.1 server, with the database IDs embedded in it;
  - a three-variable switch, and a log line that prints both IDs.

  TODO 1–3 are open; `__main__` defaults `PORT` to 8080.
- **The Dockerfile** installs `@notionhq/notion-mcp-server@1.9.1` globally as root, then switches to `appuser`.
- **The deploy** stores Notion secrets when the token and the projects ID are set, treating the tasks ID as optional (K18).
- **The Director** (`prompt.py`):
  - STEP 5 calls `get_image_links`, which returns `{concept, url}` only, and sends "complete campaign details" under "Generated Images";
  - it says `IF ERROR: Report and STOP`, against project context §5.2's "PM failure: non-fatal" (K22).
- **The owner's Notion**: two databases, Projects and Tasks, each holding one data source of the same name. The columns and options are in the explore doc §7.

Verified by probes during the explore (2026-12-08, through ADK 1.31.1, IDs and the token masked):
- **The 1.9.1 server**:
  - Errors come back with `isError: false` and Notion's JSON in `content[0].text`, the shape the callback parses (K17 is not a defect).
  - Both 404 causes (wrong ID, not shared) give the identical message (K15).
  - An unknown property gives a 400 phrased as relation sub-fields.
  - On every failed call it writes the raw request, **including `Authorization: Bearer <token>`** and the database IDs, to stderr. ADK's `McpToolset` forwards that stderr to the agent's own stderr by default (K21).
- **The 2.6.1 server** (npm latest):
  - 24 tools built on data sources; the same error shape; a clear 400 ("X is not a property that exists").
  - No token, ID, or "Bearer" on stderr.
  - `API-post-search` filtered to data sources finds "Projects" by name, returning the data source ID, its columns, and `parent.database_id`, which equals the configured ID.
  - Every tool schema carries a large shared `$defs` block (about 5.8k characters for `update-page-markdown`).
- **Markdown check** (one test page, then moved to trash):
  - `API-update-page-markdown` with `replace_content` writes a whole body exactly;
  - `insert_content` appends, but is deprecated in 2.6.1.
- **ADK 1.31.1**: it awaits async tool callbacks and accepts a list of callbacks; `McpToolset` takes an `errlog` stream; a callable instruction is evaluated per request and skips `{name}` state injection.

## Goals / Non-Goals

**Goals:**
- A plan that is checkable like the Critic's verdict, and is always returned.
- Notion writes that cannot touch anything the agent did not create in the same request, whatever the model does.
- No Notion secret, including the database IDs, in prompts, logs, or source.
- A Notion failure that never costs the user the campaign or the plan, with a retry that keeps the plan they saw.

**Non-Goals:**
- Resuming a partially written Notion project (a retry creates a new one).
- Reading Notion back into the plan; two-way sync.
- Deduplicating projects across runs.
- Choosing the Cloud Run timeout (M6, from the live timing).
- Longer-lived image links (an M6 option, decided with the Director's `get_image_links` call).

## Decisions

### D1 — One new capability, `project-manager`, plus a `settings-and-deploy` delta [M]
`project-manager` holds the plan contract, the agent, the Notion behaviour, and the Director's STEP 5 wording, as `critic` holds the Director's request shapes for STEP 4 (m4-critic D15). `settings-and-deploy` gains three ADDED requirements: the name settings, their forwarding, and K18. No existing requirement changes.
- *Alternative*: a separate `notion-sync` spec. Rejected: the Notion behaviour exists only for this agent.

### D2 — The request shape [J]
Five sections:
- `CAMPAIGN BRIEF:` (verbatim, because Budget and Timeline drive the plan);
- `INSTAGRAM CAPTIONS:`;
- `VISUAL CONCEPTS:` (`- Caption N - <concept> - <Format>`);
- `REVIEW:` (the last OVERALL ASSESSMENT block);
- `Generated Images (links expire one hour after the run):` (`- <concept>: <https link> - <gs:// URI>`).

The Designer's full blocks are not sent: the PM plans the work, it does not need image prompts. Every section but the brief is optional, and nothing missing is invented.

### D3 — Unapproved work at the revision cap [B]
With `All Approved: NO`, the PM plans as normal and adds `Resolve open review issues | Creative Director | <Review date> | Not started`. This keeps project D5's rule "never describe unapproved work as approved", and gives the open issues an owner.
- *Alternatives*: plan silently (hides the state), or refuse (loses a useful plan).

### D4 — A strict plan format with a checker, `src/campaign_foundry/plan.py` [A], [H]
The rules are the spec's plan-format requirements. Why strict:
- a plan is mostly mechanical, so the model can meet it;
- the rubric's top tier rewards contract tests;
- a checker makes the live tests and the CLI's exit 1 meaningful.

`plan.py` mirrors `verdict.py`:
- `parse_plan(text)` → sections, phases, tasks, budget lines, milestones, and the Notion Status line;
- `plan_problems(plan, *, brief=None, today=None, existing=None)` → a list of messages. `brief` enables the launch-period and budget checks, `today` the start-date check, and `existing` sync-only mode.

The budget sum is exact: the model can choose round figures that add up, and a wrong total is exactly what a checker should catch.
- *Alternative*: headings only. Rejected: nothing would catch a broken plan.

### D5 — Sync-only requests [K2]
A request with `EXISTING PLAN:` makes the PM copy the plan verbatim, write it to Notion as a new project, and change only Notion Status. This is the preferred Notion retry, because the plan the user saw is the plan that reaches Notion. The full re-run stays available, since it is simply the normal request. In sync-only mode `plan_problems` skips the today and launch-period checks (the dates stay as written) and compares every other section with `existing`.
- *Alternative*: resume the partial project. Rejected: it needs edits to an earlier request's pages, which D11 forbids.

### D6 — The instruction is a callable, without IDs [I], [C]
`instruction=get_system_instruction`, a function of the context, is evaluated per request. This fixes K6, and lets tests freeze the date. It states `Today's date: YYYY-MM-DD (Weekday)`, the plan rules, the format block (quoted verbatim in the tests), "plan only", and English only.

The Notion section is appended only on the Notion branch and is rewritten for 2.6.1:
- the data source **names** from the settings, never IDs;
- one `API-post-search` filtered to data sources, to find both data sources and their columns;
- the project page first, then all task pages in one step;
- the body written once with `replace_content`;
- existing options only, and no people property;
- "retry once" per failed call, the hints are binding, and the reply is written after all Notion calls.

The 1.9.1 relation-retry rule is dropped, because 2.6.1's 400 names the real property.

### D7 — The Notion switch: five values, warn on partial, log names only [I], [D]
- **The switch**: Notion is on only with the token, both database IDs, and both data source names. With none set, the agent logs the existing "not configured" line. With some set, it warns, naming the missing keys (never values), and runs text-only.
- **K20**: the configured log line becomes `Notion configured (data sources: <projects>, <tasks>)`.
- **The IDs** stay in `.env` for three jobs: the switch, the guard's allow-list (D11), and the tests.

### D8 — `@notionhq/notion-mcp-server` 2.6.1, a deliberate deviation from the course [C]
The course pins 1.9.1. 2.6.1 is chosen on the probe evidence:
- 1.9.1 leaks the token to stderr;
- 1.9.1's 400 messages mislead;
- 2.6.1 supports discovery by name, which keeps IDs out of the prompt.

The cost: the provided Notion section and the relation rule are rewritten, and the error shapes the callback relies on are re-verified (they are unchanged). The launch command stays the fixed binary `notion-mcp-server`, installed with `npm install -g @notionhq/notion-mcp-server@2.6.1` locally and in the Dockerfile, so the probes hold for both. The connection timeout stays 30 s (startup measured at about 1 s).
- *Alternatives*: stay on 1.9.1 with IDs in the prompt and K21 as the only protection; or 2.6.1 with IDs in the prompt.

### D9 — Data source names are settings, with no code default [D]
`notion.projects_data_source` → `NOTION_PROJECTS_DATA_SOURCE`, and `notion.tasks_data_source` → `NOTION_TASKS_DATA_SOURCE`, are added to `KEY_TO_ENV`. `config.example.yaml` ships `Projects` / `Tasks`. The comment in `config.py` changes from "Secrets (NOTION_*) are deliberately absent" to name the token and database IDs.

No code default: a missing name means Notion is off (D7), so the names live in exactly one place. A code default is the K2 class of drift.
- *Alternative*: fixed names in the instruction. Rejected by the owner: it hardcodes workspace facts in code.

### D10 — Six tools through `tool_filter` [E]
`API-post-search`, `API-post-page`, `API-update-page-markdown`, `API-patch-page`, `API-retrieve-a-data-source`, `API-retrieve-a-page`. Why this set:
- fewer schemas per call, since each carries the large `$defs`;
- no destructive tools (delete, move, data-source update or create);
- no user or comment tools.

**Amendment (apply, 2026-12-08, owner-approved)**: the first live run showed that ADK 1.31.1 cannot turn 2.6.1's `API-post-page` input schema into a Gemini function declaration. Its `parent` field uses JSON Schema `const` inside `oneOf`, and ADK's converter rejects `const`. The other five tools, and all of 1.9.1's, convert as-is; the explore probes never built declarations, so they missed it.

The toolset is therefore a small `McpToolset` subclass whose `get_tools` rewrites every `const: X` as the equivalent `enum: [X]` (adding `type: string` for string values) before ADK builds the declarations. This is tested offline against the recorded schema (`tests/fixtures/notion/post-page-input-schema.json`), and end to end by the live Notion tests.
- *Alternatives*:
  - revert to 1.9.1: reopens D8;
  - upgrade google-adk: project-wide, out of scope;
  - ADK's experimental `JSON_SCHEMA_FOR_FUNC_DECL` feature: global and experimental.

### D11 — The write guard, a `before_tool_callback` [C], [E]
An async callback that runs before every `API-*` call:
- **`API-post-page`**: the parent `data_source_id` must map to a configured database ID. The map is built by the after-tool side from search and retrieve responses (`data_source.id` → `parent.database_id`).
- **`API-update-page-markdown`**: `type` must be `replace_content`, `allow_deleting_content` must not be true, and the `page_id` must have been created in this request.
- **`API-patch-page`**: the `page_id` must have been created in this request, and `in_trash` and `archived` must not be set.

Created page IDs are recorded from successful `post-page` responses in `temp:` state, which is per request (the mechanism the Director's revision guard uses, project D5). Under `to_a2a` one process serves many requests, so the record must not live in the process.

A blocked call returns `{"error": "Blocked: <reason>. Do not retry this call."}` without reaching Notion. The guard compares the IDs, which are present in Notion's responses either way; it never puts them into the prompt.
- *Alternative*: swap aliases for real IDs in tool arguments and responses. Rejected: more glue, harder debugging, and the IDs are not credentials.

### D12 — Pacing and a call cap in the guard [G]
The guard spaces Notion calls at least 350 ms apart (Notion's limit is about 3 requests per second), using `asyncio.sleep` against the time of the previous call, held per request. It counts calls per request and blocks every call after the 30th with "stop and report in Notion Status". A normal run needs about 14 calls.

Both values are module constants, not settings. Prevention is chosen over recovering from 429, because the model cannot wait on its own.

### D13 — Recovery hints: K15 and K16 fixed, K17 confirmed safe [G]
`handle_notion_error` keeps its shape (`content[0].text` JSON, `API-*` tools only) and maps:
- **400**: Notion's message, plus re-read the columns with `API-retrieve-a-data-source`, fix or drop the property, and retry once.
- **404**: both causes (a wrong ID, which should come from an earlier tool result, or a missing share), retry once, then stop and report.
- **401 / 403**: stop all Notion calls and report.
- **409**: retry once.
- Anything else passes through.

It runs in a list of after-tool callbacks, beside the recorder from D11.

### D14 — The MCP server's stderr is redacted (K21)
`McpToolset(errlog=…)` gets the write end of an `os.pipe()`; it must be a real file descriptor, because the subprocess writes to it directly. A daemon thread reads the read end line by line, removes `Bearer \S+`, the token, and both database IDs (with and without hyphens), and writes the result to `sys.stderr`.

This is a safeguard: 2.6.1 showed no leak, but the probes covered only four error paths. It is tested offline with a synthetic 1.9.1-style dump.
- *Alternative*: `/dev/null`. Rejected: it loses the server's diagnostics.

### D15 — Generated Images on the project page [F]
One `replace_content` call on the new project page writes:
- the heading `## Generated Images`;
- the line `Links expire one hour after the run; the gs:// URI is permanent.`;
- one bullet per image: `- <concept>: [image link (expires 1 h)](<url>) - <gs:// URI>`.

The links are honest about expiring, and the URIs are durable.
- *Alternatives*: longer-lived signed URLs (M6, a change to `get_image_links`); uploading images (no upload tool; custom code).

### D16 — Director STEP 5: the request shape, K22, and the retry offers [J], [K2]
Doc-and-test only. STEP 5:
- sends the D2 shape with one example;
- pairs each `get_image_links` entry with the `gs://` URI and `Format:` from the Designer's blocks.

**K22**: `IF ERROR: Report and STOP` becomes "report the error, continue to FINAL, write `Project Timeline: not available — <error>` in that section, and offer to retry the timeline". The general STOP rule gains "except the Project Manager step (non-fatal)".

**Retry wording**: for a Notion sync failure, offer "Sync this plan to Notion" (the shown plan as `EXISTING PLAN:`, preferred) or "Re-plan from scratch". For a PM failure, offer the full re-run. Call `get_image_links` again first when more than an hour has passed.

The phrases are tested in `tests/test_director_prompt.py`. The A2A wiring is M6.

### D17 — `cfoundry agent pm` contract (design only) [K], [K2]
- **Input**: `--brief/-b` xor `--brief-file/-f` (`-` = stdin); optional `--captions/-c`, `--design/-d` (concept names, formats, `gs://` URIs), `--verdict/-v` (the OVERALL block).
- **Modes**: `--no-notion` forces text-only. `--plan PATH` runs sync-only; combined with `--no-notion` it is exit 2.
- **Output**: the plan on stdout. Links are `gs://` URIs only (signing stays the Director's).
- **Diagnostics**: `--verbose` on stderr (model, session, each Notion call with status and duration, guard blocks, never IDs). `plan.py` warnings on stderr.
- **Exit codes**: 0 when a checker-clean plan is written, whatever Notion did; 1 on a runtime failure or a rejected plan; 2 on a usage error.
- **Deferred**: `--json`.

A distinct exit code for a Notion failure was rejected: the plan is the deliverable, and Notion Status carries the result.

### D18 — The deploy: K18 and forwarding the names [D], [M]
- **K18**: `setup_notion_secrets` stores secrets only when all three are set. With one or two set, it warns, naming the missing variables, and stores none. The deploy branch for `project-manager` uses the same rule.
- **The names**: `NOTION_PROJECTS_DATA_SOURCE` and `NOTION_TASKS_DATA_SOURCE` are appended to `--set-env-vars` for `project-manager` only.
- **The Dockerfile pin** moves to 2.6.1.
- **K19** (the binary on `appuser`'s PATH) is checked in M6 with a local container build.

### D19 — Verification and cleanup [L]
- **Offline**:
  - `plan.py` goldens and drift cases, including sync-only;
  - every guard rule with a fake tool context, including pacing (with a patched clock) and the cap;
  - the hints against recorded 2.6.1 responses in `tests/fixtures/notion/` (IDs replaced);
  - the K21 filter;
  - the config keys;
  - the switch, the partial warning, and K20;
  - a frozen date;
  - the instruction phrases and `tool_filter`;
  - port 8085;
  - Director phrases;
  - the deploy (K18, names);
  - no `NOTION_*` value in tracked files.
- **Live** (`-m live`):
  - text, with Notion off: `plan.py` clean on the first try, $3,000, today + 14;
  - Notion: a project, 8–12 linked tasks with valid options, the D15 body, and Notion Status naming the page; then a sync-only run creates a second project with identical sections; the run time is recorded;
  - callback: the real 2.6.1 server, no model (404, 400);
  - guard: a bogus `NOTION_TASKS_DATABASE_ID` blocks the task writes, and the plan is complete.
- **Cleanup**: the tests move their pages to trash through the API directly. They find them from the Notion Status URL and the tasks through the Project relation, then sweep the pages the integration created since the test started. `CF_KEEP_NOTION_TEST_PAGES=1` keeps them. Agent-created pages get no `[cf-test]` prefix.

### D20 — Docs [M]
- `docs/how-to-guide/how-to-use-the-project-manager.md`, in the seven-part structure. It covers both branches, installing 2.6.1, the names and expected columns, reading a plan, the two retry paths, cleanup, deleting agent pages in the Notion UI, and the planned CLI.
- The explore diagram moves to `docs/how-to-guide/images/pm-data-flow.{puml,png}`.
- The setup guide's Notion section, the CLI index `pm` row, and the README.
- `project_context.md`: §2.4 #6–#7, §2.5, §4.5, §5.2, §7.2 (K6, K15–K22), §9.2, §10.

### D6 amendment — the A2A card with a callable instruction (found in task 7.2)
ADK 1.31.1's agent-card builder needs a string instruction, so `to_a2a(root_agent)` failed at startup ("expected string or bytes-like object, got 'function'"). `build_a2a_app()` passes `to_a2a` a copy of the agent with no instruction, used only for the card (whose description is then exactly the `DESCRIPTION`), and a runner on the real agent, so requests still get today's date. An offline test starts the app and reads the card.

### D21 — The Notion Status line is normalised in code (added during the apply, 2026-12-08)
In the 7.1 live runs the model bolded part of the Notion Status line in 2 of 4 text-only runs (`**Notion Status: Notion not configured - text timeline only**`, and `**Notion Status:** **Notion not configured** - text timeline only`), even after the instruction quoted the whole line. The rest of each plan was valid. The owner chose to normalise in the agent:
- an `after_model_callback`, `normalize_reply`, on both branches, rewrites any Notion Status line of a text reply to `**Notion Status:** <value>`, with no `**` in the value and no repeated label (a third variant, `**Notion Status:** Notion Status: …`, appeared in the final 7.1 run); it changes nothing else, and returns `None` (no change) for function calls and clean replies;
- `plan.py` stays strict, so the wire format the Director and `cfoundry agent pm` receive is exact.
- *Alternatives*: a lenient checker (looser contract, drift still reaches the user); prompt only, with one live retry (drift still reaches the Director and the CLI).

## Risks / Trade-offs

- [The model misses the strict format, for example the budget sum] → The format block is verbatim in the instruction, with round-figure guidance. The live test is strict on the first try; revisit if it flakes (as m4-critic did with one retry).
- [2.6.1 changes under us] → The version is pinned; the probes and the live callback test re-verify the shapes on upgrade.
- [The model ignores a guard hint and loops] → The 30-call cap ends it, and the plan is still returned.
- [A duplicate project on a retry or a Director 429 retry] → Accepted. The project name carries the date, and the user deletes extras in the Notion UI.
- [Live tests write to the owner's real workspace] → URL- and relation-based cleanup, plus a time-window sweep, through the API.
- [Notion's search is eventually consistent, so a newly shared database may not be found at once] → Discovery failure is reported in Notion Status, and the plan is unaffected.
- [Pacing adds latency: 12 tasks take about 4 s] → Small against the model turns; the timing is recorded for the M6 timeout decision.

## Migration Plan

Developer machine: `npm install -g @notionhq/notion-mcp-server@2.6.1`, then add `notion.projects_data_source: Projects` and `notion.tasks_data_source: Tasks` to `config.yaml`. Without the names, the PM runs text-only with a warning. No deployment in M5. Rollback: revert the change; the 1.9.1 pin returns with it.
