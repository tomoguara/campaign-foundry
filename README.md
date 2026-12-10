# Campaign Foundry

**One short brief in, a complete Instagram campaign out.**

Campaign Foundry is a distributed multi-agent system built with Google's Agent Development Kit (ADK). From a single campaign brief it produces:
*   audience, competitor, and trend research;
*   three caption variations;
*   real generated images;
*   an automated quality review that sends weak work back for revision;
*   a project timeline, optionally synced to Notion.

Each agent is an independent service. The agents talk to each other over the open Agent-to-Agent (A2A) protocol.

> **Status (2026-12-09): all six milestones (M1–M6) are done.** Every agent works on its own and in the full pipeline, locally and deployed on Google Cloud (the specialists on Cloud Run, the Director on Agent Engine), and the `cfoundry` CLI covers setup, runs, deployment, checks and teardown. See [Status](#status).

* * *

## How It Works

![Campaign Foundry, Level 1](docs/design-docs/images/02-level1.png)

A marketer sends one brief to the **Creative Director**, the orchestrator running on Vertex AI Agent Engine. The Director calls five specialists, each a separate A2A service on Cloud Run:

| Agent | Role |
| --- | --- |
| **Brand Strategist** | Researches the audience, 2–3 competitors, and 3–5 trends with Google Search. Research only, never copy |
| **Copywriter** | Writes exactly three captions in three different tones, using an ADK Skill for Instagram copywriting |
| **Designer** | Generates one image per caption with Gemini and stores it in Cloud Storage |
| **Critic** | Scores copy and visuals and returns a strict APPROVED / NEEDS_REVISION verdict |
| **Project Manager** | Builds a dated plan (timeline, tasks, budget, milestones); can write it to Notion through MCP, behind a write guard |

Specialists never call each other: everything goes through the Director. When the Critic asks for changes, the Director sends the work back to the Copywriter or the Designer, for at most two revision rounds. Only approved work reaches planning.

The full design is in [`docs/design-docs/project_context.md`](docs/design-docs/project_context.md). It covers data contracts, the revision loop, retries, configuration, and deployment.

* * *

## Status

| Milestone | Scope | Status |
| --- | --- | --- |
| M1 | Environment and Google Cloud foundation | ✅ Done |
| M2 | Brand Strategist & Copywriter | ✅ Done |
| M3 | Designer and image generation | ✅ Done |
| M4 | Critic and quality gate | ✅ Done |
| M5 | Project Manager and Notion (MCP) | ✅ Done |
| M6 | Creative Director, A2A wiring, deployment, demo | ✅ Done: local pipeline (`m6-director`), deployment (`m6-deploy`), the whole CLI (`m6-cli`) |

**Works today**:
*   Each specialist on its own: in the ADK dev UI, as a local A2A service, through `cfoundry agent <name>`, and through its live tests.
*   The whole pipeline locally (`cfoundry dev up`, then `cfoundry run --local --local-specialists`), with the revision loop and signed image links.
*   The deployed system: five Cloud Run services and the Director on Agent Engine (`cfoundry deploy`), checked with `cfoundry status`, run with `cfoundry run` or `run_campaign.py`, removed with `cfoundry teardown`.
*   Real images in Cloud Storage, or free placeholder images for development.
*   The optional Notion sync through MCP, behind a write guard that never deletes.
*   Settings from `config.yaml`, `.env` or the shell, and an offline test suite (`uv run pytest -q`).

* * *

## Getting Started

You need `uv`, the Google Cloud CLI, and a Google Cloud project with billing and these APIs: Vertex AI, Cloud Run, Cloud Storage, Secret Manager, Artifact Registry. Every command below runs from the repository root.

### 1. Set Up

The [setup guide](docs/how-to-guide/how-to-set-up-campaign-foundry.md) walks through every step: project, APIs, credentials, bucket, `config.yaml`. The short version:

```bash
git clone <repo-url> campaign-foundry && cd campaign-foundry
uv sync                                    # install dependencies (Python 3.11 or 3.12)
cp config.example.yaml config.yaml         # then fill in your project, region, bucket
cp .env.example .env                       # optional: the Notion token and database IDs
gcloud auth application-default login      # credentials for Vertex AI
uv run cfoundry config                     # each setting, its value and its source
```

**Configuration**: non-secret settings (project, region, bucket, models) go in `config.yaml`, and secrets (the Notion token and database IDs) go in `.env`. Both files are git-ignored; the templates `config.example.yaml` and `.env.example` are committed. Every setting is also an environment variable, and `.env.example` lists them all. A variable set in your shell always wins.

### 2. Run Locally

One agent at a time, in the ADK dev UI (pick an agent at http://127.0.0.1:8086 and send it a brief):

```bash
uv run adk web agents --port 8086
```

Or from the command line. The runners chain through saved output:

```bash
uv run cfoundry agent strategist -f data/briefs/ecoflow.md > research.md
uv run cfoundry agent copy -f data/briefs/ecoflow.md -r research.md > captions.md
```

The whole pipeline, with the five specialists as local A2A services:

```bash
uv run cfoundry dev up --image-backend placeholder   # free placeholder images; omit for real ones
uv run cfoundry run --local --local-specialists -f data/briefs/ecoflow.md
uv run cfoundry dev down
```

A campaign takes about 3 minutes with placeholder images and 5–7 minutes with real ones. See [How to Use the Creative Director](docs/how-to-guide/how-to-use-the-creative-director.md) and the [CLI index](docs/how-to-guide/cfoundry-cli.md).

### 3. Deploy and Run on Google Cloud

```bash
uv run cfoundry deploy                     # the five specialists to Cloud Run, then the Director to Agent Engine
uv run cfoundry status                     # six rows "up", exit 0
uv run cfoundry run -f data/briefs/ecoflow.md
uv run run_campaign.py                     # the same, through the starter's script
```

The deploy writes each service URL and the engine ID back into `config.yaml`, and stores the Notion secrets in Secret Manager. The scripts are the equivalent: `uv run python deploy/deploy_all_specialists.py`, then `uv run python deploy/deploy_orchestrator.py --action deploy`. A first deploy takes about 27 minutes; a deployed campaign about 6.5–7.5. See [How to Deploy Campaign Foundry](docs/how-to-guide/how-to-deploy-campaign-foundry.md).

### 4. Verify

| Check | Command | Expected |
| --- | --- | --- |
| Code and contracts, offline (no cost) | `uv run pytest -q` | All pass; no cloud calls |
| Settings | `uv run cfoundry config` | Each setting with its source; secrets shown only as `set` / `not set` |
| Strategist | `uv run cfoundry agent strategist -f data/briefs/ecoflow.md > research.md` | Four labelled sections: Audience Insights, Competitive Analysis, Trending Topics, Key Strategic Insights |
| Copywriter | `uv run cfoundry agent copy -f data/briefs/ecoflow.md -r research.md > captions.md` | Exactly three captions in three tones, each with a hook, 5–10 hashtags and a call to action |
| Designer | `uv run cfoundry agent design -f data/briefs/ecoflow.md -c captions.md --download images/ > design.md` | One block per caption with a `gs://` URI; the files are in the bucket and in `images/` |
| Critic | `uv run cfoundry agent critic -f data/briefs/ecoflow.md -c captions.md -d design.md > verdict.md` | The POSTS / VISUALS / OVERALL verdict; exit 0 when APPROVED, 3 when NEEDS_REVISION |
| Critic, both verdicts | `uv run pytest -m live tests/test_critic.py -k agent -s` | A strong sample APPROVED, a weak one NEEDS_REVISION (billed model calls) |
| Project Manager | `uv run cfoundry agent pm -f data/briefs/ecoflow.md -c captions.md -d design.md -v verdict.md --no-notion` | A dated timeline and task list, and `Notion Status: Notion not configured - text timeline only` |
| A2A agent cards | `uv run cfoundry status`, `uv run cfoundry card critic` | Every card answers HTTP 200 with the expected agent name |
| The revision loop | `uv run cfoundry run -f data/briefs/revision-loop.md` | "Revision round 1 of 2" with the Critic's reasons, the Designer's or Copywriter's redraw, then APPROVED and the plan. Likely with this brief, not guaranteed (fired in 1 of 1 measured runs) |
| A full campaign | `uv run cfoundry run -f data/briefs/ecoflow.md` | Research, three captions, signed image links, the Quality Review and the plan |

All live checks bill model calls; the Designer and Critic checks also bill images unless the image backend is `placeholder`. The live test suites: `uv run pytest -m live`.

### 5. Tear Down

```bash
uv run cfoundry teardown --dry-run         # what would be removed; asks nothing
uv run cfoundry teardown                   # removes the services, the engine, the grants, the Notion secrets
uv run cfoundry teardown --include-bucket  # also deletes the images bucket and its images
```

The images bucket is kept by default, so links in a recent campaign keep working. `bash deploy/teardown_gcp.sh` is the equivalent. To delete only the generated images:

```bash
BUCKET=$(uv run python -m campaign_foundry.config | sed -n 's/^GCS_IMAGES_BUCKET=//p')
gcloud storage rm "gs://$BUCKET/campaign-images/caption-*"   # generated images
gcloud storage rm "gs://$BUCKET/campaign-images/ph-*"        # placeholder images
```

* * *

## Writing a Brief

A brief is free-form text, but this template gives the best results. Every field feeds a specific agent:

```text
Create a complete Instagram campaign for:
- Product: <name and one-line description>
- Target Audience: <who, age range, interests>
- Platform: Instagram
- Goal: <e.g. brand awareness + drive website traffic>
- Brand Voice: <3-4 adjectives>
- Budget: <amount; what it covers>
- Timeline: <e.g. launch in 2 weeks>
```

*   **Keep the opening line.** It tells the Creative Director to run all five agents. "Research the market for …" runs only the Strategist, and "Write 3 captions for …" runs only the Copywriter.
*   **Optional extras**, as more `- Label: value` lines:
    *   image format (`1:1` or `4:5`);
    *   a link for the call to action;
    *   things to avoid (words, competitor names, colours).
*   **For scripted runs, use the full template.** A vague brief makes the Director ask a clarifying question, and a non-interactive run ends there.

Samples:
*   [`data/briefs/ecoflow.md`](data/briefs/ecoflow.md): the EcoFlow smart water bottle, a typical brief.
*   [`data/briefs/revision-loop.md`](data/briefs/revision-loop.md): built to show the revision loop. Its gym scenes (trainers, sports bags, padlocks) tempt the image model into real brand logos, which the Critic treats as a hard-rule breach; the Designer then redraws the image without them. Measured on 2026-12-09: the Critic caught a swoosh and a padlock wordmark, one revision round, then APPROVED (307 s locally, 5 billed images). Likely, not guaranteed: an image model can get it right first time.
*   [`data/briefs/borderline.md`](data/briefs/borderline.md): written to sit near the Critic's threshold, with an `Avoid:` line on health claims. The loop fired in both local real-image runs; one deployed run was approved on the first pass. Commit only fictional or public products as samples, never real client briefs.

* * *

## Documentation

| Document | What it covers |
| --- | --- |
| [How to Set Up Campaign Foundry](docs/how-to-guide/how-to-set-up-campaign-foundry.md) | From a fresh clone to the ADK dev UI calling Gemini on Vertex AI |
| [How to Use the Brand Strategist](docs/how-to-guide/how-to-use-the-brand-strategist.md) | The research agent: what it does and every way to run it |
| [How to Use the Copywriter](docs/how-to-guide/how-to-use-the-copywriter.md) | The caption agent and its Skill: what it does and every way to run it |
| [How to Use the Designer](docs/how-to-guide/how-to-use-the-designer.md) | The image agent: what it does, every way to run it, and placeholder mode for development |
| [How to Use the Critic](docs/how-to-guide/how-to-use-the-critic.md) | The quality gate: what it does, every way to run it, and how to read a verdict |
| [How to Use the Project Manager](docs/how-to-guide/how-to-use-the-project-manager.md) | The plan, the optional Notion sync, sync-only retries, and cleaning up Notion pages |
| [How to Use the Creative Director](docs/how-to-guide/how-to-use-the-creative-director.md) | The orchestrator: run a whole campaign locally (`cfoundry dev up`, `cfoundry run --local`), follow-up turns, the revision loop, and signed image links |
| [How to Deploy Campaign Foundry](docs/how-to-guide/how-to-deploy-campaign-foundry.md) | Deploy the specialists to Cloud Run and the Director to Agent Engine, run campaigns against them, costs and timings, where to look, teardown |
| [Demo script](docs/how-to-guide/demo-script.md) | A timed walk-through of a deployed campaign: warm-up, talk track, screens |
| [`cfoundry` CLI index](docs/how-to-guide/cfoundry-cli.md) | Every CLI command, its status, and its guide |
| [Project context](docs/design-docs/project_context.md) | Architecture, data contracts, design decisions (D1–D6), known issues, milestones |
| [Design diagrams](docs/design-docs/images/) | PlantUML sources and images: context, decomposition, campaign sequence, revision loop, deployment |
| [OpenSpec specs](openspec/specs/) | The requirements the system meets today: [`brand-strategist`](openspec/specs/brand-strategist/spec.md), [`copywriter`](openspec/specs/copywriter/spec.md), [`designer`](openspec/specs/designer/spec.md), [`critic`](openspec/specs/critic/spec.md), [`creative-director`](openspec/specs/creative-director/spec.md), [`project-manager`](openspec/specs/project-manager/spec.md), [`settings-and-deploy`](openspec/specs/settings-and-deploy/spec.md), [`cli`](openspec/specs/cli/spec.md) |
| [OpenSpec changes](openspec/changes/) | Changes in progress, and completed ones under `archive/` (with their proposal, design decisions, and tasks): [`m2-brand-strategist`](openspec/changes/archive/2026-12-04-m2-brand-strategist/), [`m2-copywriter`](openspec/changes/archive/2026-12-04-m2-copywriter/), [`m3-designer`](openspec/changes/archive/2026-12-06-m3-designer/), [`m4-critic`](openspec/changes/archive/2026-12-07-m4-critic/), [`m5-project-manager`](openspec/changes/archive/2026-12-08-m5-project-manager/), [`m6-director`](openspec/changes/archive/2026-12-09-m6-director/), [`m6-deploy`](openspec/changes/archive/2026-12-09-m6-deploy/), [`m6-cli`](openspec/changes/archive/2026-12-09-m6-cli/) |

* * *

## Repository Layout

```text
agents/           six ADK agents: brand_strategist, copywriter, designer, critic,
                  project_manager (Cloud Run specialists), creative_director (orchestrator)
src/campaign_foundry/   the cfoundry CLI and the settings loader (config.py)
deploy/           deploy scripts (Cloud Run, Agent Engine) and teardown_gcp.sh
data/briefs/      sample campaign briefs
tests/            offline tests; live tests (real model calls) run with: uv run pytest -m live
docs/             how-to guides, design docs, reference material
openspec/         specs and change proposals
run_campaign.py   runs a campaign through the deployed Creative Director
```

* * *

## Tech Stack

*   **Agents**: Google ADK (`google-adk[a2a]`) on Python 3.12.
*   **Agent-to-agent**: the A2A protocol, with agent cards and remote agents as tools.
*   **Models**: Gemini on Vertex AI, for text, image generation, and image review.
*   **Runtime**: Cloud Run for the five specialists; Vertex AI Agent Engine for the Creative Director.
*   **Storage and secrets**: Cloud Storage for images; Secret Manager for the Notion credentials.
*   **Integrations**: Notion through the Model Context Protocol (MCP), optional.
*   **Tooling**: `uv`, Typer (`cfoundry`), pytest, OpenSpec, PlantUML.

* * *

## Acknowledgements

Campaign Foundry is a capstone project. It is built on the starter code of the [Multi-Agent Creative Studio](https://github.com/ANI-IN/Multi-Agent-Creative-Studio) project (`agents/`, `deploy/`, `run_campaign.py`), which is licensed under the Apache License 2.0. Files that come from the starter keep their original copyright and license headers.
