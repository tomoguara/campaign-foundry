# cli Specification

## Purpose

The `cfoundry` command line is the Developer's single tool for Campaign Foundry: it shows the resolved settings, checks agent cards and deployed services, deploys and tears down, sets up local link signing, and runs each specialist on its own. The `run` and `dev` commands are specified in `creative-director`.

## Requirements

### Requirement: Exit codes
Every `cfoundry` command SHALL exit 0 on success, 1 on a runtime failure, and 2 on a usage or configuration error, which includes an invalid option combination, a missing or unreadable input file, an empty brief, and a configuration error. A command interrupted with Ctrl-C SHALL exit 130 without a traceback. Only `agent critic` adds a code: 3 when the verdict is not approved.

#### Scenario: Usage error
- **WHEN** any command gets an option combination its contract rejects
- **THEN** it prints the reason on stderr and exits 2 before any model, network or `gcloud` call

### Requirement: Secrets never printed
No `cfoundry` command SHALL print the Notion token or the Notion database IDs, in normal output, `--verbose` diagnostics, or error messages.

#### Scenario: Verbose run with Notion configured
- **WHEN** any command runs with `--verbose` while the Notion secrets are set
- **THEN** neither stdout nor stderr contains the token or either database ID

### Requirement: Resolved configuration
`cfoundry config` SHALL print every setting defined by `config.yaml` with its resolved value and its source (`shell`, `.env`, `config.yaml`, `default`, or `unset`), and each secret from `.env` as set or not set. It SHALL exit 0, or 1 when no `config.yaml` is found, naming `config.example.yaml`.

#### Scenario: Shell value wins
- **WHEN** `GEMINI_MODEL` is set in the shell and also in `config.yaml`
- **THEN** `cfoundry config` shows the shell value with source `shell`

#### Scenario: Secret shown as set
- **WHEN** `NOTION_TOKEN` is set in `.env`
- **THEN** the token line reads `set` and the value does not appear

### Requirement: Agent card check
`cfoundry card <specialist>` SHALL fetch the specialist's card from `<url>/.well-known/agent.json`, where `<url>` is its configured URL or, when that is empty, its local port. It SHALL print the card's name, URL, description and skill names and exit 0 when the fetch returns HTTP 200 and the card's name matches the specialist; otherwise it SHALL exit 1 naming the URL and the problem.

#### Scenario: Card reachable
- **WHEN** `cfoundry card critic` runs and the Critic's card returns HTTP 200 with the expected name
- **THEN** it prints the name, URL, description and skills and exits 0

#### Scenario: Wrong agent on the port
- **WHEN** the card at the Critic's URL names a different agent
- **THEN** it exits 1 naming the URL, the expected name and the name found

#### Scenario: Director is not a specialist
- **WHEN** `cfoundry card director` runs
- **THEN** it exits 2 without a network call

### Requirement: Status table
`cfoundry status` SHALL check all five specialist cards as `card` does and, when `agent_engine.id` is set, that the Agent Engine exists. It SHALL print one row per item with its URL or resource and the result, and exit 1 if any checked item is down. An unset engine SHALL show `not configured` and SHALL NOT count as down.

#### Scenario: One service down
- **WHEN** four cards answer and the Designer's card fetch fails
- **THEN** the table shows the Designer as down with the reason, and the command exits 1

#### Scenario: Local specialists, no engine
- **WHEN** no URLs are configured, `cfoundry dev up` has started all five specialists, and `agent_engine.id` is empty
- **THEN** all five rows are up, the engine row reads `not configured`, and the command exits 0

### Requirement: Deploy targets
`cfoundry deploy` SHALL deploy what `--agents/-a` names (repeatable: `all`, `director`, or a specialist name; default `all`) through the same code the deploy scripts run. Specialists SHALL be deployed before the Director. When the specialist deploy fails, the Director SHALL NOT be deployed and the command SHALL exit 1.

