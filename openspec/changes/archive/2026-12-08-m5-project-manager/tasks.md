# Tasks

## 1. Settings, local server, and fixtures

- [x] 1.1 Add `notion.projects_data_source` → `NOTION_PROJECTS_DATA_SOURCE` and `notion.tasks_data_source` → `NOTION_TASKS_DATA_SOURCE` to `KEY_TO_ENV` in `src/campaign_foundry/config.py`, reword the secrets comment (design D9), and add both keys with `Projects` / `Tasks` to `config.example.yaml`. Verify with `tests/test_config.py`:
  - both keys load;
  - `notion.token` is still an unknown-key error;
  - the example file loads.
- [x] 1.2 Install the server locally with `npm install -g @notionhq/notion-mcp-server@2.6.1`, after confirming with the owner (it is a global install), and pin `@notionhq/notion-mcp-server@2.6.1` in `agents/project_manager/Dockerfile` (D8). Verify:
  - `notion-mcp-server` is on `PATH`;
  - the Dockerfile pin is tested offline in `tests/test_project_manager.py`.
- [x] 1.3 Record the 2.6.1 responses (400 unknown property, 404 `object_not_found`, 401 `unauthorized`, 403, 409, and a successful `post-search` data source result with `parent.database_id`) in `tests/fixtures/notion/*.json`, with every UUID replaced by a fixed fake (design D19). Verify that a test asserts no fixture contains the owner's real IDs or token (read from the environment when set).
- [x] 1.4 Add `tests/fixtures/approved-campaign.md` (the D2 request, built from `data/briefs/ecoflow.md`, `ecoflow-captions.md`, the concepts and `{bucket}` URIs from `ecoflow-design.md`, and the OVERALL block of `verdicts/strong.md`) and an unapproved variant (`All Approved: NO`). Verify with an offline test that both fixtures have the five D2 sections in order.

## 2. Plan checker

- [x] 2.1 Write `src/campaign_foundry/plan.py` per design D4: `parse_plan()` and `plan_problems(plan, *, brief=None, today=None, existing=None)`, covering every plan-format requirement in the `project-manager` spec, with sync-only mode (D5). Add golden plans under `tests/fixtures/plans/`: full run, no-budget brief, no-timeline brief, unapproved, and sync-only. Verify with offline tests in `tests/test_project_manager.py`:
  - the goldens report no problems;
  - each drift case reports exactly its problem: a phase out of order, Strategy not starting today, a launch not equal to today + 14, 7 and 13 tasks, a deadline after launch, an unknown owner, an unknown status, a missing review row when unapproved, categories summing to $2,999, a wrong currency, a milestone off a phase end, a bad Notion Status form, text before the first section;
  - sync-only skips the date checks and catches a changed task.

## 3. Project Manager agent

- [x] 3.1 Write the instruction (TODO 1) as a callable per design D6: today's date as `YYYY-MM-DD (Weekday)`, the plan rules, the format block, plan-only, English only, the sync-only rule, the unapproved-work rule, and the 2.6.1 Notion section naming the data sources (no IDs). Verify with offline tests:
  - a frozen date appears in the instruction;
  - the format block is quoted verbatim;
  - the key phrases are present ("EXISTING PLAN:", "Resolve open review issues", "replace_content", "retry once");
  - neither database ID nor the token appears with Notion configured (fake values in the environment);
  - the text-only instruction has no Notion section.
- [x] 3.2 Finish both branches (TODO 2, TODO 3) with the D7 switch: five values; partial → a warning naming the missing keys, text-only; the K20 log line; the `description` from the spec; `McpToolset` with `tool_filter` (D10) and `errlog` (D14); the callbacks (D11, D13). Set `__main__`'s `PORT` default to 8085 and add `"pm"` to `ON_D2_SCHEME` in `tests/test_agent_ports.py`. Verify with offline tests using `import_agent` and a patched `McpToolset`:
  - none set → no tools and the "not configured" log;
  - each partial combination → a warning naming exactly the missing keys, and no value in any log record;
  - all five → one toolset with the six tool names and a non-stderr `errlog`, plus the before and after callbacks;
  - the description string;
  - the port test passes.
