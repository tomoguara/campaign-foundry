# project-manager Specification

## Purpose

The Project Manager is the planning specialist. It turns an approved campaign into a dated, checkable plan (timeline, tasks, budget, milestones) and, when Notion is configured, writes the project and its tasks to the owner's Notion databases through the Notion MCP server, without ever touching anything it did not create.

## Requirements

### Requirement: Fixed plan format
The Project Manager's reply SHALL consist only of the five sections `**Project Timeline:**`, `**Task List:**`, `**Budget Breakdown:**`, `**Milestones:**`, and `**Notion Status:**`, in that order, each starting with its bold heading. It SHALL have no text before the first section or after the Notion Status line, and SHALL be written in English.

#### Scenario: Plan parses
- **WHEN** the Project Manager plans the fixture approved campaign
- **THEN** its reply starts with `**Project Timeline:**`
- **AND** the plan checker accepts it with all five sections present and in order

### Requirement: Timeline phases
The Project Timeline SHALL have exactly four lines, `- <Phase>: <YYYY-MM-DD> to <YYYY-MM-DD> - <scope>`, for Strategy, Creation, Review, and Launch in that order. Strategy SHALL start today. Each phase SHALL start on or after the previous phase's end and SHALL NOT end before it starts.

#### Scenario: Four contiguous phases
- **WHEN** the plan checker reads a plan made today
- **THEN** it finds four phases in order, Strategy starting today, with no phase starting before the previous one ends

#### Scenario: Phase out of order
- **WHEN** a plan lists Review before Creation
- **THEN** the plan checker rejects it, naming the phase order

### Requirement: Launch date from the brief
The launch date SHALL be the Launch phase's end date. When the brief's Timeline says "Launch in N days" or "Launch in N weeks", the launch date SHALL be today plus that period. When the brief has no timeline, the launch date SHALL be 14 days from today and the timeline SHALL include the line `- Assumption: no timeline in the brief; launch set to 14 days from today`.

#### Scenario: Two-week launch
- **WHEN** the brief says `Timeline: Launch in 2 weeks`
- **THEN** the Launch phase ends 14 days from today

#### Scenario: No timeline
- **WHEN** the brief has no Timeline line
- **THEN** the Launch phase ends 14 days from today and the timeline carries the assumption line

### Requirement: Task table
The Task List SHALL be a Markdown table with the header `Task | Owner | Deadline | Status` and 8 to 12 rows. Each deadline SHALL be an ISO date inside one phase and on or before the launch date.

#### Scenario: Deadline after launch
- **WHEN** a task's deadline is later than the Launch phase's end
- **THEN** the plan checker rejects the plan, naming the task

#### Scenario: Too few tasks
- **WHEN** a plan has 6 task rows
- **THEN** the plan checker rejects it, naming the task count

### Requirement: Task owners
Each task's owner SHALL be one of Brand Strategist, Copywriter, Designer, Critic, Project Manager, Creative Director, or Marketer. Marketer SHALL be used for human steps such as approving, scheduling, publishing, and monitoring.

#### Scenario: Unknown owner
- **WHEN** a task's owner is "Content lead"
- **THEN** the plan checker rejects the plan, naming the owner

### Requirement: Task statuses
Each task's status SHALL be `Not started`, `In progress`, or `Done`. Work the pipeline has already done when the Project Manager runs (research, captions, images, review) SHALL be `Done`.

#### Scenario: Pipeline work done
- **WHEN** the Project Manager plans the fixture approved campaign
- **THEN** the caption-writing task is `Done` and the publishing task is not

### Requirement: Unapproved work at the revision cap
When the request's review says `All Approved: NO`, the Task List SHALL include the row `Resolve open review issues | Creative Director | <date in the Review phase> | Not started`. The plan SHALL NOT describe the work as approved.

#### Scenario: Cap reached
- **WHEN** the request's REVIEW section says `All Approved: NO`
- **THEN** the plan has the "Resolve open review issues" row owned by the Creative Director with a deadline in the Review phase

### Requirement: Budget breakdown sums exactly
The Budget Breakdown SHALL be lines `- <Category>: <amount>` followed by `- Total: <amount>`. The categories SHALL sum exactly to the Total, and the Total SHALL equal the brief's Budget figure in the brief's currency. When the brief has no budget, the section SHALL be the single line `Not specified in the brief` with no figures.

#### Scenario: Brief budget
- **WHEN** the brief says `Budget: $3,000`
- **THEN** the categories sum to $3,000 and the Total line says $3,000

#### Scenario: Rounded categories
- **WHEN** a plan's categories sum to $2,999 against a $3,000 brief
- **THEN** the plan checker rejects it, naming both figures

