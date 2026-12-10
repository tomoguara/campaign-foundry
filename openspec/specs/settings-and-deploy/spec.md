# settings-and-deploy Specification

## Purpose

Defines how every Campaign Foundry entry point (agents, the `cfoundry` CLI, deploy scripts, and teardown) obtains its settings from `config.yaml` and secrets from `.env`, and how deploy results are written back to `config.yaml`.

## Requirements

### Requirement: Settings precedence
Every entry point SHALL resolve each setting in this order: a value already in the environment (shell or deploy-injected), then `.env`, then `config.yaml`. An empty value SHALL count as not set.

#### Scenario: Shell wins
- **WHEN** `GEMINI_MODEL` is set in the shell and `config.yaml` sets a different `gemini.model`
- **THEN** the entry point uses the shell value

### Requirement: Agents load settings locally
Each of the six agents SHALL load `.env` and `config.yaml` when it starts, wherever the process is started from, so no manual export is needed before `adk web` or before running an agent as a service.

#### Scenario: adk web without the export
- **WHEN** a fresh terminal runs `uv run adk web agents` without the `eval` export line
- **THEN** chatting with any agent uses the project, Vertex AI routing, and model from `config.yaml`

#### Scenario: Started outside the repo root
- **WHEN** an agent's `agent.py` is run with the working directory outside the repository
- **THEN** it still loads the repository's `config.yaml` and `.env`

### Requirement: Agents run without the settings package
In a deployed container, which does not include the `campaign_foundry` package, an agent SHALL start normally and take its settings from the environment injected by the deploy.

#### Scenario: Package absent
- **WHEN** an agent starts and `campaign_foundry` cannot be imported
- **THEN** the agent starts without error and reads settings from the environment

### Requirement: Invalid configuration fails loudly
When `config.yaml` is malformed or contains an unknown key, agents and `cfoundry` SHALL stop with an error naming the file and the problem, rather than continue with missing settings. `cfoundry` SHALL exit with code 2.

#### Scenario: Unknown key in the CLI
- **WHEN** `config.yaml` contains a key that has no mapping and the user runs any `cfoundry` command, including with `--help`
- **THEN** `cfoundry` prints a one-line error naming the key and exits 2

#### Scenario: Unknown key in an agent
- **WHEN** `config.yaml` contains an unknown key and an agent module is imported
- **THEN** the import fails with the configuration error

### Requirement: CLI loads settings once
`cfoundry` SHALL load settings once, before any command runs, so every command family sees the same resolved environment.

#### Scenario: Setting visible to a command
- **WHEN** `config.yaml` sets `port_base: 9101` and the shell does not set `CFOUNDRY_PORT_BASE`
- **THEN** every `cfoundry` command resolves local ports from 9101

### Requirement: Tests never load developer settings
The offline test suite SHALL NOT load the developer's `config.yaml` or `.env`, so its results do not depend on the machine and no secret enters the test process.

#### Scenario: CLI test run
- **WHEN** `uv run pytest -q` runs CLI tests from the repository root
- **THEN** no variable from the developer's `config.yaml` or `.env` appears in the test process environment

### Requirement: Deploy results written to config.yaml
After deploying, the deploy scripts SHALL write the five specialist URLs and the Agent Engine ID and resource name into `config.yaml`. They SHALL change only those values and keep every comment and other line unchanged. `.env` SHALL NOT be written.

#### Scenario: URLs written back
- **WHEN** the specialist deploy finishes with five service URLs
- **THEN** `config.yaml` holds the URLs under `agent_urls`, every comment is unchanged, and the file still loads without error

#### Scenario: Key line missing
- **WHEN** a value cannot be written because its key line is missing or not a single-line value
- **THEN** the deploy reports which values to set by hand and does not corrupt the file

#### Scenario: No config.yaml
- **WHEN** a deploy script starts and no `config.yaml` exists
- **THEN** it stops with a message pointing to the setup step that creates `config.yaml`

### Requirement: Deploy scripts read settings through the loader
The deploy scripts SHALL read settings with the same precedence as every other entry point, before any setting is used. Legacy variable names (`GCP_PROJECT_ID`, `PROJECT_ID`, `GCP_REGION`, `LOCATION`, `REGION`) SHALL remain fallbacks after the canonical names.

