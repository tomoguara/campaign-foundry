# Proposal

## Why

Nothing is deployed yet. `m6-director` made the full pipeline work locally, but M6's acceptance needs it deployed: five specialists on Cloud Run, the Director on Agent Engine, a campaign from a one-line brief, the revision loop firing and approving with the trace as evidence, and a clean teardown (explore doc §19, items 3–6). The deploy and run scripts have known gaps that would break or mislead a first deploy:
- `run_campaign.py` reads `.env` only, so it builds `projects/None/…` (K23).
- The deployed Director cannot sign image links (K24).
- The orchestrator gets two of its four tracing flags (K5).
- Container builds are unlocked (K25).
- Every orchestrator deploy creates a new engine.
- Teardown deletes the images bucket that the setup guide created.

## What Changes

Source: the explore doc's decisions [Q]–[Z] and [AB] (the author's explore notes, not published), plus two follow-ups from `m6-director`.

- **Orchestrator deploy** (`deploy/deploy_orchestrator.py`):
  - updates the engine when `agent_engine.id` is set and creates one otherwise; `--new` forces a new one ([U]);
  - derives its requirements from `agents/creative_director/pyproject.toml`, with exact versions from the root `uv.lock` ([S]);
  - forwards all four OTEL flags (K5, [T]) and `IMAGE_LINK_EXPIRY_HOURS` (`m6-director` follow-up);
  - grants the Reasoning Engine service agent `roles/iam.serviceAccountTokenCreator` on the compute service account only, so deployed links are signed (K24, [Q]);
  - `--action test` uses `data/briefs/ecoflow.md`;
  - the starter's leftover debugging output is removed.
- **Specialist deploy** (`deploy/deploy_all_specialists.py`):
  - `--only <names>` ([V]);
  - grants the Vertex AI service agent `roles/storage.objectViewer` on the images bucket up front, so the deployed Critic can read the images ([R]);
  - a `uv.lock` per agent, checked offline against the root lock (K25, [S]);
  - the "parallel" docstring is fixed (K8);
  - `min-instances=0` and the PM's 300 s timeout stay.
- **Running a deployed campaign:**
  - `run_campaign.py` loads settings with `load_settings()`, fails fast with a hint when `agent_engine.id` is empty, and uses `CFOUNDRY_USER_ID` (K23, [T]);
  - `cfoundry run` gains its default mode, which streams from Agent Engine with the same session ID, follow-up and exit-code rules as `--local`, and `--dry-run` (project D3, [Z]);
  - both share one streaming helper.
- **Teardown** (`deploy/teardown_gcp.sh`):
  - **BREAKING**: the images bucket is kept by default, and `--include-bucket` deletes it ([W]);
  - teardown removes the [Q] and [R] grants;
  - `--dry-run` lists them.
- **Docs:**
  - a new `docs/how-to-guide/how-to-deploy-campaign-foundry.md`, covering deploy, status, run, costs, teardown and troubleshooting ([AB]);
  - a written demo script ([X]);
  - `project_context.md` §9.5 no longer says the deploy writes `.env` (K26);
  - the CLI index, README and `project_context.md` updated.
- **Verification:**
  - offline tests for every deploy, run and teardown change;
  - manual, recorded deployed checks:
    - Agent Engine pricing and limits read before the first deploy ([Y]);
    - `"signed": true` deployed (K24);
    - the Critic's bucket read;
    - one Notion PM request on Cloud Run (K19);
    - a one-line-brief campaign;
    - the borderline loop firing and approving, with its trace ([X]);
    - teardown, with empty listings afterwards ([W]).

## Capabilities

### New Capabilities

None. Under [B], deployment requirements live in `settings-and-deploy`, and the `cli` spec arrives with `m6-cli`.

### Modified Capabilities

- `settings-and-deploy`:
  - the orchestrator deploy (update or create, derived requirements, tracing flags, forwarded link lifetime, signing grant);
  - the specialist deploy (`--only`, the Critic's bucket-read grant, locked builds);
  - `run_campaign.py` settings;
  - teardown (bucket kept by default, grants removed, dry run lists them).
- `creative-director`: the deployed run, meaning `cfoundry run`'s default mode and `--dry-run`, next to its existing local-run requirements, and signed links when deployed.

## Impact

- **Code:**
  - `deploy/deploy_orchestrator.py`, `deploy/deploy_all_specialists.py`, `deploy/teardown_gcp.sh`;
  - `run_campaign.py`;
  - `src/campaign_foundry/cli/run.py`, plus a shared streaming helper;
  - new `agents/*/uv.lock`.
- **Tests:** `tests/test_deploy.py`, `tests/test_cli.py`, teardown dry-run tests, and lock checks.
- **GCP resources:**
  - five Cloud Run services and one Agent Engine;
  - two scoped IAM grants, both removed by teardown;
  - the staging and run-sources buckets.
  - The images bucket is kept.
- **Cost** (free-trial credit):
  - Cloud Build for five builds per specialist deploy;
  - Agent Engine runtime; whether an idle engine costs anything is read before the first deploy;
  - deployed runs always generate real images, because the deploy never passes `IMAGE_BACKEND`. The one-line-brief campaign and the borderline run bill about 6 images, or up to 18 if both use two revision rounds.
- **Docs:** the new deploy guide and demo script, the CLI index, README and `project_context.md`.
- **Out of scope** (`m6-cli`):
  - `cfoundry setup signing` and the default signing service account ([AC]);
  - `deploy`, `teardown`, `status`, `card` and `config` as CLI commands;
  - the `agent *` runners.
