# `cfoundry` CLI Index

`cfoundry` is the command-line tool for Campaign Foundry. It runs the whole pipeline, runs single agents on their own, and manages the cloud deployment. This page lists every command, what it does, whether it works yet, and where its how-to guide is.

> **Status (2026-12-09)**: every command **works** (M6: `m6-director`, `m6-deploy`, `m6-cli`).

* * *

## Running `cfoundry`

From the repository root, after the [setup guide](how-to-set-up-campaign-foundry.md):

```bash
uv run cfoundry --help                 # all commands
uv run cfoundry agent --help           # the single-agent commands
uv run cfoundry <command> --help       # options of one command
```

`uv run campaign-foundry …` and `uv run python -m campaign_foundry …` are equivalent.

**Settings**: `cfoundry` loads `.env` (secrets) and `config.yaml` (settings) once, before any command runs. Variables already set in your shell win. If `config.yaml` is malformed or has an unknown key, every command stops with a one-line `error:` and exit code 2, even `--help`. Fix the file, then check what each setting resolves to with `uv run cfoundry config`.

**Exit codes** (all commands):

| Code | Meaning |
| --- | --- |
| 0 | Success |
| 1 | Runtime failure |
| 130 | Interrupted with Ctrl-C (`run`, the `agent` runners) |
| 2 | Usage or configuration error (bad options, broken `config.yaml`) |
| 3 | `cfoundry agent critic` only: the review ran and the verdict is All Approved: NO ([`m4-critic` D19](../../openspec/changes/archive/2026-12-07-m4-critic/design.md)) |

* * *

## Commands

### Pipeline

| Command | What it does | Options | Status | Guide |
| --- | --- | --- | --- | --- |
| `cfoundry run --local` | Runs a full campaign through the Creative Director, in this process: prints `session: <id>`, then the Director's text with one `→ tool` / `← tool` line per specialist call; on a terminal, asks `reply (blank to quit) >` for follow-ups in the same session | `--brief/-b TEXT` or `--brief-file/-f PATH` (`-` = stdin), exactly one; `--local-specialists` (call `localhost` ports instead of the URLs in `config.yaml`); env `CFOUNDRY_USER_ID` (default `cfoundry-user`), `CFOUNDRY_DEBUG=1` (tracebacks) | **Works** (M6). Exit 0 done, 1 failed, 2 usage, 130 Ctrl-C | [How to Use the Creative Director](how-to-use-the-creative-director.md) |
| `cfoundry run` | The same against the deployed Director on Agent Engine (`agent_engine.id` in `cloud_run.region`); follow-ups go to the same Agent Engine session | `--brief/-b TEXT` or `--brief-file/-f PATH` (`-` = stdin), exactly one; env `CFOUNDRY_USER_ID`, `CFOUNDRY_DEBUG=1` | **Works** (M6). Exit 0 done, 1 failed (or `agent_engine.id` empty: deploy first or use `--local`), 2 usage, 130 Ctrl-C (the run may continue on Agent Engine, and keep spending, until it finishes) | [How to Deploy Campaign Foundry](how-to-deploy-campaign-foundry.md) |
| `cfoundry run --dry-run` | Offline pre-flight, with or without `--local`: checks the settings (project, location, model, region ≠ `global`, bucket name, URL format, `port_base`, and `agent_engine.id` in the default mode), lists the five tools with their resolved URLs and the pipeline with the 2-round cap. No model, network or Director import | the run options above | **Works** (M6). Exit 0 if every check passes, else 1, naming each failing setting. In the default mode the URLs are the local configuration's; the deployed Director's were fixed at deploy time | [How to Deploy Campaign Foundry](how-to-deploy-campaign-foundry.md) |

### Local Development (`cfoundry dev …`)