#### Scenario: Canonical settings only
- **WHEN** `config.yaml` sets `gcp.project` and `cloud_run.region` and no legacy variable is set
- **THEN** the deploy scripts use that project and region without prompting

### Requirement: Export bridge
`python -m campaign_foundry.config --export` SHALL print one shell `export` line for every `config.yaml` value. With `--keep-set` it SHALL omit variables already set in its environment. It SHALL exit non-zero with nothing on stdout when `config.yaml` is missing or invalid.

#### Scenario: Plain export
- **WHEN** `GEMINI_MODEL` is set in the shell and `--export` runs
- **THEN** the output includes an export line for `GEMINI_MODEL` with the `config.yaml` value

#### Scenario: Keep-set export
- **WHEN** `GEMINI_MODEL` is set in the shell and `--export --keep-set` runs
- **THEN** the output contains no export line for `GEMINI_MODEL`

### Requirement: Teardown resolves canonical settings
Teardown SHALL read `config.yaml` through the keep-set export bridge. It SHALL resolve the project from `GOOGLE_CLOUD_PROJECT` and the region from `CLOUD_RUN_REGION` first, keeping the legacy names as fallbacks, in all of its steps, including the Agent Engine deletion.

#### Scenario: Canonical settings
- **WHEN** `config.yaml` sets the project and region and no legacy variable is set
- **THEN** teardown shows that project and region and does not prompt for the project

#### Scenario: Bridge fails
- **WHEN** `config.yaml` is missing or invalid
- **THEN** teardown stops before deleting anything

### Requirement: Teardown deletes the configured bucket
Teardown SHALL keep the image bucket by default. With `--include-bucket` it SHALL delete the image bucket named by `GCS_IMAGES_BUCKET` (with any `gs://` prefix removed), not a bucket name derived from the project.

#### Scenario: Custom bucket name
- **WHEN** `gcs.images_bucket` is `my-own-bucket` and teardown runs with `--include-bucket`
- **THEN** teardown targets `gs://my-own-bucket` and not `gs://<project>-campaign-images`

#### Scenario: Default keeps the bucket
- **WHEN** teardown runs without `--include-bucket`
- **THEN** the image bucket and its objects still exist afterwards, and the staging and run-sources buckets are deleted

### Requirement: Teardown dry run
Teardown SHALL offer a dry run that prints the resolved project, region, services, Agent Engine, buckets, and IAM bindings it would delete or remove, and whether the image bucket is kept, then exits 0 without deleting anything or asking for confirmation.

#### Scenario: Dry run
- **WHEN** teardown runs with `--dry-run`
- **THEN** it prints what it would delete and exits 0
- **AND** no `gcloud` delete command runs

#### Scenario: Dry run shows the bucket choice
- **WHEN** teardown runs with `--dry-run` and without `--include-bucket`
- **THEN** it lists the image bucket as kept and the two IAM bindings as to be removed

### Requirement: Notion data source names are settings
`config.yaml` SHALL accept `notion.projects_data_source` and `notion.tasks_data_source`, mapped to `NOTION_PROJECTS_DATA_SOURCE` and `NOTION_TASKS_DATA_SOURCE`. The example configuration SHALL ship `Projects` and `Tasks`. No code SHALL supply a default for either name. The Notion token and database IDs SHALL remain secrets in `.env` only.

#### Scenario: Names from config.yaml
- **WHEN** `config.yaml` sets `notion.projects_data_source: Projects` and the shell does not set `NOTION_PROJECTS_DATA_SOURCE`
- **THEN** every entry point sees `NOTION_PROJECTS_DATA_SOURCE=Projects`

#### Scenario: Secret key in config.yaml
- **WHEN** `config.yaml` contains a `notion.token` key
- **THEN** loading fails with the unknown-key error

### Requirement: Deploy forwards the data source names
The specialist deploy SHALL pass `NOTION_PROJECTS_DATA_SOURCE` and `NOTION_TASKS_DATA_SOURCE` to the Project Manager service as plain environment variables when they are set, and SHALL NOT pass them to any other service.

#### Scenario: Names forwarded
- **WHEN** the specialist deploy runs with both names set
- **THEN** the Project Manager's deploy command sets both variables and no other service's command does

