# How to Deploy Campaign Foundry

This guide deploys the whole system to Google Cloud:
- the five specialists as **Cloud Run** services;
- the Creative Director on **Vertex AI Agent Engine**, which Google's docs now call **Agent Runtime**.

It then covers running campaigns against the deployment, checking that it works, and tearing it down.

| | |
| --- | --- |
| **Prerequisite** | A working local setup: [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md), through Step 13 (signing image links). A local run is worth doing first: [How to Use the Creative Director](how-to-use-the-creative-director.md). Notion is optional |
| **Cost** | Deploying bills Cloud Build minutes and storage only. A campaign bills 3 image generations and 3 image reviews, plus up to 3 more of each per revision round, and the text-model calls. An idle deployment bills nothing to speak of ([section 7](#7-costs-timings-and-limits)) |
| **Time** | First deploy: about 27 minutes (specialists 20 min, Director 6.5 min). A campaign: 6.5–7.5 minutes. Teardown: 1 minute. All times were measured on 2026-12-09 |

* * *

## Contents

1. [What gets deployed](#1-what-gets-deployed)
2. [Before you deploy](#2-before-you-deploy)
3. [Deploy the specialists](#3-deploy-the-specialists)
4. [Deploy the Creative Director](#4-deploy-the-creative-director)
5. [Check the deployment](#5-check-the-deployment)
6. [Run a campaign](#6-run-a-campaign)
7. [Costs, timings and limits](#7-costs-timings-and-limits)
8. [Where to look](#8-where-to-look)
9. [Tear down](#9-tear-down)
10. [Troubleshooting](#10-troubleshooting)
11. [Related documents](#11-related-documents)

* * *

## 1. What Gets Deployed

[![Deployment topology](../design-docs/images/06-deployment.png)](../design-docs/images/06-deployment.puml)

| Part | Where | Created by |
| --- | --- | --- |
| Brand Strategist, Copywriter, Designer, Critic, Project Manager | Five Cloud Run services (`brand-strategist`, `copywriter`, `designer`, `critic`, `project-manager`), public agent cards | `deploy/deploy_all_specialists.py` |
| Notion credentials (optional) | Three Secret Manager secrets, mounted into the PM only | the same script |
| Creative Director | One Agent Engine resource; its ID goes into `config.yaml` | `deploy/deploy_orchestrator.py` |
| Two IAM grants | Signing: the Reasoning Engine service agent may sign as the signing service account (so image links open without a sign-in). Reading: the Vertex AI service agent may read the images bucket (so the Critic can review the `gs://` images) | the two deploy scripts; teardown removes them |

Each grant is made on one resource only (the signing account, the bucket), never at project level.

Every container installs exactly the versions in its agent's `uv.lock`, and the Director's requirements come from its lock too, so the deployed versions are the tested ones. After changing any dependency, rerun:

```bash
uv run python deploy/lock_agents.py
```

`tests/test_locks.py` fails until the locks match.

* * *

## 2. Before You Deploy

**APIs.** The setup guide's Step 6 enabled seven APIs. The deployment needs three more:
- Cloud Resource Manager: Agent Engine looks up the project when it starts, and logs an error without it.
- Telemetry and Cloud Trace: they carry the Director's traces.

```bash
gcloud services enable \
  cloudresourcemanager.googleapis.com \
  telemetry.googleapis.com \
  cloudtrace.googleapis.com
```

**Settings.** `config.yaml` needs:
- `gcp.project`;
- `cloud_run.region`, a real region such as `us-central1`, never `global`;
- `gcp.location`;
- `gemini.model` and `gemini.image_model`;
- `gcs.images_bucket`.

`signing_service_account` is optional; when it is empty, the default compute service account is used. Leave `agent_urls.*` and `agent_engine.*` empty: the deploy scripts fill them in.

**Your permissions.** The scripts run as your `gcloud` account, which needs to:
- deploy to Cloud Run and Agent Engine;
- create secrets;
- set IAM policy on the signing service account and on the bucket.

A project Owner has all of these.

**Check offline first.** This makes no network calls:

```bash
uv run cfoundry run --local --local-specialists --dry-run -f data/briefs/ecoflow.md
```

It checks the settings and prints the planned run. Every line should say `ok`.

* * *

## 3. Deploy the Specialists

```bash
uv run cfoundry deploy --agents strategist --agents copy --agents design --agents critic --agents pm
```

`uv run cfoundry deploy` with no `--agents` deploys the five specialists and then the Director (section 4) in one go. The script is the equivalent: `uv run python deploy/deploy_all_specialists.py`.

The script runs these steps in order:
1. It creates the Artifact Registry repository `cloud-run-source-deploy`. On a first deploy, gcloud prints its progress as `Warning: Create request issued for: [cloud-run-source-deploy]`. That line is harmless.
2. It grants the Vertex AI service agent read access to the images bucket, and prints the grant. If the grant fails, nothing is deployed.
3. It builds and deploys the five services **one after another**, which keeps Cloud Build within its polling quota. Along the way it:
   - stores the Notion secrets for the PM, if all three are set;
   - grants the Designer write access to the bucket;
   - updates each service so its agent card shows its public HTTPS address.
4. It writes the five URLs into `config.yaml` (`agent_urls`), keeping your comments.

**Measured:** 20 minutes for all five (about 4 minutes each).

**Deploy only some services** by naming them. Only those URLs are rewritten:

```bash
uv run cfoundry deploy -a pm                  # about 6 minutes
uv run cfoundry deploy -a critic -a design
```

With the script, use `--only`, which also takes folder and tool names: `uv run python deploy/deploy_all_specialists.py --only critic,design`.

If any service fails to deploy, the deploy lists it under "Not deployed" and exits 1. The URLs of the services that did deploy are still written. Rerun with `--only` for the ones that failed.

* * *

## 4. Deploy the Creative Director

```bash
uv run cfoundry deploy --agents director
```

The script is the equivalent: `uv run python deploy/deploy_orchestrator.py --action deploy`. With `cfoundry deploy` (all) or `--agents director` alongside specialists, the specialists go first and the Director is deployed with the URLs they just wrote; if a specialist fails, the Director is not deployed.

**First deploy (create).** With `agent_engine.id` empty, the script:
1. prints the five specialist URLs, the link lifetime and the signing account;
2. uploads the Director with its locked requirements (118 pinned packages);
3. creates the engine and writes `agent_engine.id` and `resource_name` into `config.yaml`.

**Measured:** 6.5 minutes.

In a project that has never had an Agent Engine, the Reasoning Engine service agent (`service-<number>@gcp-sa-aiplatform-re.iam.gserviceaccount.com`) doesn't exist until the first engine is created. The script notices this. It creates the engine first and makes the signing grant straight after, waiting up to about a minute for the new identity to appear.

**Later deploys (update in place).** With `agent_engine.id` set, the script grants first and then updates that engine. The ID stays the same and `config.yaml` is not touched. **Measured:** 3.7 minutes.

**Options:**
- `--new` creates a fresh engine even when an ID is set (`uv run cfoundry deploy -a director --new`; on its own `--new` must name the Director).
- If the configured engine no longer exists, the script stops and tells you to rerun with `--new`.
- `--auto-deploy-specialists` (script only) runs section 3 first; `cfoundry deploy` does the same.

The Director gets the specialists' URLs **at deploy time**. After you redeploy a specialist to a new URL, redeploy the Director too.

* * *

## 5. Check the Deployment

**Services and the engine.** `cfoundry status` fetches the five agent cards from the URLs in `config.yaml` and looks up the Agent Engine:

```bash
uv run cfoundry status
```

Six rows marked `up`, and exit code 0. A card counts as up when it returns HTTP 200 and carries the specialist's agent name (for example `brand_strategist`). A row marked `down` gives the reason, and the command exits 1. The card requests also wake scaled-to-zero services, so the first check after a quiet period can take up to 30 s per service.

To see one card in full: `uv run cfoundry card critic`.

**The grants:**

```bash
gcloud storage buckets get-iam-policy gs://<your-bucket>    # objectViewer for service-<number>@gcp-sa-aiplatform…
gcloud iam service-accounts get-iam-policy <signing account> # serviceAccountTokenCreator for service-<number>@gcp-sa-aiplatform-re…
```

**The deployed settings, without running anything:**

```bash
uv run cfoundry run --dry-run -f data/briefs/ecoflow.md
```

The output lists each check and the URLs. In this mode it labels the URLs as the local configuration's, because the deployed Director's URLs were fixed when it was deployed.

* * *

## 6. Run a Campaign

**With the CLI** (follow-up replies work when you run it in a terminal):

```bash
uv run cfoundry run -f data/briefs/borderline.md
uv run cfoundry run -b "Create a complete Instagram campaign for: Product: …; Target Audience: …; …"
```

**With the course's script.** It sends one message and prints the reply. With no argument it sends `data/briefs/ecoflow.md`:

```bash
uv run run_campaign.py
uv run run_campaign.py "Create a complete Instagram campaign for: Product: Loopa, a reusable glass coffee cup …"
```

Both print `session: <id>` first. They then stream:
- the Director's text;
- one `→ tool` line when it calls a specialist, and one `← tool` line when the reply comes back.

The final presentation ends with `Generated Images (links expire 24 h after the run):` and three signed links. Anyone with a link can open it until it expires.

**User ID.** Both use `CFOUNDRY_USER_ID` (default `cfoundry-user`) as the Agent Engine user ID.

**Exit codes:**

| Code | Meaning |
| --- | --- |
| 0 | Done |
| 1 | Error. This includes an empty `agent_engine.id`, which stops the run before any network call |
| 2 | Usage error (`cfoundry run` only) |
| 130 | Ctrl-C |

**Ctrl-C** stops the client only. The run **may continue on Agent Engine (and keep spending)** until it finishes.

**Write the brief in full.** One message runs one turn. A vague brief makes the Director ask a clarifying question, which ends a non-interactive run. Use the template in the README, even for a one-line brief.

* * *

## 7. Costs, Timings and Limits

**Measured on 2026-12-09:**

| Step | Time | Billed images |
| --- | --- | --- |
| Specialists, first deploy | 1207 s (20 min) | 0 |
| One specialist (`--only pm`) | 354 s | 0 |
| Director, create | 387 s | 0 |
| Director, update | 218–224 s | 0 |
| Campaign, approved after 1 revision round (`run_campaign.py`) | 437 s | 4 (3 + 1 regenerated) |
| Campaign, approved on the first pass (`cfoundry run -f data/briefs/borderline.md`) | 389 s | 3 |
| PM alone, with Notion (a direct A2A request) | 32–79 s | 0 |
| Teardown | 58 s | 0 |

**Idle cost.**
- **Agent Engine:** compute is billed at $0.085/vCPU-h and $0.009/GiB-h, rounded to the second. *"For Runtime, idle time spent waiting for the next prompt between turns is not billed"* ([pricing](https://cloud.google.com/vertex-ai/pricing)). And *"while this feature is in Preview, even if you configure a higher number of minimum instances, you won't be billed for time when an agent is idle"* ([deploy an agent](https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/runtime/deploy-an-agent)). Session storage is billed at $0.30/GiB-month.
- **Cloud Run:** services run with `--min-instances=0`.
- **So:** a deployment left idle costs next to nothing today. Tear it down after a demo anyway: the Preview billing note may change.

**The 15-minute limit.** *"The maximum duration for a streamQuery request is 15 minutes"* ([use an ADK agent](https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/runtime/use-an-adk-agent)). A campaign is one request. The measured campaigns took 6.5–7.5 minutes, and local runs with two revision rounds took about 9. A slow image quota could push a two-round campaign towards the limit.

**Quotas** (per project and region; [quotas](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/quotas)):
- 10 engine create/update/delete operations per minute;
- 90 queries per minute.

Neither matters at demo scale.

* * *

## 8. Where to Look

**Session ID.** This is the first line of every run (`session: …`). Quote it when you look for a run's trace, and pass it to follow-ups.

**Traces.** Open [Trace Explorer](https://console.cloud.google.com/traces/explorer) for the project and filter to the run's time window. The Director's spans arrive through the OTLP telemetry API. The older Cloud Trace v1 `traces.list` API **doesn't show them**, so use the console.

**Specialist logs (Cloud Run).** Each specialist logs its own lines at INFO:
- the PM logs `Notion configured (data sources: …)` at start;
- the PM logs one `Notion tool call N: <tool>` line per Notion call, with the tool name only.

```bash
gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="project-manager"' \
  --limit=100 --format="value(timestamp,textPayload)" | grep ai_creative_studio
```

**Director logs (Agent Engine).** These include its model requests and A2A calls, and any startup error:

```bash
gcloud logging read 'resource.type="aiplatform.googleapis.com/ReasoningEngine"' --limit=100 \
  --format="value(timestamp,textPayload)"
```

**The engine in the console:** <https://console.cloud.google.com/vertex-ai/reasoning-engines>.

* * *

## 9. Tear Down

Always dry-run first. The dry run prints everything that would be deleted or removed, and asks nothing:

```bash
uv run cfoundry teardown --dry-run
uv run cfoundry teardown               # type yes (or add --yes to skip the prompt)
```

`cfoundry teardown` runs `deploy/teardown_gcp.sh` with the same options and exit codes; `bash deploy/teardown_gcp.sh [--dry-run] [--include-bucket]` is the equivalent.

The teardown runs these steps in order:
1. It removes the two grants. A grant that is already gone is reported as `Not found (already removed)` and skipped.
2. It deletes:
   - the five services;
   - the Agent Engine;
   - the Artifact Registry repository;
   - the staging and run-sources buckets;
   - the three Notion secrets.

**The images bucket is kept by default**, with its images, so the links in a recent campaign keep working until they expire. To delete it too:

```bash
uv run cfoundry teardown --include-bucket
```

**Measured:** 58 seconds.

**Check the result:**

```bash
gcloud run services list --region=<region>          # nothing listed
gcloud storage buckets list --project=<project>     # only the images bucket, unless --include-bucket
```

**What stays in Cloud Build.** Cloud Build's history still lists one record per container build (5 per full specialist deploy, 1 per `--only` service). The teardown can't remove them, because Google offers no way to delete a build record. Nothing billable is left behind:
- the built images were in the Artifact Registry repository, which the teardown deletes;
- the uploaded sources were in the run-sources bucket, which it also deletes;
- the build logs stay in Cloud Logging's default bucket, are kept for 30 days and then removed automatically, at no charge at this volume.

**Afterwards:**
- Clear `agent_urls.*` and `agent_engine.*` in `config.yaml` before your next local run, or use `cfoundry run --local --local-specialists`.
- Notion pages from deployed runs stay in Notion; see [cleaning up Notion pages](how-to-use-the-project-manager.md).

* * *

## 10. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Director deploy: `Service account service-<number>@gcp-sa-aiplatform-re… does not exist` and the deploy stops | The first engine was created, but the new service agent didn't appear within about a minute | Run the command the script prints (it grants `roles/iam.serviceAccountTokenCreator` on the signing account), or just rerun the deploy: it updates and grants |
| A grant fails with `PERMISSION_DENIED` | Your account can't set IAM policy on the signing account or the bucket | Use an account with those rights (for example a project Owner) |
| A Cloud Run revision fails to start: `Exec format error` on `/app/.venv/bin/python` | A local `.venv` was copied into the image | Each specialist's `.dockerignore` keeps `.venv/` out; check it is still there |
| Specialist deploy exits 1 with "Not deployed: …" | One or more builds failed; the others are deployed | Read the error above it, then rerun with `--only <name>` |
| `cfoundry run` or `run_campaign.py`: `agent_engine.id is empty in config.yaml` | The Director isn't deployed, or teardown cleared it | Section 4, or use `cfoundry run --local` |
| `assert self._connector is not None` from the genai client | An older `_remote.py` closed its client too early | Fixed (the client is kept for the process's life); update your checkout |
| Agent Engine log: `Failed to look up the project's other identifier` | The Cloud Resource Manager API is off | Section 2, then redeploy the Director |
| No traces found through the v1 API | The v1 `traces.list` API doesn't show OTLP-ingested spans | Use Trace Explorer (section 8) |
| A campaign stops after about 15 minutes | The `streamQuery` time limit | Rerun. The images and Notion pages already made remain. Fewer revision rounds keep it shorter |
| Image links come back unsigned, or open as `AccessDenied` | The signing grant is missing | Check the grant (section 5); rerun the Director deploy |
| The Critic's image reviews fail on Cloud Run | The bucket read grant is missing | Check the grant (section 5); rerun the specialist deploy (any `--only`) |
| PM never writes to Notion | A Notion secret is missing (the deploy names it), or the database is not shared with the integration | Set all three in `.env` and redeploy the PM; see the PM guide |
| Deploy stalls on Cloud Build polling | The Cloud Build rate limit (60 requests per minute per user) | Wait a minute and rerun; the deploy is sequential on purpose |

More symptoms are in [`project_context.md` §9.5](../design-docs/project_context.md#95-deployment--teardown).

* * *

## 11. Related Documents

* [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md): the local setup this guide builds on.
* [How to Use the Creative Director](how-to-use-the-creative-director.md): local runs, reading the final campaign, follow-ups.
* [Demo script](demo-script.md): a timed walk-through of a deployed run.
* [`cfoundry` CLI index](cfoundry-cli.md): every command and its status.
* [`project_context.md` §9.5](../design-docs/project_context.md#95-deployment--teardown): deployment and teardown in the design.
* The specs: [`settings-and-deploy`](../../openspec/specs/settings-and-deploy/spec.md) and [`creative-director`](../../openspec/specs/creative-director/spec.md).
