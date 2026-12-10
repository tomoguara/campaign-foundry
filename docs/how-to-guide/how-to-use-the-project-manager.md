# How to Use the Project Manager

The Project Manager is the last specialist in the Campaign Foundry pipeline. Give it an approved campaign (the brief, the captions, the visual concepts, the Critic's verdict, and the generated images), and it returns one plan in a fixed format: a four-phase timeline, a task list, a budget breakdown, milestones, and a Notion Status line. When Notion is configured, it also writes the project and its tasks to two Notion databases, through the Notion MCP server and a write guard.

This guide explains what the agent does, every way to run it, how to read a plan, how to retry a failed Notion sync, and how to clean up pages, including the `cfoundry agent pm` command.

| | |
| --- | --- |
| **Prerequisite** | A working local setup: [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md), through Step 11. For Notion, also [Connect Notion](how-to-set-up-campaign-foundry.md#optional-connect-notion) |
| **Cost** | Per plan: a few text-model calls, a fraction of a cent to a few cents. Notion is free |
| **Time** | 15–25 seconds text-only; 30–50 seconds with Notion (one project page, 8–12 task pages, one page body) |

> **Status (2026-12-08, M5 done)**: the agent works in the ADK dev UI, as a local A2A service, and through its live tests, with and without Notion. Since M6 (2026-12-09) it also runs from the command line, `cfoundry agent pm` ([section 3.5](#35-the-cfoundry-command)), and as part of a full campaign through the Creative Director (`cfoundry run`).

* * *

## Contents

1. [What the agent does](#1-what-the-agent-does)
2. [Before you start](#2-before-you-start)
3. [Ways to run it](#3-ways-to-run-it)
4. [Writing good input](#4-writing-good-input)
5. [Checking the output](#5-checking-the-output)
6. [Troubleshooting](#6-troubleshooting)
7. [Related documents](#7-related-documents)

* * *

## 1. What the Agent Does

![Project Manager data flow](images/pm-data-flow.png)

*Source: [images/pm-data-flow.puml](images/pm-data-flow.puml). After editing it, re-render with `java -jar /opt/plantuml/plantuml.jar -tpng docs/how-to-guide/images/pm-data-flow.puml`.*

**Input**: one request, in one of three forms (see [section 4](#4-writing-good-input)):
*   an approved campaign, as the Creative Director sends it: `CAMPAIGN BRIEF:`, `INSTAGRAM CAPTIONS:`, `VISUAL CONCEPTS:`, `REVIEW:`, and `Generated Images (links expire N h after the run):` (N is the link lifetime the Director states; a sender with unsigned links writes `Generated Images (links are not signed):`);
*   a standalone request with only some of those sections (the brief is the one that matters);
*   a sync-only retry: the same input plus an `EXISTING PLAN:` section, to write an already accepted plan to Notion without re-planning.

**Output**: the plan and nothing else:

```text
**Project Timeline:**
- Strategy: 2026-12-08 to 2026-12-09 - market research, audience insights, and campaign strategy
- Creation: 2026-12-10 to 2026-12-14 - captions, images, and the paid promotion plan
- Review: 2026-12-15 to 2026-12-17 - quality review and final approval
- Launch: 2026-12-18 to 2026-12-22 - scheduling, publishing, and launch-week monitoring

**Task List:**
| Task | Owner | Deadline | Status |
| --- | --- | --- | --- |
| Market research and audience insights | Brand Strategist | 2026-12-08 | Done |
| Campaign strategy and key insights | Brand Strategist | 2026-12-09 | Done |
| Write three Instagram captions | Copywriter | 2026-12-10 | Done |
| Generate campaign images | Designer | 2026-12-11 | Done |
| Quality review of captions and images | Critic | 2026-12-15 | Done |
| Final campaign approval | Marketer | 2026-12-17 | Not started |
| Set up website traffic tracking | Project Manager | 2026-12-18 | Not started |
| Schedule posts and paid promotion | Marketer | 2026-12-19 | Not started |
| Publish launch posts | Marketer | 2026-12-22 | Not started |
| Monitor engagement and website traffic | Marketer | 2026-12-22 | Not started |

**Budget Breakdown:**
- Paid promotion: $1,500
- Content production: $600
- Influencer seeding: $600
- Contingency: $300
- Total: $3,000

**Milestones:**
- 2026-12-09: strategy and key insights agreed
- 2026-12-14: captions and images complete
- 2026-12-17: campaign approved for launch
- 2026-12-22: launch week complete

**Notion Status:** Notion not configured - text timeline only
```

This is `tests/fixtures/plans/full.md`, for a brief with "Budget: $3,000" and "Timeline: Launch in 2 weeks", run on 2026-12-08.

| Section | Rule |
| --- | --- |
| Project Timeline | Exactly four lines, Strategy, Creation, Review, Launch, with ISO dates. Strategy starts **today**; each phase starts on or after the previous one ends. The launch date is the Launch end date: today plus the brief's "Launch in N days/weeks", or today + 14 with the line `- Assumption: no timeline in the brief; launch set to 14 days from today` when the brief has none |
| Task List | A table with 8–12 rows. Every deadline is inside one phase and on or before launch |
| Owner | One of Brand Strategist, Copywriter, Designer, Critic, Project Manager, Creative Director, Marketer. Human steps (approving, scheduling, publishing, monitoring) are Marketer |
| Status | `Not started`, `In progress`, or `Done`. Work done before the run (research, captions, images, review) is Done |
| Unapproved work | When the REVIEW says `All Approved: NO`, the row `Resolve open review issues \| Creative Director \| <date in Review> \| Not started` is added |
| Budget Breakdown | Categories in the brief's currency, then `Total:`. The categories add up **exactly** to the Total, and the Total is the brief's Budget. With no budget in the brief, the section is the single line `Not specified in the brief` |
| Milestones | 3–5 lines, each on a phase end date or the launch date |
| Notion Status | One line, one of three forms (below) |

The three Notion Status forms:

| Form | When |
| --- | --- |
| `Notion not configured - text timeline only` | Notion is off (none or only some of the five values are set) |
| `Project created: <page URL>; <n> of <m> tasks created` | The project page was created; `n` of the plan's `m` tasks were written |
| `Notion sync failed: <reason>; the text plan above is complete` | Notion was on, but the project could not be created |

**The text plan always comes back**, with or without Notion and after any Notion failure. Notion is a copy of the plan, never a condition for it.

**The date**: the instruction is built per request with today's date as `YYYY-MM-DD (Weekday)`, so a service that runs for days never plans from a stale date.

**The Notion branch**: with all five values set (three secrets in `.env`, two data source names in `config.yaml`), the agent gets six tools from the Notion MCP server 2.6.1 (`@notionhq/notion-mcp-server`). It then:
1. finds both data sources by **name** with one `API-post-search` call, so no database ID is ever in the instruction or the model's context;
2. creates the project page in the Projects data source: the title `<product> - Instagram campaign - <date>`, plus the description, start and launch dates, budget, and status where those columns exist;
3. creates all task pages in one step, each linked to the project through the relation, with its phase, owner, deadline, and status;
4. writes the project page body once, when the request lists generated images:

    ```markdown
    ## Generated Images
    Links expire 24 h after the run; the gs:// URI is permanent.
    - caption-1-readiness-ecosystem: [image link (expires 24 h)](https://…) - gs://…/campaign-images/….png
    ```

    The lifetime is copied from the request's header (24 h here). For `Generated Images (links are not signed):` the note is `Links are not signed and may not open; the gs:// URI is permanent.` and each link is labelled `(unsigned)`.

**The write guard** checks every Notion call before it runs (`before_tool_callback`):
*   a page may be created only in the two databases you configured (by their IDs in `.env`);
*   a page body may be written only with `replace_content`, never with an option that deletes content, and only on a page created **in this request**;
*   a page's properties may be updated only on a page created in this request, and never to trash or archive it;
*   calls are spaced 350 ms apart (Notion allows about 3 requests a second), and the 31st call in one request is refused.

A refused call returns `Blocked: <reason>. Do not retry this call.` instead of running. The agent cannot delete, trash, or overwrite any page it did not create in the current request, so your own pages are safe.

**Notion errors**: 2.6.1 returns Notion's error JSON as the tool result. The `after_tool_callback` turns it into a short hint: a 400 names the bad property and asks for one retry with the schema's names; a 404 names both causes (a wrong ID, or a database not shared with the connection) and allows one retry; 401 and 403 say stop and report; a 409 allows one retry.

| Detail | Value |
| --- | --- |
| ADK agent name | `project_manager` (`agents/project_manager/agent.py`) |
| CLI name | `pm` |
| Description (agent card) | "Project manager that turns an approved campaign into a dated timeline, task list, budget breakdown and milestones, optionally synced to Notion." |
| Text model | `gemini.model` in `config.yaml` (`GEMINI_MODEL`); 5 attempts from 10 s, doubling, on 429/500/503/504; 120 s timeout |
| Notion server | `notion-mcp-server` 2.6.1 on `PATH`, over stdio; 30 s timeout. Its stderr goes through a filter that masks the token and both database IDs |
| Notion tools | `API-post-search`, `API-post-page`, `API-update-page-markdown`, `API-patch-page`, `API-retrieve-a-data-source`, `API-retrieve-a-page` |
| Local port | `port_base` + 4 (default 8085) |
| Plan checker | `campaign_foundry.plan.plan_problems()`; the parser is `parse_plan()` |
| Reply normaliser | `normalize_reply` (`after_model_callback`): rewrites the Notion Status line so only its label is bold; nothing else changes |

* * *

## 2. Before You Start

*   Finish the [setup guide](how-to-set-up-campaign-foundry.md) through Step 11.
*   Check the model the agent uses:

    ```bash
    uv run python -m campaign_foundry.config | grep -E 'GEMINI_MODEL|NOTION_'
    ```

    This shows the two data source names when they are set in `config.yaml`. It never prints `.env`, so the token and database IDs are not shown.
*   **For Notion** (optional), follow [Connect Notion](how-to-set-up-campaign-foundry.md#optional-connect-notion). In short, five values switch it on:

    | Value | Where | Example |
    | --- | --- | --- |
    | `NOTION_TOKEN` | `.env` | The connection's token |
    | `NOTION_PROJECT_DATABASE_ID` | `.env` | The Projects database ID |
    | `NOTION_TASKS_DATABASE_ID` | `.env` | The Tasks database ID |
    | `notion.projects_data_source` | `config.yaml` | `Projects`: the **database's name**, as shown in its header |
    | `notion.tasks_data_source` | `config.yaml` | `Tasks` |

    With none set, the agent is text-only. With some set, it logs `Notion partly configured, missing <keys>: running without Notion integration` and is text-only. With all five, it logs `Notion configured (data sources: Projects, Tasks)`.

    The names are the databases' names, not the name of a row inside them. If your Projects database has a row called "Campaign Foundry Project", the name is still `Projects`.
*   **Install the Notion MCP server** for Notion runs:

    ```bash
    npm install -g @notionhq/notion-mcp-server@2.6.1
    command -v notion-mcp-server      # must print a path
    ```

    It needs Node.js 18 or later. Version 2.6.1 is pinned: the agent's tool names, the guard, and the error hints were checked against it.
*   The saved request samples:

    | File | What it is |
    | --- | --- |
    | `tests/fixtures/approved-campaign.md` | An approved EcoFlow campaign in the Director's shape: brief ($3,000, launch in 2 weeks), three captions, three concepts, an approved verdict, three images. Replace `{bucket}` with your bucket name |
    | `tests/fixtures/approved-campaign-unapproved.md` | The same with `All Approved: NO` |
    | `tests/fixtures/plans/*.md` | Golden plans: full, no budget, no timeline, unapproved, synced |

Run every command below from the repository root:

```bash
cd /path/to/campaign-foundry
```

* * *

## 3. Ways to Run It

| Way | Status | Best for |
| --- | --- | --- |
| [ADK dev UI](#31-adk-dev-ui) | Works | Trying requests and seeing each Notion call, block, and hint |
| [Local A2A service](#32-local-a2a-service) | Works | Checking the agent card the Creative Director will use |
| [Live tests](#33-live-tests) | Works | A one-command check of the format, the Notion writes, the guard, and the cleanup |
| [Text-only runs](#34-plan-without-notion) | Works | Checking plans without touching Notion |
| [`cfoundry agent pm`](#35-the-cfoundry-command) | **Works** (M6) | Scripted plans and sync-only retries |
| Through the Creative Director (`cfoundry run`) | **Works** (M6) | A full campaign ending in a plan |

### 3.1 ADK Dev UI

```bash
uv run adk web agents --port 8086
```

Open http://127.0.0.1:8086 and pick **`project_manager`** from the agent list. Build a request from the fixture, then paste the file's contents:

```bash
BUCKET=$(uv run python -m campaign_foundry.config | sed -n 's/^GCS_IMAGES_BUCKET=//p')
sed "s/{bucket}/$BUCKET/g" tests/fixtures/approved-campaign.md > /tmp/pm-request.txt
```

The image links in the fixture are not real signed links (they end in `X-Goog-Signature=fixture`), so they will not open. The `gs://` URIs are real once the Critic's live tests have uploaded the fixture images.

| Try | Message | Expected |
| --- | --- | --- |
| Approved campaign | `/tmp/pm-request.txt` | A plan launching today + 14, Total $3,000, no review row. With Notion: one `API-post-search`, one project `API-post-page`, the task pages in one step, one `API-update-page-markdown`, and `Project created: …; 10 of 10 tasks created` (the count varies, 8–12) |
| Unapproved | The same built from `approved-campaign-unapproved.md` | A `Resolve open review issues` row owned by the Creative Director, with a deadline in Review |
| Brief only | The `CAMPAIGN BRIEF:` section alone | A complete plan; no images section on the Notion page |
| No budget | The brief with its Budget line removed | Budget Breakdown is `Not specified in the brief` |
| No timeline | The brief with its Timeline line removed | Launch is today + 14, with the Assumption line |
| Sync-only | The request, then `EXISTING PLAN:` and a plan you got earlier ([section 4](#4-writing-good-input)) | The same plan, every date unchanged, with a new Notion Status line and a new project in Notion |

**See the Notion calls**: in the left-hand trace panel, each `API-*` call shows its arguments, and each response shows Notion's result, a hint, or `Blocked: …`.

After a Notion run, delete the pages it created ([section 5](#5-checking-the-output)). Stop the dev UI with `Ctrl-C`.

### 3.2 Local A2A Service

```bash
HOST=127.0.0.1 uv run python agents/project_manager/agent.py
```

With no `PORT`, it listens on 8085. In a second terminal:

```bash
curl -s http://127.0.0.1:8085/.well-known/agent.json | python3 -m json.tool
```

The card shows `"name": "project_manager"` and the description from the table in section 1. If you changed `port_base`, pass `PORT` explicitly (`port_base` + 4). Stop the server with `Ctrl-C`, or by its PID from another terminal (`ss -ltnp 'sport = :8085'` shows it).

### 3.3 Live Tests

```bash
# Text-only: the approved and the unapproved campaign (all NOTION_* cleared for the test)
uv run pytest -m live tests/test_project_manager.py -k text -s

# The real 2.6.1 server, no model: a made-up page ID and an unknown property become hints
uv run pytest -m live tests/test_project_manager.py -k callback -s

# Notion writes: a full run, a sync-only run of that plan, and the guard
uv run pytest -m live tests/test_project_manager.py -k "notion_project or guard" -s
```

The Notion tests need all five values and the server; without them they skip.

| Test | Passes when |
| --- | --- |
| Text, approved | `plan_problems()` is empty on the first try, the Total is $3,000, and launch is today + 14 |
| Text, unapproved | The same, plus the review row |
| Callback | The 404 and 400 hints match, and nothing is created |
| Notion, full and sync-only | One project, 8–12 tasks linked by the relation with valid Phase and Status options, the Generated Images body, a Notion Status naming the page; then a second project from the sync-only run with identical sections |
| Guard | With a bogus Tasks database ID in the allow-list, every task write is blocked, the project exists, the plan is complete, and no page reaches the Tasks database |

**The Notion tests clean up after themselves**: after each test they move to the trash every page they created (found by the project URL, the relation, and every page the connection created since the test started), then check that none is left. They print `[live] cleanup: N page(s) moved to trash, 0 left`. To inspect the pages in Notion first, run with `CF_KEEP_NOTION_TEST_PAGES=1` and delete them yourself afterwards.

The offline tests (`uv run pytest -q`) check the plan checker, the instruction, the switch, every guard rule, the hints, and the stderr filter, at no cost.

### 3.4 Plan Without Notion

Leave either data source name out of `config.yaml` (or clear the three `.env` values), and every run is text-only, with `Notion not configured - text timeline only`. For one run only, clear one value in the shell:

```bash
NOTION_TASKS_DATA_SOURCE= uv run adk web agents --port 8086
```

An empty value counts as not set, so the agent logs the partial-configuration warning and runs text-only.

### 3.5 The `cfoundry` Command

**Works** (M6, `m6-cli`): the command runs the agent in this process, with no server or port to manage. [`cfoundry` CLI index](cfoundry-cli.md#single-agents-cfoundry-agent-) has every runner and a chained example.

**Usage**:

```bash
# Plan, writing to Notion when it is configured
uv run cfoundry agent pm -f data/briefs/ecoflow.md -c captions.md -d design.md -v verdict.md > plan.md

# Notion failed: write the same plan to Notion without re-planning
uv run cfoundry agent pm -f data/briefs/ecoflow.md -c captions.md -d design.md -v verdict.md --plan plan.md
```

**Options**:

| Option | Meaning |
| --- | --- |
| `--brief`, `-b TEXT` | The brief (exactly one of `--brief` / `--brief-file`) |
| `--brief-file`, `-f PATH` | Read the brief from a file; `-` reads stdin |
| `--captions`, `-c PATH` | Optional: the Copywriter's output |
| `--design`, `-d PATH` | Optional: the Designer's output; concept names, formats, and `gs://` URIs are read from it |
| `--verdict`, `-v PATH` | Optional: the Critic's verdict; only the OVERALL block is sent |
| `--no-notion` | Text-only, even when Notion is configured |
| `--plan`, `-p PATH` | Sync-only: send the plan as `EXISTING PLAN:`. Not allowed with `--no-notion` |
| `--verbose` | Diagnostics on stderr: model, session, each Notion call with its status and duration (a guard block shows as its error); never a token or an ID |
| `--json` | Deferred |

**Output**: the plan on stdout. Image entries are sent as their `gs://` URI with a plain, unsigned link (under `Generated Images (links are not signed):`); signed links stay the Director's job.

**Exit codes**:

| Code | Meaning |
| --- | --- |
| 0 | A plan that passes `plan_problems()` was written, **whatever Notion did**: read Notion Status |
| 1 | Runtime failure, or a plan the checker rejects |
| 2 | Usage or configuration error: no brief, an unreadable file, `--plan` with `--no-notion` |

* * *

## 4. Writing Good Input

| Form | What to send | What it does |
| --- | --- | --- |
| Approved campaign | The five sections, as in `tests/fixtures/approved-campaign.md` | A full plan; with Notion, a project, its tasks, and the Generated Images body |
| Standalone | The `CAMPAIGN BRIEF:` and any of the other sections | A full plan from what is given. Nothing is invented: no captions, concepts, or image links that were not sent |
| Sync-only | The same input, then `EXISTING PLAN:` followed by the plan exactly as you received it | The plan returned unchanged, with a new Notion Status; with Notion, a **new** project |

The request shape, with the parts the agent reads:

```text
CAMPAIGN BRIEF:
<the brief, verbatim: its Budget and Timeline drive the plan>

INSTAGRAM CAPTIONS:
<the captions>

VISUAL CONCEPTS:
- Caption 1 - caption-1-readiness-ecosystem - 1:1 square

REVIEW:
- All Approved: YES
- Priority Revisions: None
- Overall Score: 8/10

Generated Images (links expire 24 h after the run):
- caption-1-readiness-ecosystem: https://<signed link> - gs://<bucket>/campaign-images/<object>.png
```

Tips:
*   **Send the brief verbatim.** The budget total and the launch date come from its `Budget:` and `Timeline:` lines ("Launch in 2 weeks", "Launch in 10 days"). A summary loses them.
*   **Send the REVIEW's OVERALL block.** `All Approved: NO` adds the review row; without a REVIEW the plan assumes nothing about approval.
*   **Pair each link with its `gs://` URI.** The link expires after an hour; the URI is what stays useful on the Notion page.
*   **Retry a failed sync with the plan, not from scratch.** A sync-only request keeps every date and task the user already saw. A full re-run plans again from today and may change them.
*   **Do not ask the Project Manager for creative work.** It plans only; it does not rewrite captions, design images, or review.

* * *

## 5. Checking the Output

Reading the Notion Status:

| You see | It means | Next step |
| --- | --- | --- |
| `Notion not configured - text timeline only` | Notion is off | Expected when you have not set all five values; check the startup log for the missing keys |
| `Project created: <URL>; 10 of 10 tasks created` | Everything was written | Open the URL |
| `Project created: <URL>; 7 of 10 tasks created` | The project exists, some task writes failed | Add the missing tasks by hand, or delete the project and run a sync-only retry |
| `Notion sync failed: <reason>; the text plan above is complete` | The project could not be created | Fix the cause ([section 6](#6-troubleshooting)), then run a sync-only retry with this plan |

Use this as a quick check:

- [ ] The reply starts with `**Project Timeline:**` and has the five sections in order, with nothing before or after.
- [ ] Strategy starts today, and the launch date matches the brief's Timeline (or today + 14 with the Assumption line).
- [ ] The Task List has 8–12 rows, every owner and status is an allowed value, and every deadline is inside its phase.
- [ ] The budget categories add up exactly to the Total, which equals the brief's Budget.
- [ ] Unapproved work has the `Resolve open review issues` row.
- [ ] With Notion: the project's tasks are linked to it, and its page shows Generated Images.

To check a plan in code (save the agent's reply to a file first):

```bash
uv run python -c "
import datetime, sys
from campaign_foundry.plan import plan_problems
brief = open('data/briefs/ecoflow.md').read()
print(plan_problems(open(sys.argv[1]).read(), brief=brief, today=datetime.date(2026, 12, 8)) or 'OK')
" tests/fixtures/plans/full.md
```

`plan_problems()` returns `[]` (printed as `OK`) for a plan that meets every rule; otherwise one line per problem, naming the section. Pass `today=` the date the plan was made. For a sync-only reply, pass `existing=<the original plan>` instead: it then checks that every section except Notion Status is unchanged.

**Cleaning up Notion pages**: the agent can never delete or trash anything, so the pages from your own runs stay until you remove them. In Notion, open the Projects database, select the project rows, and choose **Delete**; then do the same for their tasks in the Tasks database (filter by the project in the relation column). Deleted pages go to Notion's trash, where they stay for 30 days. The live tests clean up their own pages ([section 3.3](#33-live-tests)).

* * *

## 6. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `Notion not configured` although `.env` has the three values | The two names are missing from `config.yaml` | Add `notion.projects_data_source` and `notion.tasks_data_source`; the startup log names the missing keys |
| `Notion partly configured, missing …` in the log | Some of the five values are empty | Set the keys it names, or clear the rest for text-only |
| With Notion on, the first request fails with an MCP connection error | `notion-mcp-server` is not on `PATH`, or Node.js is older than 18 | `npm install -g @notionhq/notion-mcp-server@2.6.1`; `command -v notion-mcp-server` |
| `Notion sync failed: …` naming a data source that was not found | The name does not match the database's name, or the connection cannot see the database | Use the name shown in the database's header (not a row title); add the connection at the database's top level. A newly shared database can take a minute to appear in search |
| `Notion sync failed: Notion token invalid` | 401: the token is wrong, revoked, or expired | Copy the token again into `.env` |
| `Notion sync failed: integration lacks access` | 403: the connection lacks insert or update capabilities | In the developer portal, allow it to read, update, and insert content |
| `Blocked: pages may be created only in the configured databases` in the trace | The data source found by name belongs to a database whose ID is not in `.env` | Make the names and the IDs point at the same two databases |
| `Project created: …; 0 of 10 tasks created` | The task writes were blocked or failed, often a Tasks ID that does not match the Tasks name | Check the trace for `Blocked` or a 400 hint; fix the setting, delete the project, and retry sync-only |
| A 400 hint about an unknown property, and some tasks missing | A column was renamed or removed after the search | Rename it back, or check the expected columns in the [setup guide](how-to-set-up-campaign-foundry.md#optional-connect-notion) |
| `plan_problems()` reports a budget sum | The model's figures do not add up exactly | Run again; the live test expects the first try to pass, so repeated misses are worth investigating |
| `Address already in use` on port 8085 | Another service is on that port | Find it with `ss -ltnp 'sport = :8085'`, stop it by its PID, or set `PORT` explicitly |
| A live Notion test reports `… left` | A page could not be trashed | Its error is printed; trash the page in Notion |

* * *

## 7. Related Documents

*   [`cfoundry` CLI index](cfoundry-cli.md): every command, its status, and its guide.
*   [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md), including [Connect Notion](how-to-set-up-campaign-foundry.md#optional-connect-notion).
*   [How to Use the Critic](how-to-use-the-critic.md): the verdict whose OVERALL block this agent reads.
*   [How to Use the Designer](how-to-use-the-designer.md): the images and `gs://` URIs listed on the Notion page.
*   Requirements: [`openspec/specs/project-manager/spec.md`](../../openspec/specs/project-manager/spec.md).
*   Design decisions (D1–D21) and the verification record: [`openspec/changes/archive/2026-12-08-m5-project-manager/`](../../openspec/changes/archive/2026-12-08-m5-project-manager/) (`design.md`, `tasks.md`).
*   Project context: `docs/design-docs/project_context.md` §4.5 (Project Manager), §2.4 (hand-off contracts), §7.2 (K6, K15–K22).