- [x] 3.3 Implement the write guard and the created-page recorder per design D11 and D12. Verify with offline tests on a fake tool context:
  - `post-page` into an unmapped or foreign data source is blocked; into a mapped one it is allowed;
  - `update-page-markdown` is blocked for each type other than `replace_content`, for `allow_deleting_content: true`, and for an unrecorded page;
  - `patch-page` is blocked with `in_trash` or `archived`, or on an unrecorded page;
  - recorded pages are not visible from a second request's state;
  - calls are spaced 350 ms apart (patched clock and sleep);
  - the 31st call is blocked with the stop hint;
  - a blocked call never invokes the tool.
- [x] 3.4 Rewrite `handle_notion_error` per design D13. Verify with offline tests against the recorded fixtures from 1.3: the 400, 404 (both causes named, retry once), 401 and 403 (stop), and 409 hints; a success passes through; a non-`API-` tool passes through.
- [x] 3.5 Implement the stderr redaction pipe per design D14. Verify with an offline test that writes a synthetic 1.9.1-style dump (`Authorization: Bearer <fake>`, and both fake IDs with and without hyphens) through the pipe: the output lines keep their other text and contain neither the token nor the IDs.
- [x] 3.6 Add the `live` text test (design D19): the approved-campaign fixture through `InMemoryRunner` with all `NOTION_*` cleared. Verify with `uv run pytest -m live tests/test_project_manager.py -k text -s`:
  - `plan_problems(plan, brief=…, today=…)` is empty on the first try;
  - the Total is $3,000;
  - launch is today + 14.

  Record the model and the result under 7.1. Repeat with the unapproved fixture: the review row is present.
- [x] 3.7 Add the `live` callback test (design D19): the real 2.6.1 server through `McpToolset`, no model; a made-up page ID and an unknown property go through `handle_notion_error`. Verify with `uv run pytest -m live tests/test_project_manager.py -k callback -s` that both hints match, and that nothing is created.
- [x] 3.8 Add the `live` Notion tests with cleanup (design D19):
  - a full run: one project, 8–12 tasks linked by the relation, valid Phase and Status options, the D15 body (read back as Markdown), and a Notion Status naming the page;
  - a sync-only run of that plan: a second project, identical sections;
  - the guard run with a bogus `NOTION_TASKS_DATABASE_ID`: task writes blocked, the project exists, the plan is complete, and Notion Status names the failure;
  - cleanup through the API by URL and relation, plus a sweep since the test start; `CF_KEEP_NOTION_TEST_PAGES=1` keeps the pages.

  Verify with `uv run pytest -m live tests/test_project_manager.py -k notion -s`, and that the Projects and Tasks data sources hold no new page afterwards. Record the run times under 7.1.
- [x] 3.9 Write `docs/how-to-guide/how-to-use-the-project-manager.md` (design D20); move the draft `pm-data-flow.{puml,png}` from the author's explore notes to `docs/how-to-guide/images/` and re-render. Update the setup guide's "Optional: Connect Notion" section (the 2.6.1 install, the names in `config.yaml`, the expected columns). Verify that the guide's commands run as written and that its links resolve.
- [x] 3.10 Update `docs/design-docs/project_context.md`:
  - §2.4 #6–#7;
  - §2.5 (registry description row, port);
  - §4.5;
  - §7.2 (K6 fixed, K15–K16 fixed, K17 not a defect, K18 fixed, K19 for M6, K20–K22);
  - §9.2.

  Verify by reading the sections against the design.

## 4. Settings and deploy

- [x] 4.1 In `deploy/deploy_all_specialists.py`, apply K18 (all three Notion secrets or none, with a warning naming the missing variables) and forward `NOTION_PROJECTS_DATA_SOURCE` and `NOTION_TASKS_DATA_SOURCE` to `project-manager` only (design D18). Verify with `tests/test_deploy.py`:
  - all three set → three secrets referenced;
  - two set → none stored, and the warning names the missing one;
  - the names appear in the PM's `--set-env-vars` and in no other service's;
  - no secret value is printed.

## 5. Director prompt

