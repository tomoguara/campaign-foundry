# How to Use the Creative Director

The Creative Director is the orchestrator of Campaign Foundry. Give it one brief and it runs the whole campaign. It calls the five specialists over A2A in a fixed order: research, captions, images, a review with up to two revision rounds, and a dated plan. Then it presents everything, with links to the images.

This guide covers running the full pipeline **locally**: the five specialists as local background services (`cfoundry dev up`), and the Director in your terminal (`cfoundry run --local`) or in the ADK dev UI. Running against the deployed Director is covered in [How to Deploy Campaign Foundry](how-to-deploy-campaign-foundry.md#6-run-a-campaign).

| | |
| --- | --- |
| **Prerequisite** | A working local setup: [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md), through Step 11. For real images, also Step 13 (signing image links). Notion is optional ([Connect Notion](how-to-set-up-campaign-foundry.md#optional-connect-notion)) |
| **Cost** | With placeholder images: text-model calls only, a few cents per campaign. With real images: also 3 image generations and 3 image reviews per campaign, and up to 3 more of each per revision round |
| **Time** | Setup: 5 minutes. A campaign with placeholder images: about 3 minutes (measured 146–217 s). With real images: about 5–7 minutes (measured 307–397 s for an approved run; 546 s for a run that used both revision rounds). A follow-up turn: about 2–3 minutes |

> **Status (2026-12-09)**: `cfoundry dev up` / `dev down`, `cfoundry run --local`, `cfoundry run` against the deployed Director, and `cfoundry run --dry-run` work.

* * *

## Contents

1. [What the Director does](#1-what-the-director-does)
2. [Start the specialists locally](#2-start-the-specialists-locally)
3. [Run a campaign](#3-run-a-campaign)
4. [Reading the final campaign](#4-reading-the-final-campaign)
5. [Follow-up requests](#5-follow-up-requests)
6. [Image links: lifetime and signing](#6-image-links-lifetime-and-signing)
7. [Troubleshooting](#7-troubleshooting)
8. [Related documents](#8-related-documents)

* * *

## 1. What the Director Does

[![Creative Director: a fully local run](images/director-local-run.png)](images/director-local-run.puml)

The Director has no specialist logic of its own. It has one tool per specialist, plus two image tools:

| Tool | What it is |
| --- | --- |
| `brand_strategist`, `copywriter`, `designer`, `critic`, `project_manager` | Each a remote A2A agent, called at `<URL>/.well-known/agent.json`. A specialist whose `*_AGENT_URL` is unset gets no tool, and the Director logs one warning naming the unset variables |
| `get_image_links` | Turns the Designer's `gs://` images into signed HTTPS links ([section 6](#6-image-links-lifetime-and-signing)) |
| `display_image` | Shows an image inline in the ADK dev UI; does nothing elsewhere |

A full campaign runs in this order:

1. **Strategist**: audience, competitors, trends, and Key Strategic Insights.
2. **Copywriter**: three captions, from the brief and the research.
3. **Designer**: one concept and one image per caption.
4. **Critic**: one verdict on the captions and the images. If anything is `NEEDS_REVISION`, the Director sends it back to the Copywriter and/or the Designer and asks the Critic for a re-review. That is one **revision round**, and there are at most 2 per message. The cap is enforced in code: a third call to the same specialist is refused. After the cap, the Director goes on with the latest versions and states the last verdict.
5. **Project Manager**: after `get_image_links`, a dated plan (timeline, tasks, budget, milestones), written to Notion when it is configured. A PM failure does not stop the run.

What each specialist receives is defined in its own specification: the Critic's request in [the `critic` spec](../../openspec/specs/critic/spec.md), and the PM's request in [the `project-manager` spec](../../openspec/specs/project-manager/spec.md). The Director passes every specialist's output on **verbatim**, never as a summary.

The Director's session is compacted every 3 messages, with the same model. This keeps long sessions with many follow-ups under the token limit.

* * *

## 2. Start the Specialists Locally

```bash
uv run cfoundry dev up
```

This starts the five specialists in the background, each with `python agents/<agent>/agent.py`, on `127.0.0.1`:

| Agent | Port |
| --- | --- |
| `strategist` (brand_strategist) | 8081 |
| `copy` (copywriter) | 8082 |
| `design` (designer) | 8083 |
| `critic` | 8084 |
| `pm` (project_manager) | 8085 |

`dev up` waits up to 30 s for each agent card to answer, then prints a table and a line to paste into another shell:

```text
agent       port   pid      state
strategist  8081   25919    running
…
export STRATEGIST_AGENT_URL=http://localhost:8081 COPYWRITER_AGENT_URL=http://localhost:8082 …
```

*   **Logs**: `.cfoundry/dev/<agent>.log`, appended on every start. The PIDs are in `.cfoundry/dev/pids.json`. `.cfoundry/` is git-ignored.
*   **Settings**: the specialists inherit your shell and `config.yaml` / `.env`. A shell variable set on the command wins for this start only. For example, `IMAGE_BACKEND=placeholder uv run cfoundry dev up` gives free placeholder images, and `NOTION_TOKEN= uv run cfoundry dev up` runs the PM text-only.
*   **A subset**: `uv run cfoundry dev up --only critic,designer`. The CLI names (`design`), the folder names (`designer`) and the tool names all work.
*   **Exit code**: 1 if any agent did not start, with the agent and its log path named. The agents that did start keep running.

Stop them:

```bash
uv run cfoundry dev down
```

`dev down` stops only the processes recorded in `pids.json`. It first checks that each PID is still running that agent's script, so a PID reused by another program is never signalled. Then it sends SIGTERM, and SIGKILL after 10 s. It never looks processes up by name.

To check a card by hand: `curl -s http://127.0.0.1:8084/.well-known/agent.json`.

* * *

## 3. Run a Campaign

### 3.1 In the Terminal

With the specialists up:

```bash
uv run cfoundry run --local --local-specialists -f data/briefs/ecoflow.md
```

| Option | Effect |
| --- | --- |
| `--local` | Runs the Director in this process (required for now) |
| `--local-specialists` | Calls the specialists on `localhost:8081`–`8085`, ignoring `agent_urls` in `config.yaml` |
| without `--local-specialists` | Calls each specialist at its `agent_urls.*` value (for example the deployed Cloud Run URLs), or at its local port when that value is empty |
| `-f PATH` / `-f -` / `-b TEXT` | The brief, from a file, stdin, or the command line ([Writing a brief](../../README.md#writing-a-brief)) |

What you see:

```text
session: 2291a591-dded-4514-a9a1-605449a869b4
Starting with market research...
→ brand_strategist
← brand_strategist
✓ Research complete. …
…
```

*   **stdout** carries the session ID first, then the Director's text as it arrives, with one `→ tool` line per call and one `← tool` line per result. A specialist's reply reaches you through the Director's text, not as raw output.
*   **stderr** carries the Director's `LoggingPlugin` trace: every model call, with its token counts, and every tool call, with truncated arguments. Keep it with `2> run.log`.
*   **Exit codes**: 0 completed; 1 the run failed (one `error:` line; set `CFOUNDRY_DEBUG=1` for the traceback); 2 usage error; 130 Ctrl-C. Nothing keeps running after Ctrl-C, because the Director ran in this process.
*   **User ID**: `CFOUNDRY_USER_ID`, default `cfoundry-user`.

### 3.2 In the ADK Dev UI

Paste the `export …` line from `dev up` into a shell, then start the dev UI from that shell:

```bash
export STRATEGIST_AGENT_URL=http://localhost:8081 COPYWRITER_AGENT_URL=http://localhost:8082 DESIGNER_AGENT_URL=http://localhost:8083 CRITIC_AGENT_URL=http://localhost:8084 PM_AGENT_URL=http://localhost:8085
uv run adk web agents --port 8086
```

Pick `creative_director` and paste a brief. The dev UI shows each image inline (`display_image`), and the trace shows every tool call in full.

Against **deployed** specialists, skip the export: the Director reads the `agent_urls.*` values from `config.yaml`. Exported variables win over `config.yaml`, so open a new shell if you exported local URLs earlier.

### 3.3 Without Image Costs

For prompt work, start the specialists with placeholder images:

```bash
uv run cfoundry dev down
uv run cfoundry dev up --image-backend placeholder
```

The Designer uploads plain coloured PNGs named `ph-…`, and the Critic skips them (VISUALS `NOT_REVIEWED`). The whole flow still runs, and only text-model calls are billed. Placeholder runs are cheap, but they never exercise the image review or the visual revision path.

### 3.4 The Live Wiring Test

```bash
uv run pytest -m live -k director -s
```

This starts the five specialists with placeholder images and Notion off, runs the Director in-process on `data/briefs/ecoflow.md`, and checks that the five specialists are called in pipeline order and that a final presentation arrives. It stops the specialists afterwards, pass or fail. It takes about 2.5 minutes and costs text-model calls only.

* * *

## 4. Reading the Final Campaign

The last message has six sections:

| Section | What to check |
| --- | --- |
| Market Research & Strategy | The Strategist's findings |
| Social Media Posts | Three captions, each `**Caption N: Title (Register)**`, with hashtags and a CTA |
| Visual Concepts | One concept per caption |
| Quality Review | The last verdict: scores, APPROVED or NEEDS_REVISION, and how many revision rounds ran |
| Project Timeline | The PM's full plan, verbatim: Project Timeline, Task List, Budget Breakdown, Milestones, and the Notion Status line. Or `Project Timeline: not available — <error>`, with an offer to retry |
| 📸 Generated Images | The header `Generated Images (links expire 24 h after the run):`, or `(links are not signed):`, then one `[concept](link)` per image |

**The revision loop**: during the run, each round is announced as "Revision round N of 2". When the Critic still says NEEDS_REVISION after round 2, the Quality Review states the last verdict and score, and the plan includes a "Resolve open review issues" task for the Creative Director.

**Notion Status** (last line of the plan): `Notion not configured - text timeline only`, a link to the Notion project, or `Notion sync failed: …`. On a sync failure the Director offers **Sync this plan to Notion** (recommended: keeps every date you have seen) or **Re-plan from scratch**.

* * *

## 5. Follow-Up Requests

On a terminal, `cfoundry run --local` asks after each turn:

```text
reply (blank to quit) >
```

Your reply goes to the same session, so the Director still has the brief, the captions, and the images. Some examples:

| You type | The Director does |
| --- | --- |
| `Retitle caption 2 to "The Afternoon Reset".` | Copywriter for the new title, Designer for a new caption-2 image in the same round, then a Critic re-review |
| `Make the copy more playful.` | Copywriter revision, then a re-review |
| `Sync this plan to Notion.` | The PM again with the plan as shown (after a Notion failure) |

Each follow-up message gets its own 2-round revision cap. A blank line ends the session. With a piped brief (`-f -`), or any stdin that is not a terminal, there is no prompt and the run ends after the first turn.

In the dev UI, just keep typing in the same session.

* * *

## 6. Image Links: Lifetime and Signing

`get_image_links` returns one HTTPS link per image, signed (V4) through the IAM Credentials API:

| Setting | Effect |
| --- | --- |
| `signing_service_account` (`SIGNING_SERVICE_ACCOUNT`) | The service account the links are signed as. **Required locally** for links that open: setup guide, [Step 13](how-to-set-up-campaign-foundry.md#step-13--sign-image-links-locally) |
| `image_links.expiry_hours` (`IMAGE_LINK_EXPIRY_HOURS`) | How long the links stay valid: default 24, allowed 1–168. Any other value makes `get_image_links` return an error naming the setting |

The Director states the lifetime everywhere the links appear: in FINAL's header, and in the request to the Project Manager (`Generated Images (links expire 24 h after the run):`). The PM copies it to the Notion page: `Links expire 24 h after the run; the gs:// URI is permanent.`, with each link labelled `(expires 24 h)`.

Without a signing account, the links are plain bucket URLs, which don't open because the bucket is private. The Director then writes `Generated Images (links are not signed):`, and the PM labels the links `(unsigned)`. The `gs://` URIs stay valid either way. Before a late PM retry, the Director makes new links if the old ones may have expired.

* * *

## 7. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `dev up`: `port 8084 is in use` | Another process listens there: often an earlier `adk web` or an agent started by hand | `ss -ltnp 'sport = :8084'`, stop that PID, or move the whole block with `port_base` in `config.yaml` |
| `dev up`: `already running (PID …)` | `dev up` was run twice | `uv run cfoundry dev down` first, or use it as is |
| `dev up`: `exited during startup; see .cfoundry/dev/design.log` | The agent crashed at import. Usually `no text model configured: set gemini.model`, a `config.yaml` error, or a missing dependency | Read the log's last lines |
| `error: no text model configured: set gemini.model in config.yaml` | `gemini.model` is empty; there is no fallback model | Set it ([setup guide, Step 9](how-to-set-up-campaign-foundry.md#step-9--create-configyaml)) |
| The Director says "No specialist agents configured", or a specialist is missing | Its `*_AGENT_URL` is empty in this process; the startup warning names it | Use `--local-specialists`, or export the `dev up` line before `adk web` |
| A tool call fails with a connection error | That specialist is not running, or crashed | `curl` its card; read its log; `dev down` then `dev up` |
| `Generated Images (links are not signed):`, or links that open as `AccessDenied` | No signing account, or no token-creator grant on it | [Step 13](how-to-set-up-campaign-foundry.md#step-13--sign-image-links-locally) |
| `get_image_links` error naming `image_links.expiry_hours` | Not a whole number from 1 to 168 | Fix `config.yaml` |
| The Director says "The Critic could not read N image(s) (review failed). Retrying the review..." | The Critic got an error reading an image, often a transient 403 | Nothing: the Director retries the review once without regenerating the image, and the retry uses no revision round. If it fails twice, FINAL says so. Check the Vertex AI service agent's read access to the bucket |
| The first review fails captions for "0 hashtags" or "a summary" | The Director summarised the posts. The prompt forbids this since `m6-director` 8.2 | Check `agents/creative_director/prompt.py` ("Pass work on VERBATIM"); run `uv run pytest -q tests/test_director_prompt.py` |
| `REVISION CAP REACHED` in a tool result | The 2-round cap per message was hit | Expected: the Director continues with the latest versions |
| The Notion page lists no images | The PM ran text-only (Notion not fully configured), or the request had no images | Check the Notion Status line; see the [PM guide](how-to-use-the-project-manager.md) |

* * *

## 8. Related Documents

*   [`cfoundry` CLI index](cfoundry-cli.md): every command and its status.
*   The specialists: [Brand Strategist](how-to-use-the-brand-strategist.md), [Copywriter](how-to-use-the-copywriter.md), [Designer](how-to-use-the-designer.md), [Critic](how-to-use-the-critic.md), [Project Manager](how-to-use-the-project-manager.md).
*   Design: [`m6-director` design](../../openspec/changes/archive/2026-12-09-m6-director/design.md), and the architecture in [project_context.md §5](../design-docs/project_context.md#5-creative-director-orchestrator).
