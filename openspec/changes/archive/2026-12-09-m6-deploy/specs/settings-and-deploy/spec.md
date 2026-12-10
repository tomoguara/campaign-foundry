## ADDED Requirements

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

## MODIFIED Requirements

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