- [x] 5.1 Edit STEP 5 in `agents/creative_director/prompt.py` per design D16: the D2 request shape with one example; pairing `get_image_links` entries with `gs://` URIs; K22 (continue to FINAL with "Project Timeline: not available"); the exception in the general STOP rule; the retry offers (sync this plan first, then re-plan) and refreshing the links after an hour. Verify with phrase tests in `tests/test_director_prompt.py`, and that the existing Director tests still pass.
- [x] 5.2 Update `project_context.md` §5.2 (the PM step and the PM-failure row) to match. Verify by reading the section against the prompt.

## 6. CLI contract and index

- [x] 6.1 Document the `cfoundry agent pm` contract (design D17) in `docs/how-to-guide/cfoundry-cli.md`: the `pm` row with the contract link and the guide link, and the Guides table row. Leave the stub unchanged. Verify that `cfoundry agent pm` still exits 1 as not implemented (the existing CLI test), and that the links resolve.
- [x] 6.2 Update `README.md` (M5 status, "Works today", the Documentation table, the specs and changes lists). Verify that the links resolve.

## 7. Integration checks

- [x] 7.1 Run the full checks:
  - `uv run pytest -q` passes offline;
  - `uv run pytest -m live tests/test_project_manager.py -s` passes;
  - `openspec validate m5-project-manager --strict` passes.

  Record the live results (model, first-try result, run times, cleanup) in a record under this task.

  **Record (2026-12-08)**, model `gemini-3-flash-preview`, server `notion-mcp-server` 2.6.1:
  - Offline: `uv run pytest -q` 337 passed, 21 deselected. `openspec validate m5-project-manager --strict` valid.
  - Text (3.6): the first runs passed first try (about 18 s each). Across the 7.1 runs, 3 of 6 replies drifted only in the Notion Status line (the whole line bold, the value bold, or the label repeated), so the strict check failed. The owner chose to normalise it in the agent (design D21). After D21, 4 of 4 text runs passed first try, in 10–17 s.
  - Callback (3.7): passed; the 404 and 400 hints match; nothing created.
  - Notion (3.8), four runs: the full run took 28.5–56.3 s (13–19 tool calls) and the sync-only run 46.2–79.8 s, each `10 of 10 tasks created`. The guard run created the project, blocked every task write, and returned `0 of 10 tasks created`. Once, the model gave up on the project after two 400s and returned `Notion sync failed: …`; the test accepts both forms. The model's first project `API-post-page` often draws one or two 400 hints (property shapes), which it recovers from.
  - Cleanup: after the helper fixes (trash errors reported rather than raised, URL IDs normalised, the fixture loads the settings itself), every run ended `0 left`: 22 pages after the full and sync-only runs, 0 or 1 after the guard run. A REST sweep afterwards found no page created by the connection in Projects or Tasks.
  - Found and fixed: the setup guide's free check `pytest -m live -k notion` would also have selected the paid PM Notion test; it is now `pytest -m live tests/test_notion.py`.
  - M6 input (Cloud Run timeout): the slowest PM run with Notion was 79.8 s.
- [x] 7.2 Run the manual checks with the owner:
  - `adk web` with Notion off: a complete text plan;
  - `adk web` with Notion on: the owner sees the project, tasks, and Generated Images in Notion, then deletes them in the UI;
  - `uv run python agents/project_manager/agent.py` serves its card on 8085 with the description; stop it by PID.

  Record the results under this task.

  **Record (2026-12-08)**:
  - Service (done by Claude): the first try failed at startup, because ADK's card builder rejects a callable instruction. Fixed by `build_a2a_app()` (D6 amendment) with an offline test. Then `HOST=127.0.0.1 uv run python agents/project_manager/agent.py`, with Notion configured, served the card on 8085: `project_manager`, the exact description, 7 skills. Stopped by its PID; the port is free.
  - `adk web` with Notion off and with Notion on (owner, 2026-12-08): both passed. Notion showed the project, the tasks, and Generated Images; the owner deleted the pages in the UI. The image links on the page did not open, as expected: the fixture request carries placeholder links (`X-Goog-Signature=fixture`). In a real run the Director sends `get_image_links` signed URLs, which open for one hour.

## Workflow follow-up

- Owner review of the implementation, then `/opsx:archive m5-project-manager` with spec sync.
- After archiving, move the guide, CLI index, and README links to the archive path, and add `project-manager` to the README specs list.
- M6: K19 container check; the PM's Cloud Run timeout from the 7.1 timings; longer-lived image links decided with `get_image_links`.
