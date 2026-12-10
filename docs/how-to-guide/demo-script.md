# Demo Script: a Deployed Campaign

A walk-through of Campaign Foundry running on Google Cloud: one brief in, one reviewed Instagram campaign out. The live part takes about **12 minutes**:
- about 6.5 minutes while the campaign runs, which is when you talk through the architecture;
- about 5 minutes of screens afterwards.

Every command here was run during the deployed verification on 2026-12-09, and the timings come from those runs. To deploy, see [How to Deploy Campaign Foundry](how-to-deploy-campaign-foundry.md).

* * *

## Contents

1. [Before the demo (warm-up)](#1-before-the-demo-warm-up)
2. [Start the run](#2-start-the-run-0000)
3. [Talk track while it runs](#3-talk-track-while-it-runs-0030--0630)
4. [The screens, in order](#4-the-screens-in-order-0630--1200)
5. [After the demo](#5-after-the-demo)
6. [If something goes wrong](#6-if-something-goes-wrong)

* * *

## 1. Before the Demo (Warm-Up)

**The day before, or at least 30 minutes ahead:** deploy, which takes about 27 minutes, and check the deployment.

```bash
uv run python deploy/deploy_all_specialists.py
uv run python deploy/deploy_orchestrator.py --action deploy
```

An idle deployment bills next to nothing, so deploying early costs nothing extra ([costs](how-to-deploy-campaign-foundry.md#7-costs-timings-and-limits)).

**15 minutes before:**

1. **Check the settings offline.** Every line should say `ok`:

   ```bash
   uv run cfoundry run --dry-run -f data/briefs/revision-loop.md
   ```

2. **Check the services.** Six rows marked `up` (five specialists and the Director's engine), exit code 0:

   ```bash
   uv run cfoundry status
   ```

   The card requests also wake the five Cloud Run services.

3. **Warm the Director.** Send one text-only turn. It makes a few model calls and no images, so the demo run doesn't pay for a cold start:

   ```bash
   uv run cfoundry run -b "Before we start a campaign: in two sentences, what can you do? Do not call any specialist."
   ```

   It answers in two sentences with no `→` lines.

4. **Open these tabs** so you can switch to them later:
   - [Trace Explorer](https://console.cloud.google.com/traces/explorer), for your project;
   - Cloud Run, on the `project-manager` service's **Logs** tab;
   - your Notion **Projects** database, if Notion is configured;
   - the brief, [`data/briefs/revision-loop.md`](../../data/briefs/revision-loop.md).

5. **Set up the terminal:** a large font and a wide window. Clear the screen.

* * *

## 2. Start the Run (00:00)

Show the brief first:

```bash
cat data/briefs/revision-loop.md
```

Point at the `- Visual direction:` line: every image is set in a real gym, with trainers, a sports bag or a locker. Say: "Image models love to put real brand logos on gear like that, and a real logo is a hard rule for the Critic. Let's see if it catches one." Then start the run:

```bash
uv run cfoundry run -f data/briefs/revision-loop.md
```

The first line is `session: <id>`. Say: "That session lives on Agent Engine; I can come back to it with follow-ups." Note the **time**, because you'll need it in Trace Explorer.

**This run bills about 3 images, up to 9 if the Critic asks for revisions.** The measured local run (2026-12-09) took 307 s and billed 5 images: the Critic caught a swoosh on the trainers and a padlock wordmark, the Designer redrew those two images, and the re-review approved them. The loop is likely with this brief, not guaranteed; if the Critic approves on the first pass, say so and show the Quality Review. For a first-pass approval instead, use `data/briefs/borderline.md` (389 s deployed, 3 images).

* * *

## 3. Talk Track While It Runs (00:30 – 06:30)

Each `→ name` line marks the Director calling a specialist, and the matching `← name` line marks the reply. Talk to each one as it appears:

| When you see | Say |
| --- | --- |
| `→ brand_strategist` | The **Creative Director** runs on **Vertex AI Agent Engine**. It holds no specialist logic, only one tool per specialist. Each specialist is its **own Cloud Run service**, reached over **A2A** at its public agent card. The Strategist researches the audience, competitors and trends. |
| `→ copywriter` | The Copywriter writes exactly three captions in three registers, using an Agent **Skill** (`instagram-copywriting`) loaded at run time. Specialists get their inputs verbatim, never as summaries. |
| `→ designer`, then `→ display_image` ×3 | The Designer makes one concept and one generated image per caption, stored in Cloud Storage. Only `gs://` URIs move between agents, never image bytes. |
| `→ critic` | The quality gate. It reviews the captions **and the actual images** with a multimodal model, against the brief and its `Avoid:` line. It returns a fixed-format verdict: APPROVED, or NEEDS_REVISION with caption-numbered fixes. On NEEDS_REVISION the Director sends the work back and asks for a re-review: at most **two revision rounds**, enforced in code, not just in the prompt. |
| `→ get_image_links` | The `gs://` images become **signed HTTPS links**, valid for 24 hours. Agent Engine signs as a dedicated service account. The grant is scoped to that one account, and the deploy adds it and teardown removes it. |
| `→ project_manager` | The PM turns the approved campaign into a dated plan: timeline, tasks, budget, milestones. If Notion is configured, it writes a Notion project with its tasks through the **Notion MCP server**, behind a write guard that never deletes. |

If there is time left, cover the engineering:
- **Locked builds:** every container and the Director install exactly the tested versions from `uv.lock`.
- **Deploys are idempotent:** redeploying updates the same engine in place.
- **Retries:** with backoff on every model call.
- **An offline test suite:** more than 500 tests.

* * *

## 4. The Screens, in Order (06:30 – 12:00)

1. **The final campaign (terminal).** Scroll back through:
   - the strategy summary;
   - the three captions;
   - the visual concepts;
   - **Quality Review** (`All Approved: YES`, the score and the Critic's note on the `Avoid:` constraint);
   - **Project Timeline**, with its `Notion Status` line;
   - `Generated Images (links expire 24 h after the run):`.

2. **An image.** Cmd- or Ctrl-click one of the three links. It opens in the browser with no sign-in, because the link is signed.

3. **Trace Explorer.** Filter to the run's time window. Open the Director's trace and show:
   - one span per model call;
   - one span per specialist call, in the order you just narrated.

   Say: "this is the observability hook for per-run cost tracking", which is planned future work (F1).

4. **Cloud Run logs** (`project-manager` → Logs). Show:
   - `INFO ai_creative_studio.project_manager: Notion configured (data sources: Projects, Tasks)`;
   - the `Notion tool call N: API-post-page` lines.

   They show the tool names only: no arguments, IDs or tokens are ever logged.

5. **Notion** (if configured). The new project page, with its tasks linked, dated and assigned.

6. **(Optional) A follow-up.** Only in a terminal session, and the run must still be open. Type a reply such as `retitle caption 2 to "Morning Ritual"`. The Director sends it to the same session and reruns only what's needed.

* * *

## 5. After the Demo

1. **Tear down.** Run the dry run first:

   ```bash
   bash deploy/teardown_gcp.sh --dry-run
   bash deploy/teardown_gcp.sh            # type yes; about 1 minute
   ```

   The images bucket is kept, so the demo's links keep working for 24 hours. Add `--include-bucket` to delete it.

2. **Trash the demo's Notion pages:** see [cleaning up Notion pages](how-to-use-the-project-manager.md).

* * *

## 6. If Something Goes Wrong

| Symptom | What to do |
| --- | --- |
| `error: agent_engine.id is empty in config.yaml` | The Director isn't deployed. Deploy it (6.5 min), or run the same brief locally: `cfoundry dev up`, then `cfoundry run --local --local-specialists -f data/briefs/revision-loop.md` |
| The run is still going after about 12 minutes | It's close to the 15-minute request limit. Carry on talking. If it is cut off, the images and Notion pages already made remain: show those |
| A card check isn't `200` | Redeploy that service: `uv run python deploy/deploy_all_specialists.py --only <name>` (about 6 min), then redeploy the Director only if its URL changed |
| The Critic says NEEDS_REVISION | Good: that's the loop. Narrate the revision round. It ends APPROVED, or after two rounds with the last verdict stated openly |

More fixes are in [the deploy guide's troubleshooting](how-to-deploy-campaign-foundry.md#10-troubleshooting).