#### Scenario: Two specialists
- **WHEN** `cfoundry deploy -a critic -a copy` runs
- **THEN** only the Critic and the Copywriter are deployed and written back, and the Director is not deployed

#### Scenario: Everything
- **WHEN** `cfoundry deploy` runs with no `--agents`
- **THEN** the five specialists are deployed first and the Director after them

#### Scenario: Specialist failure stops the Director
- **WHEN** `cfoundry deploy -a all` runs and one specialist fails to deploy
- **THEN** the Director is not deployed and the command exits 1

### Requirement: New Director engine
`cfoundry deploy --new` SHALL create a new Agent Engine for the Director even when `agent_engine.id` is set. `--new` without `director` or `all` among the targets SHALL be a usage error.

#### Scenario: New engine
- **WHEN** `cfoundry deploy -a director --new` runs while `agent_engine.id` is set
- **THEN** a new engine is created and its ID is written to `config.yaml`

#### Scenario: New without the Director
- **WHEN** `cfoundry deploy -a critic --new` runs
- **THEN** it exits 2 before any `gcloud` call

### Requirement: Teardown command
`cfoundry teardown` SHALL run the project's teardown with the same meanings and exit codes: `--dry-run` prints what would be deleted and removed and deletes nothing; `--include-bucket` also deletes the images bucket. It SHALL ask for confirmation unless `--yes/-y` or `--dry-run` is given.

#### Scenario: Dry run
- **WHEN** `cfoundry teardown --dry-run` runs
- **THEN** it prints the resources and bindings, asks nothing, deletes nothing, and exits 0

#### Scenario: Skip the prompt
- **WHEN** `cfoundry teardown --yes` runs
- **THEN** teardown proceeds without asking, and the images bucket is kept

### Requirement: Local signing setup
`cfoundry setup signing` SHALL use `signing_service_account` when set, else `<project number>-compute@developer.gserviceaccount.com`. It SHALL grant the signed-in user `roles/iam.serviceAccountTokenCreator` on that service account only, write the address to `signing_service_account`, sign one test link, and exit 0 when the signing works. The grant SHALL be idempotent.

#### Scenario: First setup
- **WHEN** `cfoundry setup signing` runs with `signing_service_account` empty
- **THEN** the user gains the token-creator binding on the default compute service account only, `config.yaml` holds its address, a test link is signed, and it exits 0

#### Scenario: Run twice
- **WHEN** `cfoundry setup signing` runs again after a successful setup
- **THEN** the service account's policy still holds exactly one such binding for the user, and the project policy gains none

### Requirement: Signing grant propagation
When the test signing fails right after the grant, `cfoundry setup signing` SHALL retry for up to 2 minutes, then exit 1 saying the grant may need a few more minutes and naming `cfoundry setup signing --check`.

#### Scenario: Grant not yet applied
- **WHEN** the test signing keeps failing for 2 minutes after the grant
- **THEN** the command exits 1 with that message, and the binding and the `config.yaml` value stay in place

### Requirement: Signing check
`cfoundry setup signing --check` SHALL report the signing service account it would use, whether the user holds the token-creator binding on it, and whether a test link can be signed. It SHALL change nothing, and exit 0 only when signing works.

#### Scenario: Not set up
- **WHEN** `--check` runs and the user lacks the binding
- **THEN** it reports the missing binding, makes no grant, leaves `config.yaml` unchanged, and exits 1

### Requirement: Single-agent runners
`cfoundry agent strategist|copy|design|critic|pm` SHALL run that specialist in the CLI process, with no service to start, from a brief given as exactly one of `--brief/-b TEXT` or `--brief-file/-f PATH` (`-` reads stdin). It SHALL print the agent's final reply on stdout, unadorned, and diagnostics on stderr only with `--verbose`. Output checks SHALL warn on stderr, never fail.

#### Scenario: Brief from stdin
- **WHEN** `cfoundry agent strategist -f -` reads a brief from stdin
- **THEN** the Strategist's reply is printed on stdout and the command exits 0

#### Scenario: Two briefs
- **WHEN** both `-b` and `-f` are given
- **THEN** it exits 2 before any model call