### Requirement: Milestones
The Milestones section SHALL have 3 to 5 lines `- <YYYY-MM-DD>: <checkpoint>`, each dated on a phase end date or the launch date.

#### Scenario: Milestone off a phase boundary
- **WHEN** a milestone is dated inside a phase but not on its end date
- **THEN** the plan checker rejects the plan, naming the milestone

### Requirement: Notion Status line
The Notion Status section SHALL be one line in one of three forms: `Notion not configured - text timeline only`; `Project created: <page URL>; <n> of <m> tasks created`; or `Notion sync failed: <reason>; the text plan above is complete`.

#### Scenario: Notion off
- **WHEN** the Project Manager runs without Notion configured
- **THEN** the Notion Status line is `Notion not configured - text timeline only`

### Requirement: Plan checker
The project SHALL provide a plan checker that, given a plan and optionally the brief and today's date, returns every problem it finds against the plan format requirements, naming the section and the item. It SHALL accept a plan that meets them all.

#### Scenario: Golden plans
- **WHEN** the checker reads each golden plan fixture
- **THEN** it reports no problems

#### Scenario: Drift cases
- **WHEN** the checker reads a drift fixture with one rule broken
- **THEN** it reports exactly that problem

### Requirement: Text plan always returned
The complete text plan SHALL be returned whether or not Notion is configured and whether or not any Notion call succeeded. A Notion failure SHALL NOT end the run without a plan.

#### Scenario: Notion call fails
- **WHEN** every Notion call fails during a run
- **THEN** the reply is a complete plan whose Notion Status line starts with `Notion sync failed:`

