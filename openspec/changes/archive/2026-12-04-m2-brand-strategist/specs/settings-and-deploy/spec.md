# Spec Delta

## Purpose

Defines how every Campaign Foundry entry point (agents, the `cfoundry` CLI, deploy scripts, and teardown) obtains its settings from `config.yaml` and secrets from `.env`, and how deploy results are written back to `config.yaml`.

## ADDED Requirements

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
Teardown SHALL delete the image bucket named by `GCS_IMAGES_BUCKET` (with any `gs://` prefix removed), not a bucket name derived from the project.

#### Scenario: Custom bucket name
- **WHEN** `gcs.images_bucket` is `my-own-bucket`
- **THEN** teardown targets `gs://my-own-bucket` and not `gs://<project>-campaign-images`

### Requirement: Teardown dry run
Teardown SHALL offer a dry run that prints the resolved project, region, services, Agent Engine, and buckets it would delete, then exits 0 without deleting anything or asking for confirmation.

#### Scenario: Dry run
- **WHEN** teardown runs with `--dry-run`
- **THEN** it prints what it would delete and exits 0
- **AND** no `gcloud` delete command runs