| Command | What it does | Options | Status | Guide |
| --- | --- | --- | --- | --- |
| `cfoundry dev up` | Starts the five specialists in the background on `127.0.0.1:8081`–`8085`, logs to `.cfoundry/dev/<agent>.log`, records PIDs in `.cfoundry/dev/pids.json`, waits up to 30 s for each agent card, and prints the `export …_AGENT_URL=…` line | `--only a,b` (e.g. `critic,designer`); `--image-backend gemini\|placeholder` (the backend the started Designer and Critic use, over `config.yaml`; `run` has no such option because the specialists, not the Director, make and review images) | **Works** (M6). Exit 1 if any agent failed to start | [How to Use the Creative Director](how-to-use-the-creative-director.md#2-start-the-specialists-locally) |
| `cfoundry dev down` | Stops the recorded specialists by PID (SIGTERM, then SIGKILL after 10 s), never by name | `--only a,b` | **Works** (M6) | [How to Use the Creative Director](how-to-use-the-creative-director.md#2-start-the-specialists-locally) |

### Single Agents (`cfoundry agent …`)

Each runs one specialist **in this process** (no service to start), sends it the request the Creative Director would send, prints its final reply on **stdout**, unadorned, and checks the reply with the agent's own checker: problems are `warning:` lines on **stderr**. Every runner takes the brief as `--brief/-b TEXT` or `--brief-file/-f PATH` (`-` = stdin), exactly one, and `--verbose` (model, session ID and one line per tool call with its status, on stderr). Upstream work is the earlier runner's stdout saved to a file, so the runs chain (example below). Exit 130 on Ctrl-C.

| Command | Agent | Options | Status | Guide |
| --- | --- | --- | --- | --- |
| `cfoundry agent strategist` | Brand Strategist: audience, competitors, trends, key insights (research only). Warns for a missing section label | `--query/-q TEXT` (another name for `--brief`) | **Works** (M6). Exit 0; 1 runtime failure; 2 usage | [How to Use the Brand Strategist](how-to-use-the-brand-strategist.md) |
| `cfoundry agent copy` | Copywriter: three captions in three registers. Warns when there aren't three, a CTA is missing, hashtags fall outside 5–10, or registers repeat | `--research/-r FILE` (Strategist output) | **Works** (M6). Exit 0; 1; 2 | [How to Use the Copywriter](how-to-use-the-copywriter.md) |
| `cfoundry agent design` | Designer: one concept and one image per caption, stored in the images bucket. Gets only the research's Key Strategic Insights. Warns on a block-count mismatch, `Generated: ERROR`, a missing `Concept name:`, or a `Format:` size that differs from the image | `--captions/-c FILE`, `--research/-r FILE`, `--download DIR` (also save each image as `DIR/<concept>.<ext>`), `--image-backend gemini\|placeholder` (this run only) | **Works** (M6). Exit 0 when at least one image was made; 1 when none (or a runtime failure); 2 usage, or `gcs.images_bucket` empty | [How to Use the Designer](how-to-use-the-designer.md) |
| `cfoundry agent critic` | Critic: the full review (brief, key insights, captions, designer blocks, and the captions without an image), or a standalone review of whatever you pass | `--captions/-c FILE`, `--design/-d FILE`, `--research/-r FILE` | **Works** (M6). Exit **0** All Approved YES, **3** NO, 1 when the verdict is not in the fixed format (or a runtime failure), 2 usage | [How to Use the Critic](how-to-use-the-critic.md) |
| `cfoundry agent pm` | Project Manager: dated timeline, tasks, budget and milestones, written to Notion when configured. Image links are passed as plain (unsigned) links: signing is the Director's job | `--captions/-c FILE`, `--design/-d FILE`, `--verdict/-v FILE` (Critic output); `--no-notion` (text only); `--plan/-p FILE` (sync that plan to Notion, no re-planning; not with `--no-notion`) | **Works** (M6). Exit 0 when the plan passes the plan checks, whatever Notion did; 1 when it doesn't (the plan is still printed) or on a runtime failure; 2 usage | [How to Use the Project Manager](how-to-use-the-project-manager.md) |
| `cfoundry agent director` | Creative Director: prints its model, each registered remote tool with its URL, and each unset specialist URL variable. No model or network call | — | **Works** (M6). Exit 0; 2 on a configuration error (e.g. no `gemini.model`) | [How to Use the Creative Director](how-to-use-the-creative-director.md) |

#### A chained run

Each step's stdout feeds the next. Text only, except `design` (one image per caption; add `--image-backend placeholder` to make no billed image):

```bash
B=data/briefs/ecoflow.md
uv run cfoundry agent strategist -f $B > research.md
uv run cfoundry agent copy   -f $B -r research.md > captions.md
uv run cfoundry agent design -f $B -r research.md -c captions.md --image-backend placeholder > design.md
uv run cfoundry agent critic -f $B -r research.md -c captions.md -d design.md > verdict.md; echo "critic exit $?"
uv run cfoundry agent pm     -f $B -c captions.md -d design.md -v verdict.md --no-notion > plan.md
```

### Deployment and Infrastructure

| Command | What it does | Options | Status | Guide |
| --- | --- | --- | --- | --- |
| `cfoundry card <specialist>` | Fetches the specialist's agent card from its configured URL (`agent_urls` in `config.yaml`), or its local port when none is set, and prints its name, URL, description and skills. It checks for HTTP 200 and the expected agent name (e.g. `critic`, `brand_strategist`) | `strategist`, `copy`, `design`, `critic`, or `pm`; `director` is a usage error | **Works** (M6). Exit 0 up; 1 unreachable, not HTTP 200, or the wrong agent (naming the URL and the name found); 2 usage | [How to Deploy Campaign Foundry](how-to-deploy-campaign-foundry.md#5-check-the-deployment) |
| `cfoundry deploy` | Deploys the named specialists to Cloud Run, then the Director to Agent Engine, through the deploy scripts' own code. With both, the Director gets the URLs the specialists just wrote, and is skipped if a specialist fails | `--agents/-a` (repeatable: `all`, `director`, or a specialist; default `all`); `--new` (a new Director engine even when `agent_engine.id` is set; needs `director` or `all`) | **Works** (M6). Exit 0; 1 if a deploy failed (a partial specialist deploy included); 2 usage | [How to Deploy Campaign Foundry](how-to-deploy-campaign-foundry.md#3-deploy-the-specialists) |
| `cfoundry teardown` | Runs `deploy/teardown_gcp.sh`: removes the two deploy grants and deletes the services, the engine, the repository, the staging buckets and the Notion secrets. The images bucket is kept unless `--include-bucket` | `--dry-run` (print, delete nothing, ask nothing); `--include-bucket`; `--yes/-y` (skip the prompt) | **Works** (M6). The script's exit codes | [How to Deploy Campaign Foundry](how-to-deploy-campaign-foundry.md#9-tear-down) |
| `cfoundry status` | Checks the five cards as `card` does (in parallel) and, when `agent_engine.id` is set, that the Agent Engine exists; one row per item. With no engine configured, the Director row reads `not configured`, which is not a failure, so it also checks `cfoundry dev up`. Wakes scaled-to-zero services, so it doubles as the demo warm-up | — | **Works** (M6). Exit 0 when every checked item is up, else 1 | [How to Deploy Campaign Foundry](how-to-deploy-campaign-foundry.md#5-check-the-deployment) |
| `cfoundry setup signing` | One-time local link-signing setup: grants your gcloud account `roles/iam.serviceAccountTokenCreator` on the signing service account only (`signing_service_account`, else `<project number>-compute@developer.gserviceaccount.com`), writes it (and a looked-up `gcp.project_number`) to `config.yaml`, then signs a test payload, retrying for up to 2 minutes | `--check` (report the account, the grant and a test signing; change nothing) | **Works** (M6). Exit 0 when signing works, else 1 | [Set-up guide, Step 13](how-to-set-up-campaign-foundry.md#step-13--sign-image-links-locally) |
| `cfoundry config` | Shows every `config.yaml` setting with its resolved value and its source: `shell`, `.env`, `config.yaml`, `default` (the code's own default), or `unset`. Each `.env` key and the three Notion secrets are shown only as `set` or `not set`, never their values | — | **Works** (M6). Exit 0; 1 if no `config.yaml` is found; 2 if it is broken | [Example below](#cfoundry-config-output) |

**Script equivalents** (the same code, run directly):

*   `cfoundry deploy` = `uv run python deploy/deploy_all_specialists.py [--only a,b]`, then `uv run python deploy/deploy_orchestrator.py --action deploy [--new]`.
*   `cfoundry teardown` = `bash deploy/teardown_gcp.sh [--dry-run] [--include-bucket]`.

The ADK dev UI (`uv run adk web agents --port 8086`) is the interactive alternative to the `agent` runners; each agent's guide shows how.

#### `cfoundry config` output

Shortened example. A value set in the shell wins over `config.yaml`, and the secrets show only whether they are set:

```text
$ GEMINI_MODEL=gemini-3-flash-preview uv run cfoundry config
Settings (config: /path/to/campaign-foundry/config.yaml):
  gcp.project                 my-project  [config.yaml]
  gcs.images_bucket           my-project-campaign-images  [config.yaml]
  image_links.expiry_hours    24  [default]
  gemini.model                gemini-3-flash-preview  [shell]
  agent_engine.id             -  [unset]
  …
Secrets (/path/to/campaign-foundry/.env):
  NOTION_TOKEN: set
  NOTION_PROJECT_DATABASE_ID: set
  NOTION_TASKS_DATABASE_ID: not set
```

* * *

## Guides

| Guide | Covers |
| --- | --- |
| [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md) | Cloud project, `config.yaml`, ADK dev UI |
| [How to Use the Brand Strategist](how-to-use-the-brand-strategist.md) | The research agent and `cfoundry agent strategist` |
| [How to Use the Copywriter](how-to-use-the-copywriter.md) | The caption agent, its Skill, and `cfoundry agent copy` |
| [How to Use the Designer](how-to-use-the-designer.md) | The image agent, placeholder mode for development, and `cfoundry agent design` |
| [How to Use the Critic](how-to-use-the-critic.md) | The quality gate, reading a verdict, and `cfoundry agent critic` |
| [How to Use the Project Manager](how-to-use-the-project-manager.md) | The plan, the optional Notion sync and its write guard, sync-only retries, cleaning up pages, and `cfoundry agent pm` |
| [How to Use the Creative Director](how-to-use-the-creative-director.md) | The full pipeline: `cfoundry dev up/down`, `cfoundry run --local`, the revision loop, reading the final campaign, follow-ups, image links |

**Adding a guide for a new command**: name it `how-to-use-the-<agent>.md` for an agent, or `how-to-<task>.md` for other commands. Follow the Brand Strategist guide's structure:
1. What it does.
2. Before you start.
3. Ways to run it, with status.
4. Writing good input.
5. Checking the output.
6. Troubleshooting.
7. Related documents.

Then update the command's row on this page (status and guide link).

**Diagrams**: draw every diagram in PlantUML, never as ASCII art. Pick the diagram type that fits: component for data flow between parts, activity for steps and decisions, sequence for calls over time, and so on. Use the project style (`skin rose`, `skinparam shadowing true`). Save the `.puml` source and the rendered `.png` side by side in `docs/how-to-guide/images/`, and embed the PNG with a link to its source. Render with:

```bash
java -jar /opt/plantuml/plantuml.jar -tpng docs/how-to-guide/images/<name>.puml
```

The full CLI design is in `docs/design-docs/project_context.md` §8.2 (commands) and §8.3 (`cfoundry run` modes and rules).