### Requirement: Request shapes
The Project Manager SHALL accept a request with the sections `CAMPAIGN BRIEF:` (verbatim), `INSTAGRAM CAPTIONS:`, `VISUAL CONCEPTS:` (`- Caption N - <concept name> - <Format>`), `REVIEW:` (the last verdict's OVERALL ASSESSMENT block), and `Generated Images (links expire <N> h after the run):` (`- <concept name>: <https link> - <gs:// URI>`) (`<N>`: the stated link lifetime). Every section other than the brief is optional; the plan SHALL be made from what is given.

#### Scenario: Brief only
- **WHEN** a standalone request contains only a campaign brief
- **THEN** the reply is a complete plan with all four phases and no invented captions or image links

#### Scenario: Stated lifetime accepted
- **WHEN** a request's header reads `Generated Images (links expire 24 h after the run):`
- **THEN** the request is accepted and the lifetime used for the Generated Images note is 24 h

### Requirement: Sync-only request
When a request contains an `EXISTING PLAN:` section, the Project Manager SHALL return that plan with every section unchanged except Notion Status, and, with Notion configured, write it to Notion as a new project. It SHALL NOT re-plan.

#### Scenario: Sync a shown plan
- **WHEN** a request carries `EXISTING PLAN:` with a plan made yesterday
- **THEN** the reply keeps every section of that plan, including its dates, and only the Notion Status line differs

### Requirement: Sync-only plan check
In sync-only mode, the plan checker SHALL skip the checks against today's date and the brief's launch period, and SHALL check that every section except Notion Status is identical to the given plan.

#### Scenario: Changed task in a sync
- **WHEN** a sync-only reply changes one task's deadline
- **THEN** the plan checker rejects it, naming the changed section

### Requirement: Today's date is current
The instruction SHALL state today's date as `Today's date: YYYY-MM-DD (Weekday)`, evaluated on every request, not once when the agent is created.

#### Scenario: Date changes while running
- **WHEN** the agent is created on one day and receives a request on the next
- **THEN** the instruction for that request states the second day's date

### Requirement: Plan only
The Project Manager SHALL only plan. It SHALL NOT rewrite captions, design images, or review the work.

#### Scenario: Weak captions in the request
- **WHEN** the request's captions have obvious problems
- **THEN** the reply contains no rewritten caption and no review commentary

### Requirement: Notion switch
The Project Manager SHALL use Notion only when all five values are set: `NOTION_TOKEN`, `NOTION_PROJECT_DATABASE_ID`, `NOTION_TASKS_DATABASE_ID`, `NOTION_PROJECTS_DATA_SOURCE`, and `NOTION_TASKS_DATA_SOURCE`. Otherwise it SHALL run text-only, with no Notion tools.

#### Scenario: None set
- **WHEN** no Notion value is set
- **THEN** the agent has no tools and logs that Notion is not configured

### Requirement: Partial Notion configuration warns
When some but not all of the five Notion values are set, the agent SHALL log a warning naming each missing key and SHALL run text-only. It SHALL NOT log any value.

#### Scenario: Tasks name missing
- **WHEN** the three secrets and `NOTION_PROJECTS_DATA_SOURCE` are set but `NOTION_TASKS_DATA_SOURCE` is not
- **THEN** the warning names `NOTION_TASKS_DATA_SOURCE` and the agent has no tools

### Requirement: Notion identifiers stay out of prompts and logs
The instruction and the agent's logs SHALL NOT contain the Notion token or the database IDs. The instruction SHALL name the data sources by their configured names.

#### Scenario: Configured startup
- **WHEN** the agent starts with Notion configured
- **THEN** it logs `Notion configured (data sources: <projects name>, <tasks name>)`
- **AND** neither the log nor the instruction contains the token or either database ID

### Requirement: Notion MCP server
With Notion configured, the agent SHALL reach Notion only through `@notionhq/notion-mcp-server` 2.6.1, started as a local stdio process with the token in its environment, both locally and in the container.

#### Scenario: Container pin
- **WHEN** the Project Manager's container image is built
- **THEN** it installs `@notionhq/notion-mcp-server@2.6.1`

### Requirement: Notion tool set
The agent SHALL see only these Notion tools: `API-post-search`, `API-post-page`, `API-update-page-markdown`, `API-patch-page`, `API-retrieve-a-data-source`, and `API-retrieve-a-page`.

#### Scenario: Destructive tools hidden
- **WHEN** the Notion agent is created
- **THEN** its tool list has exactly the six tools, and no delete, move, user, comment, or data-source-update tool

### Requirement: Data sources found by name
The agent SHALL find the projects and tasks data sources by searching for their configured names, and SHALL read their columns from the search result before creating pages. It SHALL use only properties and select or status options that exist, and SHALL never set a people property.

#### Scenario: Status option exists
- **WHEN** the agent creates a task page
- **THEN** its Status value is one of the Tasks data source's existing options and no people property is set

### Requirement: Project and task pages
With Notion configured, the agent SHALL create one project page in the projects data source and then one task page per plan task in the tasks data source, each task linked to the project through its relation property. The task pages SHALL be created together after the project page exists.

#### Scenario: Linked tasks
- **WHEN** a Notion run completes for a plan with 10 tasks
- **THEN** the project page exists and 10 task pages exist, each with Phase, Owner, Deadline, Status, and its Project relation set

### Requirement: Generated Images on the project page
When the request carries Generated Images, the agent SHALL write the project page body once, as a `## Generated Images` heading, a note line, and one bullet per image with its concept name, its link, and its `gs://` URI. For a stated lifetime of N hours the note SHALL be `Links expire N h after the run; the gs:// URI is permanent.` and each link label `(expires N h)`; unsigned links get the note and label shown in the scenario. No unstated lifetime SHALL be written.

#### Scenario: Body written
- **WHEN** a Notion run's request lists three Generated Images under `Generated Images (links expire 24 h after the run):`
- **THEN** the project page body has the heading, the note `Links expire 24 h after the run; the gs:// URI is permanent.`, and three bullets, each with a concept name, a link labelled `(expires 24 h)`, and a `gs://` URI

#### Scenario: Unsigned links
- **WHEN** a Notion run's request lists images under `Generated Images (links are not signed):`
- **THEN** the note is `Links are not signed and may not open; the gs:// URI is permanent.` and each link is labelled `(unsigned)`

### Requirement: Writes only into the configured databases
A page creation SHALL be allowed only into a data source whose parent database is one of the two configured database IDs. Any other creation SHALL be blocked before it reaches Notion.

#### Scenario: Look-alike database
- **WHEN** a second database named like the projects data source is shared with the integration and the agent tries to create a page in it
- **THEN** the call is blocked and returns a hint that says not to retry

### Requirement: Edits only on pages created in the same request
A body write or property update SHALL be allowed only on a page created by the agent in the same request. The record of created pages SHALL NOT be shared between requests.

#### Scenario: Earlier run's page
- **WHEN** the agent tries to update a page created in an earlier request
- **THEN** the call is blocked before it reaches Notion

### Requirement: No deletion through the agent
The agent SHALL NOT trash, archive, or delete any Notion content. A body write SHALL only replace the whole body and SHALL NOT permit deleting child pages or databases; a property update SHALL NOT set the trash or archive flag.

#### Scenario: Trash attempt
- **WHEN** the agent calls `API-patch-page` with `in_trash: true` on its own new page
- **THEN** the call is blocked

#### Scenario: Partial body edit
- **WHEN** the agent calls `API-update-page-markdown` with any type other than `replace_content`, or with `allow_deleting_content: true`
- **THEN** the call is blocked

### Requirement: Notion call pacing and cap
Notion calls in one request SHALL be spaced at least 350 ms apart, and a request SHALL make at most 30 Notion calls. A call beyond the cap SHALL be blocked with a hint to stop and report in Notion Status.

#### Scenario: Thirty-first call
- **WHEN** a request has already made 30 Notion calls
- **THEN** the next Notion call is blocked and the plan's Notion Status reports the failure

### Requirement: Recovery hints for Notion errors
A Notion error SHALL reach the model as a hint, not as raw output: 400, Notion's message plus re-read the columns, fix or drop the property, retry once; 404, the ID is wrong or the item is not shared with the integration, retry once then stop and report; 401 or 403, stop all Notion calls and report; 409, retry once.

#### Scenario: Not shared
- **WHEN** a Notion call returns 404 `object_not_found`
- **THEN** the model receives a hint naming both causes, the wrong ID and the missing share, and the instruction to retry at most once

#### Scenario: Bad token
- **WHEN** a Notion call returns 401 `unauthorized`
- **THEN** the model receives a hint to stop all Notion calls and report in Notion Status

### Requirement: MCP server output redacted
Anything the Notion MCP server writes to its error stream SHALL pass through a filter that removes bearer tokens and the configured database IDs before it reaches the agent's logs.

#### Scenario: Token in a server dump
- **WHEN** the server writes a line containing `Authorization: Bearer <token>` and a database ID
- **THEN** the logged line contains neither the token nor the ID

### Requirement: Director's Project Manager request
The Creative Director SHALL send the Project Manager the request shape above, built from the latest versions, pairing each link from `get_image_links` with its concept name and its `gs://` URI from the Designer's blocks, stating in the Generated Images header the lifetime `get_image_links` returned (or that the links are not signed), and SHALL include one example request in its prompt.

#### Scenario: Prompt wording
- **WHEN** the Director's prompt is read
- **THEN** STEP 5 names the five request sections and the `concept: link - gs:// URI` image line, its Generated Images header takes the lifetime from `get_image_links`, and it contains an example request

### Requirement: Project Manager failure is non-fatal
When the Project Manager call fails, the Creative Director SHALL report the error, continue to the final presentation with every other section, state that the Project Timeline is not available with the error, and offer to retry the timeline.

#### Scenario: PM call fails
- **WHEN** the Director's prompt is read
- **THEN** STEP 5 says a Project Manager error continues to FINAL, and the general stop rule names the Project Manager step as its exception

### Requirement: Retry offers
When the plan's Notion Status reports a sync failure, the Creative Director SHALL offer to sync the shown plan (sent as `EXISTING PLAN:`, preferred) or to re-plan from scratch. After a Project Manager failure it SHALL offer a full re-run. It SHALL call `get_image_links` again before a retry made more than an hour later.

#### Scenario: Retry wording
- **WHEN** the Director's prompt is read
- **THEN** it offers "sync this plan" before "re-plan from scratch" for a Notion failure, and says to refresh the image links after an hour

### Requirement: Standalone command contract (design only)
`cfoundry agent pm` SHALL be specified, not implemented:
- `--brief` or `--brief-file` (`-` is stdin), with optional `--captions`, `--design`, and `--verdict` files;
- `--no-notion` forces text-only; `--plan PATH` makes a sync-only run, and with `--no-notion` it is a usage error;
- the plan goes to stdout, with `gs://` URIs only;
- exit 0 when a checker-clean plan is written, 1 on a runtime failure or a rejected plan, 2 on a usage error.

#### Scenario: Contract documented
- **WHEN** the CLI index is read
- **THEN** the `pm` row states this contract and links to it, and the current stub still exits 1 as not implemented

### Requirement: Model configuration and local port
The Project Manager SHALL use the configured text model with the shared retry configuration, SHALL carry the description "Project manager that turns an approved campaign into a dated timeline, task list, budget breakdown and milestones, optionally synced to Notion.", and SHALL default its local port to 8085.

#### Scenario: Local service
- **WHEN** the Project Manager runs as a local A2A service without `PORT` set
- **THEN** it serves its agent card on port 8085 with that description

### Requirement: Unsigned links header
A sender whose image links are not signed SHALL use the Generated Images header `Generated Images (links are not signed):`, and the Project Manager SHALL accept it in place of the lifetime header.

#### Scenario: Unsigned header accepted
- **WHEN** a request carries `Generated Images (links are not signed):` with two image lines
- **THEN** the plan is made and no link lifetime is stated anywhere in the reply