### Requirement: Runners chain
Each runner that consumes upstream work SHALL read it from the stdout of the runner before it, saved to a file: `copy` and `design` take `--research/-r` (Strategist output; `design` passes on only its Key Strategic Insights), `design`, `critic` and `pm` take `--captions/-c` (Copywriter output), `critic` and `pm` take `--design/-d` (Designer output), and `pm` takes `--verdict/-v` (Critic output).

#### Scenario: Chained runs
- **WHEN** the Copywriter's stdout is saved to `captions.txt` and `cfoundry agent design -f brief.md -c captions.txt` runs
- **THEN** the Designer receives the brief and the three captions as one request and makes one image per caption

### Requirement: Strategist runner
`cfoundry agent strategist` SHALL accept `--query/-q TEXT` as another name for `--brief`. It SHALL warn on stderr for each expected section label missing from the reply.

#### Scenario: Missing section
- **WHEN** the Strategist's reply lacks one expected section label
- **THEN** the reply is still printed, stderr names the missing label, and the command exits 0

### Requirement: Copywriter runner
`cfoundry agent copy` SHALL warn on stderr, without failing, when the reply does not hold three captions, a caption lacks `CTA:`, a caption's hashtags fall outside 5–10, or two captions share a register.

#### Scenario: Two captions
- **WHEN** the Copywriter's reply holds two captions
- **THEN** both are printed, stderr warns about the count, and the command exits 0

### Requirement: Designer runner
`cfoundry agent design` SHALL exit 0 when at least one image was made and 1 when none was. `--download DIR` SHALL also save each image as `DIR/<concept slug>.<ext>`. An empty `GCS_IMAGES_BUCKET` SHALL be a usage error.

#### Scenario: Download
- **WHEN** `cfoundry agent design -f brief.md -c captions.txt --download out/` makes three images
- **THEN** stdout holds the three blocks with their `gs://` URIs, `out/` holds three image files, and the command exits 0

#### Scenario: No image made
- **WHEN** every image generation fails
- **THEN** the blocks show `Generated: ERROR` and the command exits 1

### Requirement: Image backend option
`cfoundry agent design --image-backend gemini|placeholder` SHALL use that backend for this run only, over `config.yaml`, as a shell variable would.

#### Scenario: Placeholder run
- **WHEN** `cfoundry agent design --image-backend placeholder` runs while `config.yaml` sets `gemini`
- **THEN** placeholder images are made and no image model is called

### Requirement: Critic runner
`cfoundry agent critic` SHALL send the full-review request built from the brief, `--captions`, `--design` and `--research`, listing captions that have no image. It SHALL exit 0 when the verdict approves all, 3 when it does not, and 1 when the verdict cannot be read.

#### Scenario: Not approved
- **WHEN** the Critic's verdict is All Approved NO
- **THEN** the verdict is printed on stdout and the command exits 3

### Requirement: Project Manager runner
`cfoundry agent pm` SHALL write the plan on stdout and exit 0 when the plan passes the plan checks, whatever Notion did, and 1 when it does not. `--no-notion` SHALL force a text-only plan; `--plan PATH` SHALL sync an existing plan only. `--plan` with `--no-notion` SHALL be a usage error.

#### Scenario: Text only
- **WHEN** `cfoundry agent pm -f brief.md -c captions.txt --no-notion` runs with Notion configured
- **THEN** no Notion call is made, the plan ends with the text-only Notion Status, and the command exits 0

#### Scenario: Sync without Notion
- **WHEN** `--plan plan.md --no-notion` is given
- **THEN** it exits 2 before any model call

### Requirement: Director inspection
`cfoundry agent director` SHALL print the Director's model, each registered remote tool with the URL it resolves to, and every specialist URL that is unset, without any model or network call.

#### Scenario: Partly configured
- **WHEN** only the Critic's URL is unset
- **THEN** four tools are listed with their URLs, the Critic is named as unset, and the command exits 0