### Requirement: Notion secrets stored all or none
The specialist deploy SHALL store the Notion secrets in Secret Manager only when `NOTION_TOKEN`, `NOTION_PROJECT_DATABASE_ID`, and `NOTION_TASKS_DATABASE_ID` are all set. With one or two set, it SHALL warn, naming the missing variables, and store none. It SHALL never print a secret value.

#### Scenario: Tasks ID missing
- **WHEN** the deploy runs with the token and the projects database ID set but not the tasks database ID
- **THEN** no Notion secret is stored, the Project Manager deploys without Notion secrets, and the warning names `NOTION_TASKS_DATABASE_ID`

#### Scenario: All three set
- **WHEN** all three Notion values are set
- **THEN** the deploy stores three secrets and references all three in the Project Manager's deploy command

### Requirement: Image link lifetime is a setting
`config.yaml` SHALL accept `image_links.expiry_hours`, mapped to `IMAGE_LINK_EXPIRY_HOURS`, and the example configuration SHALL ship it as `24` with a comment giving the allowed range 1–168.

#### Scenario: Lifetime from config.yaml
- **WHEN** `config.yaml` sets `image_links.expiry_hours: 48` and the shell does not set `IMAGE_LINK_EXPIRY_HOURS`
- **THEN** every entry point sees `IMAGE_LINK_EXPIRY_HOURS=48`

### Requirement: Text model is required
Every agent, the Critic's image review, and both deploy scripts SHALL take the text model only from `GEMINI_MODEL`, with no hardcoded fallback model. When it is unset or empty they SHALL stop with an error that names `gemini.model` in `config.yaml` and `GEMINI_MODEL`.

#### Scenario: Agent without a model
- **WHEN** any of the six agent modules is imported with `GEMINI_MODEL` unset
- **THEN** the import fails with the error naming `gemini.model`

#### Scenario: Deploy without a model
- **WHEN** a deploy script starts with `GEMINI_MODEL` unset
- **THEN** it stops before any `gcloud` or Vertex AI call with the error naming `gemini.model`

#### Scenario: Image review without a model
- **WHEN** the Critic's image review runs with `GEMINI_MODEL` unset
- **THEN** it returns an error result naming `gemini.model` and makes no model call

### Requirement: Orchestrator deploy updates the existing engine
When `agent_engine.id` is set, the orchestrator deploy SHALL update that Agent Engine in place and keep its ID; when it is empty, or with `--new`, it SHALL create a new engine and write its ID and resource name to `config.yaml`.

#### Scenario: Redeploy after a prompt fix
- **WHEN** the orchestrator deploy runs with `agent_engine.id` set
- **THEN** the same engine is updated and `agent_engine.id` is unchanged

#### Scenario: Forced new engine
- **WHEN** the orchestrator deploy runs with `--new` and `agent_engine.id` set
- **THEN** a new engine is created and its ID replaces the old one in `config.yaml`

### Requirement: Orchestrator requirements match the tested versions
`agents/creative_director/pyproject.toml` SHALL declare every package the Director needs on Agent Engine. The orchestrator deploy SHALL send the Director's full locked dependency set from its own `uv.lock`, every version pinned and equal to the root `uv.lock`'s, and no hand-written list.

#### Scenario: Version drift
- **WHEN** the root `uv.lock` pins `google-genai` to a version
- **THEN** the deploy's requirements pin `google-genai` to that same version

#### Scenario: Undeclared runtime package
- **WHEN** the Director's code imports a package that `agents/creative_director/pyproject.toml` does not declare
- **THEN** an offline test names the package

### Requirement: Specialist builds are locked
Each specialist directory SHALL ship a `uv.lock`, and its container build SHALL install from it. Every package version in an agent's lock that also appears in the root `uv.lock` SHALL match the root version; an offline test SHALL fail on any mismatch.

#### Scenario: Stale agent lock
- **WHEN** the root `uv.lock` is upgraded and an agent's `uv.lock` is not regenerated
- **THEN** the offline test names the agent and the package that differ

### Requirement: Orchestrator environment
The orchestrator deploy SHALL give the Director `GEMINI_MODEL`, the five specialist URLs, `SIGNING_SERVICE_ACCOUNT`, `IMAGE_LINK_EXPIRY_HOURS`, and all four OpenTelemetry flags from `telemetry.*`. The specialist deploy SHALL pass no OpenTelemetry flag to Cloud Run.

#### Scenario: Link lifetime forwarded
- **WHEN** `config.yaml` sets `image_links.expiry_hours: 48` and the Director is deployed
- **THEN** the deployed Director's environment holds `IMAGE_LINK_EXPIRY_HOURS=48`

#### Scenario: Tracing flags
- **WHEN** the Director is deployed
- **THEN** its environment holds all four OpenTelemetry flags, and no Cloud Run service has any of them

### Requirement: Deployed Director may sign links
The orchestrator deploy SHALL grant the Vertex AI Reasoning Engine service agent `roles/iam.serviceAccountTokenCreator` on the signing service account only, never at project level. The grant SHALL be idempotent and printed.

#### Scenario: Grant on deploy
- **WHEN** the orchestrator deploy runs twice
- **THEN** the signing service account's policy holds exactly one such binding for the Reasoning Engine service agent, and the project policy gains none

#### Scenario: First engine in the project
- **WHEN** the orchestrator deploy creates the project's first Agent Engine, so the Reasoning Engine service agent does not exist yet
- **THEN** the deploy creates the engine, records its ID, and makes the grant right after, waiting briefly for the service agent to appear; if the grant still fails it stops with the exact command to run

### Requirement: Critic may read the images
The specialist deploy SHALL grant the Vertex AI service agent `roles/storage.objectViewer` on the images bucket only, before any deployed review runs. The grant SHALL be idempotent and printed.

#### Scenario: Grant on deploy
- **WHEN** the specialist deploy runs
- **THEN** the images bucket's policy grants the Vertex AI service agent `roles/storage.objectViewer`, and the project policy gains no such binding

### Requirement: Specialist deploy subset
The specialist deploy SHALL accept `--only` with one or more specialist names and deploy only those, writing back only their URLs; an unknown name SHALL stop the deploy before anything is deployed.

#### Scenario: One service
- **WHEN** the specialist deploy runs with `--only critic`
- **THEN** only the Critic is deployed and only `agent_urls.critic` changes in `config.yaml`

#### Scenario: Unknown name
- **WHEN** the specialist deploy runs with `--only critc`
- **THEN** it stops with an error naming `critc` and deploys nothing

### Requirement: Orchestrator test run uses the canonical brief
The orchestrator deploy's test action SHALL send `data/briefs/ecoflow.md` to the deployed Director.

#### Scenario: Test action
- **WHEN** the orchestrator deploy runs its test action
- **THEN** the brief sent is the content of `data/briefs/ecoflow.md`

### Requirement: Campaign script reads settings
`run_campaign.py` SHALL resolve its settings through the loader, with the same precedence as every other entry point. It SHALL stop before any network call with an error naming `agent_engine.id` when that is empty, and SHALL take the user ID from `CFOUNDRY_USER_ID` (default `cfoundry-user`).

#### Scenario: Settings in config.yaml only
- **WHEN** `config.yaml` sets the project, region, and `agent_engine.id`, and neither the shell nor `.env` does
- **THEN** `run_campaign.py` addresses `projects/<project>/locations/<region>/reasoningEngines/<id>`

#### Scenario: Nothing deployed
- **WHEN** `run_campaign.py` runs with `agent_engine.id` empty
- **THEN** it stops with the error naming `agent_engine.id` and makes no network call

### Requirement: Campaign script brief
`run_campaign.py` SHALL send its first command-line argument as the brief when one is given, and the content of `data/briefs/ecoflow.md` otherwise. It SHALL print the session ID before the streamed campaign.

#### Scenario: One-line brief
- **WHEN** `uv run run_campaign.py "Instagram launch for a reusable coffee cup, budget $1,000"` runs
- **THEN** that sentence is the message sent to the deployed Director

#### Scenario: Default brief
- **WHEN** `uv run run_campaign.py` runs with no argument
- **THEN** the message sent is the content of `data/briefs/ecoflow.md`

### Requirement: Teardown removes the deploy grants
Teardown SHALL remove the two bindings the deploys add: the Reasoning Engine service agent's token-creator binding on the signing service account and the Vertex AI service agent's viewer binding on the images bucket. A binding that is already gone SHALL be reported and skipped without error.

#### Scenario: After a full deploy
- **WHEN** teardown runs after both deploys
- **THEN** neither binding exists afterwards

#### Scenario: Bucket kept
- **WHEN** teardown runs without `--include-bucket`
- **THEN** the viewer binding is removed from the kept bucket
