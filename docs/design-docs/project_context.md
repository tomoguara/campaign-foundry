# Multi-Agent Creative Studio (Campaign Foundry) — Project Context Document

> **Status**: Planning / Design Phase
> **Owner**: Ton Oguara
> **Last updated**: 2026-11-28
> **Reference sources**: "Multi-Agent Creative Studio — Problem Statement, Requirements & Evaluation Guide" [1]; "Project Milestones & FAQs" [2]; "Capstone Grading Rubric" [3]; "Capstone Notes" (instructor: Shajan Dasan) [4]; starter repository [5] and reference walkthrough (codelab) [6]; course kickoff slides [7]
> **Design items**: D1–D6, summarized in §7.3. All six are **confirmed** (D1, D2, D4, D5 applied; D3 specified, CLI options in place; D6 groundwork applied, migration in M2)

* * *

## 1. System Description

Campaign Foundry is a **distributed multi-agent system** that turns a single short campaign brief into a complete, ready-to-use Instagram campaign: audience/competitor/trend research, three caption variations, real generated images, an automated quality review with a revision loop, and a project timeline (optionally synced to Notion).

It is built on Google's Agent Development Kit (ADK). A **Creative Director** orchestrator agent is the only agent the user talks to: it treats each of the five **specialist** agents as a remote tool, calls them over the **A2A protocol** in a fixed order, carries each output forward as structured context for the next, enforces a machine-readable quality gate with an automatic revision loop, and assembles the final campaign.

The specialists run as **independent services**: each is its own Docker container deployed to Cloud Run, publishing an A2A agent card. The orchestrator runs on **Vertex AI Agent Engine**. The Designer produces **real images** (Gemini image model) stored in **Cloud Storage** and referenced by `gs://` URI. The Project Manager connects to Notion through an **MCP** toolset when configured.

### What the system solves (the real-world pain points)

Producing a single social media campaign today is a slow relay race across four or five people [1]. The pain points this system targets:

*   **Sequential handoffs** — research, copy, design, review, and planning happen one after another, with idle waiting between every step.
*   **Manual revision routing** — when a reviewer rejects copy or a visual, a human has to send the feedback to the right person and track the rework.
*   **Lost context** — the designer rarely reads the full audience research; the copywriter rarely sees the visual constraints.
*   **Text-only output** — captions and images are produced in separate tools, then stitched together by hand.
*   **It does not scale** — running ten campaign variations means ten times the people-hours.

### What the system does NOT do (core build scope)

*   No human in the loop during a run: one brief in, one campaign out. Post-delivery user revisions are handled as a new conversational request to the Director (agent reusability), not as a mid-run interrupt.
*   Instagram only. No other platforms, and no scheduling or posting to Instagram.
*   No campaign-variant generation beyond the three caption tonal registers.
*   No multi-campaign persistence: each run is one Agent Engine session; nothing is stored across runs except images in GCS.
*   No end-user authentication: Cloud Run services deploy with `--allow-unauthenticated` for the workshop.
*   No automated test suite from the scaffold (verification is hands-on per [1] §5.9); `tests/` currently holds CLI smoke tests.
*   Notion is optional: the timeline must never depend on it.

* * *

## 2. Core Architecture

### 2.1 Context (Level 0)

![Context diagram](images/01-context.png)

Scope and boundaries:

*   **Actors**: the **Marketer** (brief in, campaign out — talks only to the Creative Director) and the **Developer** (deploys, verifies, and tears down the system via the `cfoundry` CLI).
*   **In scope**: all six agents, the A2A wiring, image generation and storage, the quality gate and revision loop, and the optional Notion sync.
*   **Out of scope at the boundary**: the Vertex AI / Gemini models, Cloud Storage, web search, and Notion are consumed as external systems — this project builds against them, not them.
*   Hosting platforms (Cloud Run, Agent Engine) are part of the system (they run the agents) and appear in the level-1 and deployment views.

### 2.2 Level 1 Decomposition

![Level 1 decomposition](images/02-level1.png)

*   The **Creative Director** (Agent Engine) is the only agent the Marketer talks to.
*   The five **specialists** (Cloud Run) never talk to each other — everything routes through the Director over A2A.
*   Each specialist's direct external dependencies: Strategist → web search; Designer → image model + GCS; Critic → multimodal review (Vertex fetches GCS server-side); PM → Notion via MCP. All agents generate text via Gemini on Vertex AI.
*   Specialist internals (agent, tools, skill, retry) are detailed in §2.6 and §4.

### 2.3 High-Level Data Flow

One campaign run, in order:

1.  **Brief in.** The Marketer gives the Director one campaign idea.
2.  **Plan.** The Director announces the complete plan (all five specialists) exactly once, before the first tool call.
3.  **Research.** The Brand Strategist returns four labelled sections (audience, competitors, trends, strategic insights).
4.  **Copy.** The Copywriter returns three caption variations built on the research, using the `instagram-copywriting` ADK Skill.
5.  **Visuals.** The Designer generates one image per caption concept, uploads each to GCS, and returns a `gcs_uri` per concept.
6.  **Review.** The Critic scores the copy and inspects the actual images, returning a strictly structured `APPROVED` / `NEEDS_REVISION` verdict. On `NEEDS_REVISION`, the Director re-runs the failing specialist(s) with the feedback and re-reviews, within a bounded number of rounds (D5) — §3.3.
7.  **Plan.** Once approved, the Project Manager builds the timeline and task list (optionally synced to Notion).
8.  **Campaign out.** The Director assembles research, captions, images (signed links), the review, and the timeline into one finished campaign.

![End-to-end campaign sequence](images/04-campaign-sequence.png)

### 2.4 Hand-Off Data Contracts

The "shared state" of this system is the **context the Director carries between agents**: each agent's output becomes structured input for the next [1]. The contracts:

| # | Hand-off | Producer | Consumer | Payload (shape) | Contract notes |
| --- | --- | --- | --- | --- | --- |
| 1 | Brief | Marketer | Director | Free-form text | One short brief; recommended field set in §3.7 (D4) |
| 2 | Research | Brand Strategist | Director → Copywriter | Four labelled sections: **Audience Insights**, **Competitive Analysis**, **Trending Topics**, **Key Strategic Insights** | Research only — no copy or visuals; queries include the current year |
| 3 | Copy | Copywriter | Director → Designer, Critic | Exactly three captions, each with a hook (first line), 5–10 hashtags, one CTA, and a distinct tonal register | Must build on the strategist's research, not start from a blank page |
| 4 | Visuals | Designer | Director → Critic, PM | One block per caption, in caption order: `**For Caption [N]: "[Title]"**`, `Concept:`, then `Concept name:` (`caption-<N>-<slug>`, the join key), `Prompt:`, `Generated:` (**`gcs_uri`** or `ERROR - …`), `Style:`, `Colors:`, `Mood:`, `Format:` (ratio, orientation, and the real size, e.g. `4:5 portrait (928x1152)`; K11) | One image per caption, mapped by caption number; `gs://` URI, never raw bytes; a failed image does not stop the others (m3-designer D2) |
| 5 | Verdict | Critic | Director | Strict POSTS / VISUALS / OVERALL format with 1–10 scores and `APPROVED` / `NEEDS_REVISION`; every Issues, Suggestions, and Priority Revisions point starts `Caption N:` or `All captions:` (m4-critic D3). Input: the brief, Key Strategic Insights, three captions, the Designer's full blocks, and "Captions without an image"; a re-review adds its round label (D15) | Exact format in §3.2 — the orchestrator parses it programmatically; `src/campaign_foundry/verdict.py` parses it for the tests and the CLI (D18) |
| 6 | Approved campaign + image links | Director | Project Manager | Five labelled sections (m5-project-manager D2): `CAMPAIGN BRIEF:` (verbatim), `INSTAGRAM CAPTIONS:`, `VISUAL CONCEPTS:` (`- Caption N - <concept name> - <Format>`), `REVIEW:` (the last OVERALL block), `Generated Images (links expire <N> h after the run):` (`- <concept name>: <https link> - <gs:// URI>`; N = the `get_image_links` lifetime, or the header `Generated Images (links are not signed):`; `m6-director` D4). A sync-only retry adds `EXISTING PLAN:` | Only the brief is required; nothing is invented. The PM always produces the text plan, Notion or not |
| 7 | Plan | Project Manager | Director → Marketer | **Project Timeline** (four ISO-dated phases), **Task List** (8–12 rows: Task / Owner / Deadline / Status), **Budget Breakdown** (sums exactly to the brief's budget, or `Not specified in the brief`), **Milestones** (3–5, on phase ends), **Notion Status** (one of three forms) | Strategy starts today; launch is today + the brief's timeline (14 days when none, with an Assumption line); unapproved work adds `Resolve open review issues`. Checked by `src/campaign_foundry/plan.py` (D4). A sync-only reply repeats the plan with a new Notion Status (D5) |
| 8 | Finished campaign | Director | Marketer | Research, captions, visuals, quality review, timeline, and the image links as one presentation | Director presents full specialist outputs (no summarizing/filtering unless an output exceeds 2000 words) |

### 2.5 Agent Registry

The roster is fixed from day one; the addresses change. One registry is the single source of truth for "who is who and where to find them" — the CLI, the orchestrator's tool registration, and the deploy scripts all consume it.

Canonical table (CLI names follow pipeline order — the CLI is the architecture):

| CLI name | ADK agent name | `agents/` directory | Cloud Run service | URL env var | Local port (D2, default base) |
| --- | --- | --- | --- | --- | --- |
| `strategist` | `brand_strategist` | `brand_strategist/` | `brand-strategist` | `STRATEGIST_AGENT_URL` | 8081 |
| `copy` | `copywriter` | `copywriter/` | `copywriter` | `COPYWRITER_AGENT_URL` | 8082 |
| `design` | `designer` | `designer/` | `designer` | `DESIGNER_AGENT_URL` | 8083 |
| `critic` | `critic` | `critic/` | `critic` | `CRITIC_AGENT_URL` | 8084 |
| `pm` | `project_manager` | `project_manager/` | `project-manager` | `PM_AGENT_URL` | 8085 |
| `director` | `creative_director` | `creative_director/` | (Agent Engine; `AGENT_ENGINE_ID`) | — | 8086 (`adk web`) |

Where the registry lives today:

*   `src/campaign_foundry/cli/_common.py` — the `Specialist` and `DeployTarget` enums, `AGENT_DIRS` (CLI name → `agents/` directory), `agent_dir()`, and the D2 helpers: `PIPELINE_ORDER`, `URL_ENV` (CLI name → URL env var), `local_port()`, `local_url()`, `resolve_agent_url()`.
*   `deploy/env_utils.py` — `get_agent_name_mapping()` (Cloud Run service name → URL env var), `format_env_vars_for_orchestrator()`.

> **Design rule**: the two mappings above must stay in sync with the canonical table. When the CLI is implemented, the registry in `_common.py` should be the one place that holds the table, and `deploy/env_utils.py` should consume it (or both should be generated from it), so adding or renaming an agent is a one-file change.

**Local port rule**: `port = CFOUNDRY_PORT_BASE + position in pipeline order` (strategist +0, copy +1, design +2, critic +3, pm +4, director +5). `CFOUNDRY_PORT_BASE` defaults to **8081**, which gives the 8081–8086 column above. If another local tool uses that block (for example Confluent's Schema Registry, REST Proxy, and Connect default to 8081–8083), set `CFOUNDRY_PORT_BASE=9101` (or any free block) and every port moves together; nothing else changes. The base must be 1024–65530. `local_port()` in `_common.py` implements this.

**URL resolution rule** (implemented by `resolve_agent_url()` in `_common.py`, used by the CLI):

*   `*_AGENT_URL` values are **base URLs with no card path** (`https://copywriter-….run.app`, `http://localhost:8082`). The Director adds `/.well-known/agent.json` itself (§2.6), so a card path in the env var would be appended twice.
*   A **set and non-empty** env var wins; otherwise the URL falls back to `http://localhost:<local_port>`. The rule is `os.environ.get(url_env) or local_url`, **not** `os.environ.get(url_env, local_url)`: `.env.example` ships the keys empty, and `load_dotenv()` sets them to `""`, which would defeat a default argument.
*   `prefer_local=True` ignores the env vars. This is how `cfoundry run --local --local-specialists` (D3) reaches local agents **after** a deploy has written Cloud Run URLs into `config.yaml` (`deploy_all_specialists.py` overwrites them in place, so without it local runs would quietly call Cloud Run).
*   The Director itself never falls back to `localhost`: on Agent Engine that would register tools pointing at nothing. It reads only the `*_AGENT_URL` env vars (the starter's `if <name>_url:` pattern). For an in-process local run, the CLI resolves the five URLs and sets them in the process environment before importing `root_app`.

> **Confirmed (D2, 2026-11-28)**: local ports **8081–8086 in pipeline order by default**, set by `CFOUNDRY_PORT_BASE`; the URL rule above; `PORT` and `HOST=127.0.0.1` passed per process and never put in `.env`; and a way to force local URLs (`prefer_local`, exposed as `--local-specialists` by D3). Rationale: sequential, matches pipeline order, gives `cfoundry agent <name>` / `cfoundry card <name>` a deterministic home for every specialist, and a port conflict is a one-variable fix. 8091–8096 was rejected as the default because it is Couchbase's default range. **Applied**: Brand Strategist `PORT` default 8082 → 8081 (the other four kept the container default 8080 at first; each now defaults to its D2 port, set in its milestone: Copywriter 8082, Designer 8083, Critic 8084, Project Manager 8085 in M5); registry helpers in `_common.py`; `.env.example` comments; tests in `tests/test_cli.py`. Local run rules are in §8.4.

### 2.6 A2A Wiring (Agent-as-Tool)

Each specialist publishes an **agent card** at `/.well-known/agent.json` via the ADK A2A bootstrap (`to_a2a(root_agent, host=PUBLIC_HOST, port=PUBLIC_PORT, protocol=PROTOCOL)`) [5]. The Director does not import any specialist code — it wraps each remote specialist as a tool [1]:

```python
# agents/creative_director/agent.py (m6-director D1): one table, one loop
for spec in SPECIALISTS:  # pipeline order
    url = (os.getenv(spec.url_env) or "").strip().rstrip("/")
    if url:
        remote = RemoteA2aAgent(name=spec.tool_name, description=spec.description,
                                agent_card=f"{url}/.well-known/agent.json")
        tools.append(AgentTool(agent=remote))
```

> **Rubric-critical**: specialist logic must never be duplicated in the orchestrator (A2A & Distributed Architecture criterion, 15% of the grade [3]). Each remote "call" is a network request to an independent service that can be updated, restarted, or scaled without touching the others [1].

The interior of a specialist service — ADK agent, toolsets, skill, and retry wiring — is shown below.

![Specialist agent internals](images/03-specialist-internals.png)

* * *

## 3. Key Design Details

### 3.1 Agent-as-Tool Mental Model

The orchestrator does not contain the specialists' logic; it treats each remote specialist as a callable function: "send the brief to the Brand Strategist, wait for the answer, then pass it to the Copywriter" [2]. Consequences: the Director's instruction lists the specialists as available tools (the `{available_agents}` placeholder is filled at runtime from the env vars); the Director never creates campaign content itself; and a "call" is a network round-trip (A2A) that can fail like any HTTP call — which is what the reliability layers in §9 exist for.

### 3.2 The Critic's Strict Verdict Format

The Critic's output is read by the orchestrator **programmatically** to decide whether to loop back — any wording or structural drift breaks the revision workflow [1][2]. The exact required format (from the starter's `critic/agent.py` system instruction):

```
**POSTS REVIEW:**
- Score: [X/10]
- Status: [APPROVED or NEEDS_REVISION]
- What Works: [specific strengths]
- Issues: [specific problems if any]
- Suggestions: [concrete improvements if NEEDS_REVISION]

**VISUALS REVIEW:**
- Score: [X/10 or N/A]
- Status: [APPROVED or NEEDS_REVISION or NOT_REVIEWED]
- What Works: [specific visual strengths from actual image review, or "No images provided for review."]
- Issues: [specific problems if any, or "None"]
- Suggestions: [concrete improvements if NEEDS_REVISION, or "None"]

**OVERALL ASSESSMENT:**
- All Approved: [YES or NO]
- Priority Revisions: [most important fix if All Approved = NO]
- Overall Score: [X/10]
```

Scoring guide (fixed in the instruction): 9–10 APPROVED (exceptional, publish as-is); 7–8 APPROVED (good, minor polish only); 5–6 NEEDS_REVISION (has potential); 1–4 NEEDS_REVISION (significant issues).

Rules that keep the format rock-solid:

*   The Critic must call `review_image` **once per image** before writing the VISUALS REVIEW section, and use the tool's returned scores directly — no re-scoring or guessing from text [1][2].
*   **No images** → the VISUALS section is written with `Score: N/A`, `Status: NOT_REVIEWED`, and NOT_REVIEWED is treated as approved when computing the overall verdict (a copy-only run is not blocked) [2].
*   Aggregation across concepts uses the **lowest score**; the overall verdict is NEEDS_REVISION if any concept needs revision [2].

Field rules added by m4-critic (D3–D6, D14), inside the fixed format:

*   **Caption numbers**: every point in Issues, Suggestions, and Priority Revisions starts with `Caption N:` (or `All captions:` for a set-wide point), separated by `; `. Suggestions name the concrete change ("Caption 2: describe the laptop as an unbranded generic laptop with a plain matte lid"), never a general direction. Both revision paths need the numbers (D5 rules 1 and 4).
*   **POSTS hard checks** force NEEDS_REVISION (score at most 6), naming the caption: exactly 3 captions in a full review; the heading `**Caption N: Title (Register)**`; 5–10 hashtags; exactly one CTA; nothing the brief says to avoid. Hook, register distinctness, voice, CTA persuasiveness, and engagement set the score only.
*   **A missing image** (listed under "Captions without an image") or **a failed review** (`review_image` status `error`) makes VISUALS NEEDS_REVISION, with `Caption N: no image was generated` or `Caption N: review failed: <hint>`. The score comes from the reviewed images, or is `N/A` with NEEDS_REVISION when none was reviewed; NOT_REVIEWED stays for "no images in the request".
*   **Placeholder images** (§3.4) do not count: all placeholders → `Score: N/A`, `NOT_REVIEWED`, What Works "Placeholder images (development backend): content not reviewed."; mixed → the real images decide, and each placeholder is noted `Caption N: placeholder, not reviewed`. Each block's `Format:` line is checked against its ratio (1:1 → 1024x1024, 4:5 → 928x1152); a mismatch is an Issues point that does not change the status.
*   **Overall**: All Approved is YES only if POSTS is APPROVED and VISUALS is APPROVED or NOT_REVIEWED. Overall Score is the lower of the POSTS and VISUALS scores (POSTS alone when VISUALS is N/A). No preamble or closing text; English.

### 3.3 Revision Loop Rules

![Quality gate and revision loop](images/05-revision-loop.png)

**Source conflict (resolved by D5).** The spec, the FAQ, and the rubric's 100-point description all say the loop repeats **until approved** [1][2][3], and the M6 self-check expects the loop to fire once "and end in APPROVED" [2]. The starter prompt capped it at one round [5], and, more importantly, never sent the revised work back to the Critic: after a revision it went straight to the PM. So no run could ever end in APPROVED after a revision, whatever the cap.

> **Confirmed (D5, 2026-11-28)**: loop **until APPROVED, with a Critic re-review after every round, at most 2 rounds per campaign**; the cap is enforced in code; after the cap the latest versions go to the PM with the last verdict stated openly. Rationale: meets the "until approved" requirement for any realistic borderline brief while keeping cost-explosion protection. **Applied**: REVISION WORKFLOW rewritten in `creative_director/prompt.py` (plus STEP 4/STEP 5 of the main sequence); new `creative_director/revision_guard.py` wired into `agent.py`; K7 fixed in the same edit; diagram 05 redrawn; `tests/test_revision_guard.py`.

> **Amended (D5 rules 1 and 4, 2026-12-04, `m2-copywriter` design D5)**: titles are labels, not posted text. The old rule 4, however, kept the Critic from changing a caption's theme or tone. Copy revisions now keep the caption **numbers and order**; images map to captions by number; a title changes only when the Critic's feedback asks for a new theme, angle, or tone. A retitled caption gets a new image in the same round. **Applied**: the Copywriter instruction and `creative_director/prompt.py` revision wording (`tests/test_director_prompt.py`). End-to-end verification is in M6.

**Rules** (the prompt's REVISION WORKFLOW):

1.  **Mapping**: POSTS REVIEW = NEEDS_REVISION → re-run the Copywriter; VISUALS REVIEW = NEEDS_REVISION → re-run the Designer; both → Copywriter first, then Designer (visuals should match the final copy). A copy revision that changed a caption's title → also re-run the Designer for that caption in the same round, inside the same Designer call when VISUALS also needs revision (amended 2026-12-04). `NOT_REVIEWED` counts as approved and never triggers a Designer revision (K7).
2.  **A round** = revise everything marked NEEDS_REVISION, then **one** Critic re-review. Rounds are counted **per campaign**, not per deliverable, so the worst case is bounded: at most 2 extra Copywriter calls, 2 extra Designer calls (up to 6 regenerated images), and 2 extra Critic calls (up to 6 extra `review_image` calls). Per-deliverable counting could stagger (copy, then visuals, then copy again) into four or more re-reviews.
3.  **Revision request content**: the original brief + the current version + the Critic's exact feedback + a `REVISION (round N of 2)` label. Designer revisions also receive the current captions.
4.  **Copy revisions keep the caption numbers and their order**, so each image still maps to its caption (by number). A caption's title, and with it its theme and register, changes **only when the Critic's feedback asks** for a different theme, angle, or tone for that caption (amended 2026-12-04).
5.  **Re-review covers the full package**: the latest captions plus every current `gcs_uri` (revised or not), so the Critic can check that visuals still match revised copy (its "visual-copy alignment" criterion). If they no longer match, the Critic flags the visuals and the next round revises them.
6.  **Visible round count**: the Director announces "Revision round N of 2" each round, so the count is in the transcript and survives compaction summaries.
7.  **After the loop**: the PM receives the **latest** versions (and `get_image_links` the current `gcs_uri`s, never superseded images). The final presentation states the last verdict and score; unapproved work is never described as approved. Picking the best-scoring version across rounds was rejected as extra state for the model to track.

**Code backstop (`creative_director/revision_guard.py`)**: a `before_tool_callback` / `after_tool_callback` pair on the Director.

*   Each of `copywriter`, `designer`, and `critic` gets **1 first call + 2 more** per invocation; a 4th call returns `{"status": "revision_cap_reached", "message": "REVISION CAP REACHED: …"}` without calling the specialist, and the prompt tells the Director to proceed to the PM when it sees that.
*   Counters live in ADK **`temp:` session state**, which lasts one invocation and is never persisted (verified in `google-adk` 1.31.1, `BaseSessionService.append_event`). A new user message starts from zero, so post-delivery revision requests (§1) are not blocked.
*   Calls whose output looks like a rate-limit failure (`429`, `RESOURCE_EXHAUSTED`, `rate limit`, the same markers the prompt uses) are not counted, so the prompt-level 429 retry does not use up a round. Total attempts are still capped at 6 per specialist, so a misdetected failure cannot open an unbounded loop.
*   ADK runs after-callbacks even for blocked calls; the guard ignores its own cap responses.
*   No ADK imports: it is tested with plain objects (`tests/test_revision_guard.py`).

### 3.4 Image Handling Rules

*   **`gcs_uri`, never raw bytes** — raw bytes would bloat every response and make it hard for later agents to reference the image cleanly [2].
*   **Aspect ratio: prompt hint and `ImageConfig`** (m3-designer D6). The prompt ends with "Generate this as a square 1:1 image." or "…a portrait 4:5 image." (no pixel sizes), and the call sets `GenerateContentConfig(image_config=ImageConfig(aspect_ratio=…))`. The course's "aspect ratio is not a real API parameter" [1][2] is outdated for this model: the explore probe (2026-12-05, `gemini-3.1-flash-image` on `global`) got PNG **1024×1024** for 1:1 and **928×1152** for 4:5, and the config was accepted. Only `1:1` and `4:5` are allowed; anything else is rejected before any model call. 4:5 is the default; the brief's `Image format` line can ask for 1:1.
*   **Real sizes, not 1080 px** (K11): the `Format:` line reports the size of the stored file from the tool result.
*   **The image model is not an ADK agent**: `GEMINI_IMAGE_MODEL` (default `gemini-3.1-flash-image`) does not support tool-calling, so it is called directly inside the Designer's `generate_image` FunctionTool [1][2][5].
*   **Blob naming**: `campaign-images/{concept_name}-{uuid4().hex[:8]}.{ext}` (extension from the returned mime type) [5]. The tool slugifies `concept_name` (lowercase `[a-z0-9-]`, at most 60 characters, fallback `image`) and returns the slug it used; the Designer names images `caption-<N>-<slug>`. Each object carries metadata `model`, `aspect_ratio`, `concept_name`, and `prompt` (first 500 characters).
*   **Development image backend** (m3-designer D18): `image_backend: placeholder` in `config.yaml` (`IMAGE_BACKEND`) makes the tool store a solid-colour PNG at the sizes above instead of calling the image model, so development runs bill no image calls. Everything after the model call (upload, metadata with `model: placeholder`, result) is the same. The deploy never passes `IMAGE_BACKEND`, so deployed services always use Gemini. The final verification pass uses `gemini` (D21).
*   **Review without GCS credentials**: the Critic passes the `gs://` URI to Gemini via `Part.from_uri()`; Vertex AI fetches the image server-side, so the Critic container needs no GCS credentials [5]. A URI that does not start with `gs://` is rejected before any model call (m4-critic D12).
*   **Placeholder images are marked and skipped with two keys** (m4-critic D13, D17): the Designer stores placeholder images as `campaign-images/ph-{slug}-{uuid8}.png` (the returned `concept_name` has no `ph-`; metadata `model: placeholder` is unchanged). `review_image` skips the model call only when the Critic's own `IMAGE_BACKEND` is `placeholder` **and** the object name starts with `ph-`, returning "Placeholder image (development backend): content not reviewed." The deploy never passes `IMAGE_BACKEND`, so a deployed Critic reviews every image; the `ph-` key keeps real images (such as the test fixtures) reviewed under a development config. The Critic needs no GCS read.
*   **Signed links for humans**: the Director's `get_image_links` mints short-lived (1-hour, v4) HTTPS URLs via the IAM Sign Blob API for the final campaign presentation [5].

### 3.5 Region Rules

*   `GOOGLE_CLOUD_LOCATION=global` applies to the **Vertex AI model endpoint only** (unlocks preview models) [1][2].
*   `CLOUD_RUN_REGION` must be a **real region** (e.g. `us-central1`) for Cloud Run and Agent Engine — `global` fails the deploy [1][2][5].
*   The deploy code deliberately keeps the two variables separate so model routing and service region cannot conflict [5].

### 3.6 URL and ID Resolution

*   `deploy_all_specialists.py` writes the deployed `agent_urls` back into `config.yaml` after the Cloud Run builds (D6) [2][5].
*   `deploy_orchestrator.py --action deploy` writes `agent_engine.id` (and `resource_name`) back into `config.yaml` when it creates an engine; `run_campaign.py` then resolves the engine as `projects/{PROJECT}/locations/{REGION}/reasoningEngines/{AGENT_ENGINE_ID}` [2][5].
*   The Director reads the five URL env vars at runtime and registers only the ones that are set — the `{available_agents}` list in its instruction adapts [5].

### 3.7 Brief Format (D4)

The input is one short brief — free-form text is the requirement [1].

> **Confirmed (D4, 2026-11-28)**: the brief stays **free-form**, with a recommended template documented in the README and used by every sample brief. Rationale: explicit fields (audience, brand voice, budget) measurably drive the Strategist and PM outputs, while free-form still works interactively because the Director asks one focused clarifying question when a request is genuinely ambiguous [5]. **Applied**: the canonical sample is `data/briefs/ecoflow.md`; `run_campaign.py` reads it instead of an inline copy; `tests/test_cli.py` checks the sample against the template.

**Template**

```text
Create a complete Instagram campaign for:
- Product: <name and one-line description>
- Target Audience: <who, age range, interests>
- Platform: Instagram
- Goal: <e.g. brand awareness + drive website traffic>
- Brand Voice: <3–4 adjectives>
- Budget: <amount; what it covers>
- Timeline: <e.g. launch in 2 weeks>
```

1.  **The opening line is part of the template, not a field.** The Director first classifies the request (`creative_director/prompt.py`, Request Classification): "create complete campaign" routes to all five agents; "research the market" routes to the Strategist only; "write 3 captions" to the Copywriter only. A bare list of fields leaves that classification to chance. The CLI does **not** add the line itself: `cfoundry run -b "write 3 captions for …"` running only the Copywriter is a legitimate use.
2.  **The seven fields** are recommended, not validated. Each feeds a specialist: product, audience, and goal drive the Strategist; brand voice drives the Copywriter; budget and timeline drive the PM (budget breakdown by category; the timeline is counted from the run date). **Platform** is redundant in an Instagram-only scope but is kept because the Director's example clarifying question asks for the platform, and stating it avoids that question.
3.  **Optional extras**, documented but not required: **image format** (`1:1` square or `4:5` portrait; otherwise 4:5, §3.4), **link** for the call to action, and **things to avoid** (banned words, competitor names, colours). Add them as extra `- Label: value` lines after the seven fields.
4.  **Scripted runs need the full template.** A vague brief makes the Director ask a clarifying question; in a run without a terminal (CI, `--brief-file -`), the CLI exits after the first turn (D3, §8.3 rule 5), so the question ends the run. Use the full template for demos, CI, and any non-interactive run.
5.  **Sample briefs** live in `data/briefs/` and are sent verbatim (`cfoundry run -f data/briefs/ecoflow.md`). Only fictional or public products go there; real client briefs are never committed (they also land in trace spans, §9.3 privacy note).
6.  **A second, borderline demo brief is an M6 task.** The demo and the M6 check need the revision loop to fire visibly (§10, §11), and the EcoFlow brief may pass on the first try. A brief cannot be designed in advance to fail review reliably, so it is written after observing how the Critic scores real output, and saved as `data/briefs/borderline.md`.

### 3.8 Scope Discipline

*   The **Strategist is research-only**: its instruction explicitly forbids writing captions or designs, and its search queries always include the current year (trends and competitor information go stale) [1][2].
*   The **Copywriter** loads the `instagram-copywriting` Skill instead of hardcoding caption rules (rubric criterion 5) [1][3].
*   The **PM** always returns the full text timeline; its Notion instruction section is injected only when credentials are set, so the agent never receives instructions for capabilities it does not have [5].
*   The **Director** never creates content itself, never asks permission before calling tools, and never re-announces the plan after the first tool call [5].

* * *

## 4. Specialist Agents

All five specialists share one shape (diagram in §2.6): an ADK `Agent` built at import time as `root_agent`, a `retry.py` whose `GENERATE_CONTENT_CONFIG` is passed as `generate_content_config`, a `python:3.12-slim` Dockerfile, and an `if __name__ == "__main__"` block. That block wraps the agent with `to_a2a(root_agent, host=PUBLIC_HOST, port=PUBLIC_PORT, protocol=PROTOCOL)` and serves it with `uvicorn` on `HOST:PORT`. The text model is `os.getenv("GEMINI_MODEL", "gemini-2.5-flash")` in every agent (see §6 on fallback drift). Each logs to `ai_creative_studio.<agent>`.

"Provided" below means the starter marks the file or block as complete (`PROVIDED — do not modify`). "TODO n" refers to the numbered `# TODO` comments in the starter.

### 4.1 Brand Strategist

| Aspect | Detail |
| --- | --- |
| **Purpose** | Research only: audience insights, 2–3 competitor brands, 3–5 trending topics [1] |
| **Agent** | `name="brand_strategist"` in `agents/brand_strategist/agent.py` |
| **Tools** | `google_search` (ADK built-in, `google.adk.tools.google_search_tool`; Gemini grounding, so no search API key is needed) |
| **Output contract** | Four labelled sections, exactly: `**Audience Insights:**`, `**Competitive Analysis:**`, `**Trending Topics:**`, `**Key Strategic Insights:**` |
| **Constraints** | Must not write captions, copy, or designs; "the Creative Director coordinates next steps"; every search query includes the current year; today's date is injected into the instruction |
| **Starter TODOs** | **TODO 1**: write `SYSTEM_INSTRUCTION`. It must be an f-string for the `{datetime.date.today()...}` date line in the hint to render. **TODO 2**: add `instruction=`, `description=`, `tools=[google_search]` |
| **Local port** | Code default `PORT=8081` (D2, §2.5); with a custom `CFOUNDRY_PORT_BASE`, pass `PORT` explicitly |
| **Local verification** | `uv run adk web agents` → `brand_strategist`: all four sections are present, current-year context shows, and it declines when asked to write a caption [2] |

> **Implementation note**: the date is computed when the module is imported, so a long-lived container keeps its start-up date. Cloud Run's `--min-instances=0` makes this low-risk. If it matters, ADK accepts a callable `instruction` that is evaluated per request.

### 4.2 Copywriter

| Aspect | Detail |
| --- | --- |
| **Purpose** | Three distinct Instagram captions built on the strategist's research [1] |
| **Agent** | `name="copywriter"` in `agents/copywriter/agent.py`; starter `description` kept; `SYSTEM_INSTRUCTION` revised in M2 for three request shapes: brief + research, no research (write from the brief), and revision (rule 4, §3.3) |
| **Tools** | One `SkillToolset` holding the `instagram-copywriting` skill, loaded at import. The toolset exposes four tools: `list_skills`, `load_skill`, `load_skill_resource` (the reference and asset files), and `run_skill_script` (unused, since the skill has no scripts). It also adds its own "you MUST use `load_skill`" system text. ADK 1.31.1 marks it experimental |
| **Skill files** | `skills/instagram-copywriting/SKILL.md` (mission, five tonal registers, output format, quality bar); `references/caption-formulas.md`; `references/platform-guide.md` (2,200-char limit, ~125-char fold, 5–10 hashtags in three tiers, algorithm signals); `assets/brand-voice-examples.md` |
| **Output contract** | Exactly 3 captions, one tonal register each (from: inspirational, educational, community, urgency/FOMO, story-driven), in the skill's format: `**Caption [N]: [Theme Title] ([Register])**` (the model picks three different registers per brief), caption text (hook before the fold, ≤ 2,200 chars), a `.` line, 5–10 hashtags, `CTA: …` |
| **Constraints** | Review the strategist's research first; no generic openers; a specific CTA; rules come from the skill, not the prompt (rubric criterion 5 [3]) |
| **Starter TODOs** | **TODO 1**: `from google.adk.skills import load_skill_from_dir` and `from google.adk.tools import skill_toolset`. **TODO 2**: `load_skill_from_dir(pathlib.Path(__file__).parent / "skills" / "instagram-copywriting")`, then `skill_toolset.SkillToolset(skills=[skill])`. **TODO 3**: `tools=[<toolset>]`. Import paths verified against the installed `google-adk` 1.31.1 |
| **Local verification** | In `adk web`, the event trace shows `load_skill` and `load_skill_resource` calls, and the reply has three captions in three tones, each with hashtags and a CTA [2]. Local port 8082. Tests: `tests/test_copywriter.py` (offline, plus `live` format and Strategist → Copywriter chain tests) |

> **Known issue K3** (§7.2), **fixed in M2**: `SKILL.md` said "Create 3-5 caption variations" while the agent instruction said "exactly 3". It now says "exactly 3". The same change also rewrote its research step (the research is in the request), made both reference files and the brand-voice examples "Load" steps, and added the register-choice rule and title format (`m2-copywriter` design D8).

### 4.3 Designer

| Aspect | Detail |
| --- | --- |
| **Purpose** | One real image per caption, stored in GCS [1] |
| **Agent** | `name="designer"` in `agents/designer/agent.py`; starter `description` and `Agent(...)` call kept. `SYSTEM_INSTRUCTION` rewritten in M3 (m3-designer D4) for three request forms: brief + captions (research sometimes included), a standalone request (one image per image asked for, one by default), and a revision (regenerate the captions the feedback names or that were retitled; general visual feedback regenerates all; repeat every other block unchanged). Rules: 4:5 by default; one product description, with the product name printed clearly on it in a plain sans-serif font, written as the brief writes it and followed by a sentence spelling it letter by letter (m4-critic D17, D26), used word for word in every prompt (D23); no words except that name, and no readable text on screens; no real logos or competitor products, with every device and prop described as unbranded (m4-critic D17), no recognisable real people, respect the brief's avoid line; call `generate_image` for every caption in one step; one prompt rewrite after a refused image; visuals only |
| **Output contract** | §2.4 #4: one block per caption, `Concept name: caption-<N>-<slug>`, `Generated: gs://…` or `ERROR - …`, `Format: 4:5 portrait (928x1152)` |
| **Tool** | `FunctionTool(func=generate_image)` from `image_gen_tool.py` |
| **Signature** | `async def generate_image(concept_name: str, image_prompt: str, aspect_ratio: str, tool_context: ToolContext) -> dict` |
| **Returns** | `{"status": "success", "gcs_uri", "concept_name", "aspect_ratio", "mime_type", "width", "height"}` or `{"status": "error", "error": "<hint>"}`; never bytes. Errors name the fix: unset or missing bucket, `roles/storage.objectCreator`, unknown model or location, rejected `image_config`, `429: image quota exhausted…` |
| **Model call** | `genai.Client(vertexai=True, project, location=GOOGLE_CLOUD_LOCATION)` per call; `await client.aio.models.generate_content` with `model=GEMINI_IMAGE_MODEL` (default `gemini-3.1-flash-image`), `response_modalities=["IMAGE", "TEXT"]`, `ImageConfig(aspect_ratio=…)`; retry 5 / 2× / 30s on 429/500/503/504; 180s timeout. The first non-thought image part is used; a missing image returns the finish or block reason |
| **Storage** | `campaign-images/{slug}-{uuid8}.png` (or `.jpg`), or `campaign-images/ph-{slug}-{uuid8}.png` for a placeholder (m4-critic D17), in `GCS_IMAGES_BUCKET`, with metadata (§3.4), uploaded in a worker thread; the deploy grants the service account `roles/storage.objectCreator` on that bucket |
| **Side effect** | Saves the image as an ADK artifact so `adk web` renders it inline. `SAVE_ARTIFACTS` is set to `False` in `__main__` before `to_a2a`, so the A2A service keeps no copies (K9) |
| **Development backend** | `image_backend: placeholder` (§3.4, m3-designer D18) |
| **Local verification** | Local port 8083. Tests: `tests/test_designer.py` (offline with patched clients, plus `live` tool and agent tests that delete their objects). Guide: `docs/how-to-guide/how-to-use-the-designer.md` |

> **Concurrency**: the tool is fully async (`client.aio` and `asyncio.to_thread` for the upload), so the image calls ADK issues in one step run concurrently and the A2A server stays responsive. There is no concurrency cap; a `Semaphore(2)` is the prepared fallback if live runs show concurrent 429s.

### 4.4 Critic

| Aspect | Detail |
| --- | --- |
| **Purpose** | The quality gate: score copy and the actual images and return the strict verdict in §3.2 [1] |
| **Agent** | `name="critic"` in `agents/critic/agent.py` (provided `Agent(...)`, unchanged); local port **8084**. The instruction (revised in m4-critic D8, provided wording and the format block kept verbatim) holds the exact format, the scoring guide, the "call `review_image` once per image" rule, lowest-score aggregation, the NOT_REVIEWED rule, and the §3.2 field rules: the three request shapes (full review, `RE-REVIEW (after revision round N of 2)` reviewed fresh, standalone), the caption join by `caption-<N>` in the concept name, caption-numbered concrete feedback, the POSTS hard checks, missing-image / review-error / placeholder handling, the `Format:` check, the overall rules, and a review-only scope line |
| **Tool** | `FunctionTool(func=review_image)` from `image_review_tool.py` |
| **Signature** | `async def review_image(gcs_uri: str, concept_name: str, campaign_context: str) -> dict` (m4-critic D12: async for concurrent reviews, K12; a flat dict, `ImageReviewResult(...).model_dump(exclude_none=True)`, K13). `campaign_context` is free text; the instruction lists its contents: product, audience, voice, the brief's avoid line, and that image's caption (D9) |
| **Schemas** | `_GeminiReview` (forces structured JSON): `score: int (1–10)`, `approval_status: "APPROVED" \| "NEEDS_REVISION"`, `what_works`, `issues`, `suggestions`, and (m4-critic D11) `rule_violations: list[str]`. `ImageReviewResult` (unchanged public fields): `status: "success" \| "error"`, `concept_name`, the same five fields (optional), `error` |
| **Model call** | `await client.aio.models.generate_content(...)` on `GEMINI_MODEL` (multimodal text model) with `contents=[image_part, prompt]`, `response_schema=_GeminiReview`, `response_mime_type="application/json"`, **temperature 0.2**, and retry 3 / 2× / 5 s with a 120 s timeout (K4). MIME type from the URI extension (`.png`, `.jpg`/`.jpeg`, `.webp`; others rejected) |
| **Review prompt** (m4-critic D10, D11) | The four starter criteria plus **fixed image rules**, applied on every call. HARD (listed in `rule_violations`): a clearly visible real brand logo or wordmark; the product name missing or misspelt; prominent readable text other than the product name; a recognisable real person; a different product. SOFT (score only): incidental small text, small detail drift, unmarked real-looking objects. The tool then caps the score at 6 on any breach, prepends "Rule breach: …" to `issues`, and **derives `approval_status` from the score** (≥7 APPROVED) |
| **Errors** (D12) | Mapped hints: object not found (stale URI), no read access (bucket grant), unsupported or unreadable image, invalid answer from the model, `429: review quota exhausted…` |
| **Starter TODOs** | In `image_review_tool.py`: **TODO 1**: `types.Part.from_uri(file_uri=gcs_uri, mime_type=mime_type)`; **TODO 2**: `generate_content` with the schema config; **TODO 3**: `_GeminiReview.model_validate_json(response.text)` → `ImageReviewResult(status="success", concept_name=…, **review.model_dump())` |
| **Local verification** | A strong sample → APPROVED and a weak sample → NEEDS_REVISION with a priority fix, both in the exact format; no `gcs_uri` → `NOT_REVIEWED`; OVERALL reflects the lowest image score [2] |

> **K4, K12–K14** (§7.2) are settled in m4-critic D12: retries added; async client; a flat dict result; the `gemini-2.5-flash` fallback recorded.

### 4.5 Project Manager

| Aspect | Detail |
| --- | --- |
| **Purpose** | Turn the approved campaign into a dated plan; optionally write it to Notion via MCP [1]. **Done in M5** (`m5-project-manager`) |
| **Agent** | `name="project_manager"`, built by `create_project_manager_agent()` in `agents/project_manager/agent.py`; description "Project manager that turns an approved campaign into a dated timeline, task list, budget breakdown and milestones, optionally synced to Notion." Local port 8085 |
| **Branching** (D7, D9) | Notion is on only when **all five** values are set: the three secrets in `.env` (`NOTION_TOKEN`, `NOTION_PROJECT_DATABASE_ID`, `NOTION_TASKS_DATABASE_ID`) and the two data source names in `config.yaml` (`notion.projects_data_source` → `NOTION_PROJECTS_DATA_SOURCE`, `notion.tasks_data_source` → `NOTION_TASKS_DATA_SOURCE`; no code default). None set: "Notion not configured" warning. Some set: a warning naming the missing keys. Both run text-only. All set: `Notion configured (data sources: <projects>, <tasks>)`, never IDs (K20) |
| **MCP toolset** (D8, D10, D14) | `McpToolset` over stdio to `notion-mcp-server` (`@notionhq/notion-mcp-server@2.6.1`, global npm install locally and in the Dockerfile; data sources replace databases), 30 s timeout. `tool_filter` exposes six tools: `API-post-search`, `API-post-page`, `API-update-page-markdown`, `API-patch-page`, `API-retrieve-a-data-source`, `API-retrieve-a-page`. Input schemas are normalised (`const` → one-value `enum`) because ADK 1.31.1's Gemini schema conversion rejects `const` (D10 amendment). `errlog` is a redacting pipe that masks `Bearer` tokens and both database IDs (K21) |
| **Instruction** (D6) | A callable, evaluated per request: `Today's date: YYYY-MM-DD (Weekday)` (K6), the plan rules, the format block verbatim, plan-only, English only, the sync-only rule (`EXISTING PLAN:`), and the unapproved-work rule. With Notion, a section that finds both data sources **by name** with one `API-post-search`, creates the project, then every task in one step (linked by the relation), and writes the page body once with `replace_content` (D15: `## Generated Images`, the expiry line, one bullet per image with link and `gs://` URI). No database ID is ever in the instruction |
| **Write guard** (D11, D12) | `before_tool_callback`: `post-page` only into the two configured databases (data source → database map from tool results); `update-page-markdown` only `replace_content`, never `allow_deleting_content`, only on a page created in this request; `patch-page` never `in_trash`/`archived`, only on a created page; any other tool refused. 350 ms pacing; the 31st call is refused. A refused call returns `Blocked: <reason>. Do not retry this call.` Created page IDs live in `temp:` state, one request only. The agent cannot delete or trash anything |
| **Callbacks** | `after_tool_callback=[guard.after_tool, handle_notion_error]`: the first records data sources and created pages; the second turns Notion errors into hints (§9.2). `after_model_callback=normalize_reply` (both branches, D21) rewrites the Notion Status line so only its label is bold |
| **Output contract** | Hand-off #7 (§2.4). Notion Status is one of `Notion not configured - text timeline only`, `Project created: <URL>; <n> of <m> tasks created`, `Notion sync failed: <reason>; the text plan above is complete`. The text plan is always returned |
| **Retry** | Its own `retry.py`: **5 attempts / 2× / 10s initial**, 120s timeout (unlike the other specialists' 3 / 5s) |
| **Verification** | Offline: `plan.py` goldens and drift cases, every guard rule, the hints against recorded 2.6.1 responses (`tests/fixtures/notion/`, IDs replaced), the stderr filter, the switch. Live: the text plan first try, the real server's errors through the callback, a full Notion run, a sync-only run, and the guard, with cleanup through the API (`CF_KEEP_NOTION_TEST_PAGES=1` keeps the pages). Guide: `docs/how-to-guide/how-to-use-the-project-manager.md` |

> **Deploy (K18, D18)**: the deploy stores the three Notion secrets all or none, warning with the missing names when only some are set, and forwards the two data source names to `project-manager` only.

* * *

## 5. Creative Director (Orchestrator)

The only user-facing agent. It runs on Vertex AI Agent Engine, holds no specialist logic, and drives the pipeline through remote tools (§2.6, §3.1).

### 5.1 Construction (`agents/creative_director/agent.py`)

`create_creative_director()` reads `GEMINI_MODEL` and the five `*_AGENT_URL` env vars, builds the tool list and instruction, and returns `(agent, app)`. Both must be set before the module is imported. Implemented in `m6-director` (D1, D2). The module exposes `root_agent` (used by `adk web`) and `root_app` (imported by `deploy_orchestrator.py`).

| Element | Value |
| --- | --- |
| Agent | `name="creative_director"`, `model=GEMINI_MODEL`, required: an unset model stops the import with an error naming `gemini.model` (K2) |
| Always-on tools | `FunctionTool(display_image)`, `FunctionTool(get_image_links)` |
| Remote tools | One `SPECIALISTS` table in pipeline order (tool name, URL variable, card description, one-line role). For each **set, non-empty** URL: `RemoteA2aAgent(name=…, description=<the specialist's own card description>, agent_card=f"{url.rstrip('/')}/.well-known/agent.json")` wrapped in `AgentTool`, plus one available-agents line. Cards are read on first use, so creating the Director makes no network call. One startup warning names every unset URL variable. Offline drift tests compare each description with the specialist's `agent.py` (parsed with `ast`) and the URL variables with `cfoundry`'s `URL_ENV` |
| Instruction | `SYSTEM_INSTRUCTION_TEMPLATE.format(available_agents=…)`; when no URL is set: "No specialist agents configured…" |
| Generation config | `max_output_tokens=20000`, `temperature=0.2`, `HttpOptions(retry_options=RETRY_CONFIG, timeout=120_000)` |
| App | `App(name="creative_director", root_agent=agent, events_compaction_config=EventsCompactionConfig(summarizer=LlmEventSummarizer(llm=Gemini(model=GEMINI_MODEL)), compaction_interval=3, overlap_size=1), plugins=[LoggingPlugin()])`; `token_threshold` unset |

Remote tool names must match the names the prompt uses:

| Env var | `RemoteA2aAgent` name | Description (each specialist's own agent-card description) |
| --- | --- | --- |
| `STRATEGIST_AGENT_URL` | `brand_strategist` | Market research and competitive insights |
| `COPYWRITER_AGENT_URL` | `copywriter` | Expert social media copywriter for creating engaging captions and copy |
| `DESIGNER_AGENT_URL` | `designer` | Creative visual designer for generating social media image concepts (starter, kept in M3) |
| `CRITIC_AGENT_URL` | `critic` | Creative critic for reviewing campaign materials and providing constructive feedback (starter, kept in M4) |
| `PM_AGENT_URL` | `project_manager` | Project manager that turns an approved campaign into a dated timeline, task list, budget breakdown and milestones, optionally synced to Notion (M5) |

> `*_AGENT_URL` values must be bare service roots with no trailing slash (the card path is appended). Wrong URL formatting is a common cause of unreachable agents [2].

> **Why compaction**: a full run carries five specialist outputs, image links, a verdict, and possibly revisions. Compaction every 3 invocations with 1 invocation of overlap keeps the session under the token limit [5]. It works between user messages, so a single long first turn gets no benefit; the guard keeps that turn bounded. The summarizer uses `GEMINI_MODEL` (K2 closed).

### 5.2 Behavior Contract (`prompt.py`)

The instruction is the orchestration logic. Summary of its binding rules [5]:

| Area | Rule |
| --- | --- |
| Classification | **SIMPLE** request → one agent (e.g. "just research"); **COMPLEX** → all five in order |
| Plan | Announce the full plan **once**, before the first tool call; never restate it |
| Per-agent loop | **CALL** with full context (remote agents have no history, so be explicit) → **WAIT** for `tool_output` → **VERIFY** real, relevant output → **CONFIRM** "✓ [Agent] complete. I received …", then announce the next step |
| Designer step | Send the brief, the captions, and the **Key Strategic Insights** section; continue when some captions show `Generated: ERROR` (name them), stop only when no `gs://` URI exists; collect every `gcs_uri` with its `Concept name:`; call `display_image` once per image (m3-designer D13) |
| Verbatim hand-offs | Posts, designer blocks, reviews, and the plan are passed on exactly as returned: every line, headings, hashtags, CTA; never summarized (found in the `m6-director` 8.2 run, where summarized posts failed the first review) |
| Critic step | Send the brief, the **Key Strategic Insights** section, the 3 posts verbatim, the Designer's **full** blocks (every `gcs_uri` with its `Concept name:`, `Prompt:`, and `Format:`), and "Captions without an image: …" (m4-critic D15). A **re-review** sends the same contents, revised, labelled `RE-REVIEW (after revision round N of 2)`: the Critic has no memory of the first review |
| PM step | Call `get_image_links` with all current URIs first. Send one request in the hand-off #6 shape (§2.4; one example in the prompt): the brief verbatim, the latest captions, `VISUAL CONCEPTS:`, the last verdict's OVERALL block, and `Generated Images (links expire <N> h after the run):` with the `expires_in_hours` that `get_image_links` returned (or `Generated Images (links are not signed):`), pairing each link with the `gs://` URI and `Format:` of the block with the same `Concept name:` (m5-project-manager D16). A Notion sync failure (or fewer tasks than planned) offers two retries: **sync this plan** (`EXISTING PLAN:` with the plan as shown, preferred) or **re-plan from scratch**; refresh the links first if they may have expired, judged against the returned lifetime |
| Final output | Sections: Market Research & Strategy, Social Media Posts, Visual Concepts, Quality Review, Project Timeline (the PM's full plan verbatim, with its Notion Status, or `Project Timeline: not available — <error>`), 📸 Generated Images (the same lifetime header, then `[Concept](url)`) |
| Transparency | Present each specialist's full output; summarize only above 2000 words; never invent results |
| Revision | §3.3 workflow and D5 |
| 429 / RESOURCE_EXHAUSTED | Tell the user, retry the same call **once**, then treat it as a hard failure |
| PM failure | Non-fatal (K22): report the error, **continue to FINAL** with every other section and `Project Timeline: not available — <error>`, and offer to retry the timeline (a full STEP 5 re-run). The general STOP rules carry the exception "except the Project Manager step (non-fatal)". A Notion failure is not a PM failure: the plan is complete and Notion Status says what happened |
| Other hard failure | Stop, report the exact error, offer retry / adjust / skip, and **wait for the user** |
| Tool-call syntax | `tool_name(request="…")` only; never `print(...)`, `default_api.…`, `.run(...)` |
| Ambiguity | Ask **one** focused question, only when the brief is genuinely ambiguous |
| Completion | Every agent in the announced plan must be called before finishing |

> **Note**: "wait for the user" after a hard failure is the one sanctioned human touchpoint mid-run. It applies only after HTTP retries and the prompt-level retry are exhausted, so it does not conflict with the no-human-in-the-loop goal for normal runs.

> **K7 (fixed with D5)**: the verdict excerpt in the prompt's REVISION WORKFLOW now includes `NOT_REVIEWED` (and `Score: N/A`), with an explicit rule that it counts as approved, so a copy-only run is never sent to the Designer for revision.

### 5.3 Image Tools

| Tool | Signature | Behavior |
| --- | --- | --- |
| `display_image` | `async (gcs_uri, concept_name, tool_context) -> dict` | Downloads the object and saves it as an ADK artifact so `adk web` shows it inline; returns success silently where no artifact service exists (Agent Engine) |
| `get_image_links` | `(gcs_uris: list[str]) -> dict` | Returns `{"status", "links": [{"concept", "url"}], "signed", "expires_in_hours"}` (`expires_in_hours` only when signed). Mints **v4 signed URLs valid for `image_links.expiry_hours`** (`IMAGE_LINK_EXPIRY_HOURS`, default 24, allowed 1–168; anything else returns an error naming the setting) through the IAM Sign Blob API (no private key). Signing account: `SIGNING_SERVICE_ACCOUNT`, else the credential's SA email (`"default"` is resolved from the metadata server), else, locally, `<GOOGLE_CLOUD_PROJECT_NUMBER>-compute@developer.gserviceaccount.com` (`m6-cli` D9). When it cannot sign (no account, or signing refused), it returns plain `https://storage.googleapis.com/…` URLs with `"signed": false` and `"note": "links are not signed: run cfoundry setup signing"`, never an error (`m6-cli` D23); those links open only on a public bucket |

`deploy_orchestrator.py` sets `SIGNING_SERVICE_ACCOUNT` to the project's default compute SA. Locally with user ADC, run `cfoundry setup signing` once ([AC], done in `m6-cli`): it grants your account `roles/iam.serviceAccountTokenCreator` on the signing SA only, writes `signing_service_account` (and a looked-up `gcp.project_number`), and signs a test payload; `--check` only reports. A required setup step before real-image runs (setup guide, Step 13). The Director never runs it: an agent must not grant itself IAM roles. `m6-deploy` forwards `IMAGE_LINK_EXPIRY_HOURS` to Agent Engine; until then the deployed Director uses 24.

### 5.4 Orchestrator Retry (D1)

The starter's `creative_director/retry.py` sets **5 attempts / 2× / 5s initial** on 429/500/503/504; the 120s timeout lives in `agent.py`. The spec requires the orchestrator to have **more** attempts than the specialists [1], but the Project Manager also has 5 (§4.5), so the starter only ties.

> **Confirmed (D1, 2026-11-28)**: the Director uses **6 attempts**, exponential base 2, 5s initial delay. **Applied** in `creative_director/retry.py` (`attempts=5` → `6`). The Director now strictly exceeds every specialist (PM 5, others 3), and worst-case backoff is about 155s (5 + 10 + 20 + 40 + 80). The 120s per-call timeout is unchanged. Diagram 03's retry note describes the 3-attempt specialist default and needs no change.

* * *

## 6. Technology Stack

| Layer | Technology | Purpose |
| --- | --- | --- |
| **Language** | Python 3.12 (`.python-version`; root `requires-python >=3.11,<3.13`; containers `python:3.12-slim`) | All agents, deploy scripts, CLI |
| **Agent framework** | `google-adk[a2a]==1.31.1` | Agents, tools, callbacks, Skills, `App` + compaction, A2A bootstrap (`to_a2a`), `RemoteA2aAgent` |
| **Agent-to-agent** | A2A protocol (`a2a-sdk` 0.3.x, via ADK) | Agent cards at `/.well-known/agent.json`; remote calls |
| **Text model** | Gemini on Vertex AI, `GEMINI_MODEL` | Every agent, plus the Critic's image review |
| **Image model** | `GEMINI_IMAGE_MODEL` (default `gemini-3.1-flash-image`), global endpoint | Designer's `generate_image` |
| **Model SDK** | `google-genai` (≥1.51 specialists, ≥1.70 Agent Engine) | Direct model calls in tools; retry/timeout options |
| **External tools** | MCP; `@notionhq/notion-mcp-server@2.6.1` (Node, stdio; Notion data sources) | PM ↔ Notion |
| **Specialist runtime** | Cloud Run (source deploy via Cloud Build + Artifact Registry) | Five autoscaling A2A services |
| **Orchestrator runtime** | Vertex AI Agent Engine (`vertexai.agent_engines.AdkApp`; `google-cloud-aiplatform[agent_engines]`) | Managed Creative Director |
| **Object storage** | Cloud Storage | Images (`GCS_IMAGES_BUCKET`); Agent Engine staging (`gs://{project}-agent-staging`) |
| **Secrets** | Secret Manager | Notion token and database IDs |
| **Observability** | OpenTelemetry via Agent Engine tracing + ADK `LoggingPlugin` | Traces and logs (§9.3) |
| **Tooling** | `uv` (+ `uv.lock`), `python-dotenv`, `typer` (`cfoundry`), `uvicorn`, `pytest` | Dependencies, config, CLI, serving, tests |

### Model configuration and fallback drift

| Variable | `.env.example` | Code fallback (agents, `env_utils.py`, deploy scripts) | Notes |
| --- | --- | --- | --- |
| `GEMINI_MODEL` | `gemini-3-flash-preview` (`config.example.yaml`) | **none** (K2/K14 closed in `m6-director`) | Required: every agent, the Critic's image review, and the deploy scripts stop with an error naming `gemini.model` when it is unset. One helper, `model_check.py`, copied byte-identical into each agent folder (tested). The deploy scripts forward the value to every service |
| `GEMINI_IMAGE_MODEL` | `gemini-3.1-flash-image` | `gemini-3.1-flash-image` | Consistent. Forwarded to the Designer only when set |
| Compaction summarizer | — | `GEMINI_MODEL` | K2 closed |
| `GOOGLE_CLOUD_LOCATION` | `global` | `global` | Model endpoint only (§3.5) |

**Dependency sets** (four, by design): the root `pyproject.toml` (CLI + local dev; `vertexai` arrives transitively via ADK's `google-cloud-aiplatform`); one `pyproject.toml` per specialist (installed with `uv sync --no-install-project` in the container); the Director's `pyproject.toml`; and the `requirements=` list inside `deploy_orchestrator.py`, which is what Agent Engine actually installs. A version bump must touch all four. The Dockerfiles copy `uv` from `ghcr.io/astral-sh/uv:latest` (unpinned).

* * *

## 7. Constraints, Assumptions & Open Items

### 7.1 Constraints

1.  **No specialist logic in the orchestrator**: every specialist is reached only over A2A [1][3].
2.  **Exactly one user-facing agent**: the Creative Director.
3.  **No human in the loop during a normal run**. The only exception is the hard-failure stop in §5.2.
4.  **The image model is a tool, not an agent**: it is called inside `generate_image` because it cannot call tools [1].
5.  **`gcs_uri` is the image contract** between Designer, Critic, Director, and PM; never raw bytes.
6.  **The Critic's verdict format is fixed** (§3.2); any prompt or model change must preserve it exactly.
7.  **Bounded revision**: until APPROVED, at most 2 rounds per campaign, each followed by a Critic re-review; enforced in code (D5, §3.3).
8.  **Notion is optional and non-fatal**: the text timeline is always produced.
9.  **Nothing important is hardcoded**: text model, image model, region, and bucket come from the environment [1].
10.  **Two locations**: `GOOGLE_CLOUD_LOCATION=global` for models; `CLOUD_RUN_REGION` is a real region for Cloud Run and Agent Engine.
11.  **Sequential deploys**: specialists deploy one at a time because Cloud Build polling is rate-limited [2].
12.  **Hands-on verification at every milestone**: there is no scaffolded automated suite [1]; `tests/` covers the CLI.
13.  **No secrets in the repository**: `.env` is git-ignored; Notion credentials go to Secret Manager at deploy time.

**Assumptions**: the ~$300 GCP trial credit covers development and demo runs; the account can use the image model on the global endpoint; `notion-mcp-server` is on the PM container's `PATH` (it is installed by the Dockerfile); the project's default compute SA is the runtime identity for the Cloud Run services; the Notion integration is shared with both databases, and the data source names in `config.yaml` match the databases' names.

### 7.2 Known Starter Issues

Defects or inconsistencies found in the starter. These are not design choices, so they are not D-items; each has a recommended fix and the milestone where it should be fixed.

| # | Issue | Impact | Recommended fix | When |
| --- | --- | --- | --- | --- |
| K1 | `teardown_gcp.sh` reads `GCP_PROJECT_ID`/`PROJECT_ID` and `GCP_REGION`/`LOCATION`, but the canonical `.env` uses `GOOGLE_CLOUD_PROJECT` and `CLOUD_RUN_REGION`. Its embedded Python reads the same legacy names | With the canonical `.env`, the script prompts for the project, falls back to region `us-central1`, and the Agent Engine delete runs with an empty project and fails (it is wrapped as a warning) | Resolve `GOOGLE_CLOUD_PROJECT` / `CLOUD_RUN_REGION` first, keeping the legacy names as fallbacks, in both the shell and the heredoc. Also delete `$GCS_IMAGES_BUCKET` rather than the hardcoded `${PROJECT_ID}-campaign-images` | **Done (M2)**: canonical names first, legacy fallbacks, `$GCS_IMAGES_BUCKET`, export bridge with `--keep-set`, `--dry-run` |
| K2 | Compaction summarizer hint hardcodes `gemini-2.5-flash`; all code fallbacks are `gemini-2.5-flash` while `.env.example` uses `gemini-3-flash-preview` | A hardcoded model name (a rubric deduction [3]); behavior differs between environments with and without `.env` | Use `GEMINI_MODEL` for the summarizer; no fallback anywhere | **Done (M6)**: `m6-director` D2, D3; an unset model stops every agent and deploy script with a hint naming `gemini.model` |
| K3 | `SKILL.md` says "3-5 caption variations"; the Copywriter instruction says exactly 3 | The model may follow the skill and return 4–5 captions, which breaks the one-image-per-caption mapping | Edit `SKILL.md` to "exactly 3" | **Done (M2)**: `SKILL.md` says "exactly 3"; pinned by `tests/test_copywriter.py` |
| K4 | `review_image`'s model call has no retry options | A transient 429 during review becomes a tool error | Add `http_options` with retry (3 / 2× / 5s) and a 120s timeout | **Done (M4)**: m4-critic D12 |
| K12 | `review_image` is a sync `FunctionTool`; without `RunConfig.tool_thread_pool_config` (neither `to_a2a` nor `adk web` sets it) ADK 1.31.1 runs it directly on the event loop | Three reviews run one after another and block the A2A server while they wait | `async def` with `client.aio` | **Done (M4)**: m4-critic D12 |
| K13 | Suspected: a pydantic tool result might reach the model as a repr string | — | **Not a defect** (verified during the M4 explore: ADK serialises it as nested JSON under `result`). The tool returns a flat dict anyway, for testing | **Closed (M4)** |
| K14 | `review_image` falls back to `gemini-2.5-flash` when `GEMINI_MODEL` is unset (the K2 class) | None locally (`config.yaml` sets the model) | Recorded; fix with K2 | **Done (M6)**: `m6-director` D3; it returns an error result naming `gemini.model` and makes no model call |
| K5 | Agent Engine deploy forwards only 2 of the 4 OTEL flags (`…ENABLE_TELEMETRY`, `…GENAI_CAPTURE_MESSAGE_CONTENT`); Cloud Run services get none | Traces and logs are partial (§9.3) | Forward all four in `deploy_orchestrator.py`; decide per service whether to forward them to Cloud Run | **Applied (`m6-deploy` D3)**: all four `telemetry.*` flags go to Agent Engine, none to Cloud Run; verified on the first deploy (group 7) |
| K6 | Strategist and PM compute "today" once, at import time | Dates can be stale on a long-lived instance | Accept (min-instances 0), or use a callable instruction | **PM done (M5)**: a callable instruction (m5-project-manager D6). The Strategist still computes it at import (accepted, min-instances 0) |
| K15 | The 404 hint always blamed "a database ID passed as page_id"; a 404 also means the page is not shared with the integration | The model retried with the wrong fix | Name both causes; retry once, then stop and report | **Done (M5)**: D13 |
| K16 | Only 400 and 404 were handled; 401, 403, and 409 passed through raw | A bad token or missing access could loop | 401/403: stop and report in Notion Status; 409: retry once. Rate limits: 350 ms pacing and a 30-call cap instead of a 429 hint | **Done (M5)**: D12, D13 |
| K17 | Suspected: the callback might miss errors if the server wraps them differently | — | **Not a defect** (probed: 2.6.1 returns Notion's JSON in `content[0].text` with `isError: false`); tested against recorded responses | **Closed (M5)** |
| K18 | The deploy stored Notion secrets with two values (tasks ID optional); the agent needs all | A deployed PM could silently run text-only | All three or none, with a warning naming the missing ones | **Done (M5)**: D18 |
| K19 | The PM Dockerfile installs `notion-mcp-server` as root, then switches to `appuser` | The binary must be on `appuser`'s `PATH` | Check with a local container build | M6 |
| K20 | The starter logged both database IDs at INFO | IDs in logs | Log the data source names only | **Done (M5)**: D7 |
| K21 | `notion-mcp-server` 1.9.1 writes the raw request, including `Authorization: Bearer <token>` and the IDs, to stderr on every failed call; ADK forwards it to the agent's stderr | The token in logs | Pin 2.6.1 (no leak observed) and pass stderr through a redacting pipe | **Done (M5)**: D8, D14 |
| K22 | Director STEP 5 said `IF ERROR: Report and STOP`, against §5.2's "PM failure: non-fatal" | A PM failure skipped the final presentation | Continue to FINAL with `Project Timeline: not available — <error>`, and offer a retry | **Done (M5)**: D16 (prompt; A2A wiring in M6) |
| K23 | `run_campaign.py` calls `load_dotenv()` only, but since D6 the project, region and engine ID live in `config.yaml` | It addresses `projects/None/…/reasoningEngines/None`; it also hardcodes `user_id="workshop-user"` | Load settings with `load_settings()`, fail fast without `agent_engine.id`, use `CFOUNDRY_USER_ID` | **Done (`m6-deploy` D6)**: the script calls `load_settings()`, uses `cli/_remote.py` (`connect`, `remote_turn`, shared with `cfoundry run`), takes an optional brief argument (default `ecoflow.md`), prints the session ID, and stops before any client with an error naming `agent_engine.id` |
| K24 | Nothing grants the Agent Engine identity (the Reasoning Engine service agent) permission to sign as `SIGNING_SERVICE_ACCOUNT` | Deployed image links come back unsigned and do not open | A scoped `roles/iam.serviceAccountTokenCreator` grant on the signing SA in the orchestrator deploy, removed by teardown | **Applied (`m6-deploy` D4)**: the orchestrator deploy grants the Reasoning Engine service agent the role on the signing SA only; verified by signed links on the first deploy (group 7) |
| K25 | Container builds are unlocked: each Dockerfile copied only `pyproject.toml`, so every build resolved the newest matching versions (even the Designer's `uv.lock` was never copied); the Director's Agent Engine requirements were a hand-written list of ranges | Deployed versions could differ from the tested ones | **Done (`m6-deploy` D2)**: `deploy/lock_agents.py` locks each agent to the root `uv.lock`; Dockerfiles copy the lock and use `uv sync --frozen` / `uv run --frozen`; `tests/test_locks.py` fails on drift or an undeclared Director import | M6 |
| K26 | §9.5 said the deploy writes the URLs and engine ID to `.env`; since D6 it writes `config.yaml` | Misleading docs | Fix the text | **Done (`m6-deploy` group 3)**: §9.5, §3.6, §2.5 and the layout say `config.yaml` |
| K7 | The prompt's verdict excerpt omits `NOT_REVIEWED` | A copy-only run could be misread as needing visual revision | Align the excerpt with §3.2 | **Fixed** 2026-11-28, with D5 |
| K8 | `deploy_all_specialists.py` docstring says "Supports parallel deployment" but deploys sequentially | Misleading only | Fix the docstring | **Done (`m6-deploy` group 3)**: the docstring says sequential; a test asserts no OpenTelemetry variable reaches Cloud Run (K5) |
| K9 | `to_a2a()` builds its runner with `InMemoryArtifactService`, so the Designer's artifact save keeps every image in Cloud Run memory (the starter comment said it was skipped there) | Memory grows with every image until the instance restarts | Save artifacts only outside A2A: `SAVE_ARTIFACTS = False` in `__main__` before `to_a2a`. A durable artifact trail (`GcsArtifactService`) belongs to F1/F4 | **Done (M3)**: m3-designer D11 |
| K10 | Image retries (5 attempts, 30s initial backoff, 180s timeout) can outlast Cloud Run's 300s request timeout, losing the images already made | A slow, quota-limited run fails the whole Designer call | Generate concurrently (async client) and give the Designer a 600s Cloud Run timeout, equal to the Director's A2A client timeout (`RemoteA2aAgent` httpx `DEFAULT_TIMEOUT = 600`) | **Done (M3)**: m3-designer D8, D12 |
| K11 | The Designer's instruction and aspect hints promise 1080x1080 / 1080x1350, but the model returns 1024×1024 and 928×1152 | The `Format:` line states a size the file doesn't have | Report the real size from the tool result; no pixel sizes in the hint | **Done (M3)**: m3-designer D2, D9 |

### 7.3 Open Design Items (summary)

| ID | Item | Decision / proposal | Status | Where |
| --- | --- | --- | --- | --- |
| D1 | Orchestrator retry | Director 6 attempts / 2× / 5s initial (PM stays 5 / 10s; other specialists 3 / 5s) | **Confirmed, applied** 2026-11-28 | §5.4 |
| D2 | Local port scheme | `CFOUNDRY_PORT_BASE` (default 8081) + pipeline position → 8081–8086; Strategist default 8082 → 8081; empty-safe URL rule; per-process `PORT`/`HOST=127.0.0.1`; `--local-specialists` forces local URLs | **Confirmed, applied** 2026-11-28 | §2.5, §8.4 |
| D3 | `cfoundry run` semantics | Default: deployed Agent Engine; `--local`: in-process Director; `--local-specialists`: force localhost specialists (needs `--local`); `--dry-run`: offline, no model or network calls; same-session follow-up replies; `--brief` or `--brief-file` | **Confirmed** 2026-11-28; **Applied** in M6 (`--local`: `m6-director`; default mode and `--dry-run`: `m6-deploy`) | §8.3 |
| D4 | Brief format | Free-form + recommended template (fixed opening line + 7 fields; optional image format, link, things to avoid); canonical sample `data/briefs/ecoflow.md` used by `run_campaign.py`; borderline demo brief in M6 | **Confirmed, applied** 2026-11-28 | §3.7 |
| D5 | Revision-loop bound | Until APPROVED with a Critic re-review after every round; at most 2 rounds per campaign; caption numbers and order kept stable, a title changes only on the Critic's request (amended 2026-12-04); cap enforced by `revision_guard.py`; latest versions to the PM with any unresolved verdict stated | **Confirmed, applied** 2026-11-28 | §3.3 |
| D6 | Settings vs. secrets | Non-secret settings in git-ignored `config.yaml` (template `config.example.yaml`); secrets only in `.env`; code keeps reading env vars, filled by `campaign_foundry.config` (shell > `.env` > `config.yaml`; unknown keys rejected) | **Confirmed** 2026-12-01 (groundwork applied: loader, templates, tests; migration of agents, CLI, deploy and teardown in M2) | §9.4 |

* * *

## 8. Project Layout

```
campaign-foundry/
├── agents/                         # one folder per agent (names fixed by the deploy scripts)
│   ├── brand_strategist/           # agent.py, retry.py, Dockerfile, pyproject.toml, __init__.py
│   ├── copywriter/                 # + skills/instagram-copywriting/{SKILL.md, references/, assets/}
│   ├── designer/                   # + image_gen_tool.py, uv.lock
│   ├── critic/                     # + image_review_tool.py
│   ├── project_manager/            # Dockerfile adds Node.js + notion-mcp-server
│   └── creative_director/          # agent.py, prompt.py, display_image_tool.py,
│                                   # get_image_links_tool.py, retry.py,
│                                   # revision_guard.py (D5) (no Dockerfile)
├── deploy/
│   ├── deploy_all_specialists.py   # 5 × Cloud Run, sequential, --only; writes agent_urls to config.yaml
│   ├── deploy_orchestrator.py      # Agent Engine deploy/test/cleanup; writes AGENT_ENGINE_ID
│   ├── env_utils.py                # .env loading, URL mapping, in-place .env updates
│   └── teardown_gcp.sh             # deletes services, engine, registry, buckets, secrets
├── src/campaign_foundry/
│   ├── __main__.py                 # python -m campaign_foundry
│   └── cli/                        # Typer app (stubs today)
│       ├── __init__.py             # root `cfoundry` app, three command families
│       ├── _common.py              # registry: Specialist, DeployTarget, AGENT_DIRS,
│       │                           # PIPELINE_ORDER, URL_ENV, local ports/URLs (D2)
│       ├── run.py                  # cfoundry run
│       ├── agent.py                # cfoundry agent <name>
│       └── infra.py                # card / deploy / teardown / status / config
├── tests/test_revision_guard.py    # D5 cap, temp-state reset, 429 handling, prompt/agent wiring
├── tests/test_cli.py               # CLI help, stub exit codes, registry ↔ agents/ and
│                                   # ↔ deploy/env_utils.py consistency, D2 ports/URL rule
├── data/briefs/                    # sample briefs (D4): ecoflow.md; borderline.md in M6
├── notebooks/                      # empty, reserved
├── run_campaign.py                 # Agent Engine session + stream_query (reads data/briefs/ecoflow.md)
├── .env.example                    # canonical env-var list (§9.4); no PORT/HOST (§8.4)
├── pyproject.toml, uv.lock, .python-version
└── README.md                       # living overview since M2; completed in M6
```

### 8.1 File Responsibilities

| File | Responsibility | Milestone |
| --- | --- | --- |
| `.env` (from `.env.example`) | Project, regions, bucket, models | M1 |
| `brand_strategist/agent.py` | Research instruction + `google_search` | M2 |
| `copywriter/agent.py`, `skills/…/SKILL.md` | Skill loading via `SkillToolset`; K3 fix | Done (M2) |
| `designer/image_gen_tool.py`, `designer/agent.py` | Image generation (async, `ImageConfig`), GCS upload, placeholder backend; instruction rewrite; K9–K11 | Done (M3) |
| `critic/image_review_tool.py`, `critic/agent.py` | Multimodal review (async, retries, hard image rules, two-key placeholder skip); instruction revision; verdict parser and caption checker in `src/campaign_foundry/`; K4, K12 | Done (M4) |
| `project_manager/agent.py` | PM instruction, Notion branching, MCP toolset | M5 |
| `creative_director/agent.py`, `get_image_links_tool.py` | Remote tools from the `SPECIALISTS` table, `App` + compaction; K2; link lifetime | Done (M6, `m6-director`) |
| `creative_director/retry.py` | Director retry: 6 attempts (D1, applied) | Done |
| `creative_director/prompt.py` | Orchestration contract; D5 + K7 edits applied; D5 rules 1 and 4 amended in M2 | Done (revision workflow) |
| `creative_director/revision_guard.py` | Code cap on revision rounds (D5) | Done |
| `deploy/*.py`, `teardown_gcp.sh` | Deploy, write-back, teardown; K1, K5 | M6 (D6 settings loading, `config.yaml` write-back, and K1 done in M2) |
| `src/campaign_foundry/cli/_common.py` | Agent registry, local ports, URL resolution (D2, applied) | Done |
| `src/campaign_foundry/cli/*` | `cfoundry` implementation over the deploy scripts and registry | Done: `dev`, `run --local` (`m6-director`); `run`, `--dry-run` (`m6-deploy`); everything else (`m6-cli`) |
| `src/campaign_foundry/model_check.py`, `agents/*/model_check.py` | The required text model (K2/K14); byte-identical copies | Done (M6) |
| `data/briefs/*.md` | Sample briefs following the D4 template; borderline demo brief | ecoflow done; borderline first draft done (`m6-director` 7.1), tuned in 8.5 |
| `README.md` | Overview, status, quick start, brief template (D4), documentation map; M6 adds deployed runs, verification, teardown, demo | Living since M2 (2026-12-04); completed in M6 |

### 8.2 CLI (`cfoundry`)

The Typer app is installed as `cfoundry` and `campaign-foundry`, and also runs as `python -m campaign_foundry`. Every command works (M6: `dev` and `run --local` in `m6-director`; `run` and `run --dry-run` in `m6-deploy`; the rest in `m6-cli`, live-checked 2026-12-09). Exit codes: 0 success, 1 runtime failure, 2 usage or configuration error, 130 Ctrl-C; `agent critic` adds 3 (not approved). No command prints a Notion secret. Tests: `tests/test_cli*.py`; `tests/test_cli.py` also checks that the registry matches `agents/`. The user guide is [`cfoundry-cli.md`](../how-to-guide/cfoundry-cli.md).

| Command | Purpose | Signature |
| --- | --- | --- |
| `cfoundry run` | Full pipeline via the Creative Director (§8.3) | `--brief/-b TEXT` or `--brief-file/-f PATH` (`-` = stdin), exactly one; `--local`; `--local-specialists` (needs `--local`); `--dry-run` |
| `cfoundry dev up` / `dev down` | Start / stop the five specialists as local background A2A services (`m6-director` D5): `127.0.0.1` on their D2 ports, logs and PIDs in `.cfoundry/dev/` (git-ignored); `down` stops recorded PIDs only, after checking each one still runs its script | `--only a,b`; `up`: `--image-backend` (the started specialists' image backend, over `config.yaml`; `m6-cli` D24) |
| `cfoundry agent strategist` / `copy` / `design` / `critic` / `pm` | One specialist in-process (`InMemoryRunner`), sent the Director's request shape built from upstream runners' saved stdout (`m6-cli` D2); reply on stdout, checker warnings on stderr | all: `--brief/-b` or `--brief-file/-f` (`-` = stdin), `--verbose`; `strategist`: `--query/-q`; `copy`: `--research/-r`; `design`: `--captions/-c`, `--research/-r`, `--download DIR`, `--image-backend`; `critic`: `--captions`, `--design/-d`, `--research` (exit 0 / 3 / 1); `pm`: `--captions`, `--design`, `--verdict/-v`, `--no-notion`, `--plan/-p` (exit 0 when the plan passes the checks) |
| `cfoundry agent director` | Inspect the orchestrator: model, registered remote tools and URLs, unset URL variables; no model or network call | — |
| `cfoundry card <specialist>` | Fetch a card (configured URL, else local port); up = HTTP 200 + the expected agent name | specialist only (`director` → exit 2) |
| `cfoundry deploy` | Imports the deploy scripts' `main(argv)`: specialists, then the URLs reloaded, then the Director; a specialist failure skips the Director | `--agents/-a` (repeatable: `all`, `director`, or a specialist); `--new` (needs `director` or `all`) |
| `cfoundry teardown` | Runs `deploy/teardown_gcp.sh` (its exit codes) | `--dry-run`, `--include-bucket`, `--yes/-y` |
| `cfoundry status` | The five cards (in parallel) and, when `agent_engine.id` is set, the engine; a table; exit 1 if anything checked is down (no engine = `not configured`, not down) | — |
| `cfoundry config` | Each setting's value and source (`shell`, `.env`, `config.yaml`, `default`, `unset`); secrets only as `set` / `not set` | — |
| `cfoundry setup signing` | One-time local signing setup ([AC]): token-creator grant on the signing SA only, `config.yaml` write, test signing | `--check` (report only) |

### 8.3 `cfoundry run` Semantics (D3)

> **Confirmed (D3, 2026-11-28)**: the modes and rules below. Rationale: the default mirrors the course's `run_campaign.py` path; `--local` gives a fast inner loop before (or without redeploying) the orchestrator; `--dry-run` is a free pre-flight check before a demo; same-session follow-up keeps the Director's clarifying-question and hard-failure behaviors usable from a CLI. **Applied**: the options and their validation; `--local` and `--local --local-specialists` execute (`m6-director` D6, rules 3–5, 7, 9; Ctrl-C exits 130). The default mode and `--dry-run` execute since `m6-deploy` (D6, D7): the default mode uses the same session loop, user ID and exit codes against the Director on Agent Engine (`cli/_remote.py`), and Ctrl-C there warns that the run may continue on Agent Engine (and keep spending); `--dry-run` checks the settings offline (never imports the Director, opens no socket), lists the five tools with their resolved URLs and the pipeline with the 2-round cap, and exits 1 if any check fails. In both modes, stdout carries only `session: <id>`, the Director's text, and one `→ tool` / `← tool` line per specialist call; the Director's `LoggingPlugin` output goes to stderr.

**Modes**

| Command | Director runs | Specialists called | Use |
| --- | --- | --- | --- |
| `cfoundry run -b …` (default) | Deployed, on Agent Engine (`AGENT_ENGINE_ID` in `CLOUD_RUN_REGION`, as in `run_campaign.py`) | Whatever URLs were set **at deploy time** | Demo, real runs |
| `cfoundry run --local -b …` | In-process: `root_app` with an ADK `Runner` | URL rule (§2.5): set `*_AGENT_URL` wins, else localhost | Iterate on the Director's prompt against deployed specialists |
| `cfoundry run --local --local-specialists -b …` | In-process | Localhost ports only (`prefer_local=True`) | Fully local development |
| any of the above `+ --dry-run` | Not run | Not called | Free pre-flight check |

**Rules**

1.  **Brief input**: exactly one of `--brief/-b TEXT` or `--brief-file/-f PATH`; `-` reads stdin, so the multi-line D4 template (§3.7) works (`cfoundry run -f data/briefs/ecoflow.md`, or a heredoc). An empty brief is a usage error.
2.  **`--local-specialists` requires `--local`**: the deployed Director's specialist URLs are fixed when it is deployed, so the flag cannot affect a deployed run; passing it alone is a usage error (exit 2).
3.  **In-process wiring**: for `--local`, the CLI resolves the five specialist URLs with `resolve_agent_url()` and sets them in the process environment **before** importing `creative_director.agent`, because `create_creative_director()` reads them at import time (§5.1). The Director itself never falls back to localhost (§2.5).
4.  **Streaming**: text events are printed as they arrive. The session ID is printed at the start of every run so a session can be found in traces and logs.
5.  **Same-session follow-up**: the Director may end a turn with a question: a clarifying question on an ambiguous brief (§3.7), or retry / adjust / skip after a hard failure (§5.2). When the stream ends and stdin is a terminal, the CLI prompts `reply (blank to quit) >` and sends the reply in the **same session**, repeating until the user enters a blank line. The same loop serves post-delivery revision requests (§1, agent reusability). When stdin is not a terminal (scripts, CI, `--brief-file -`), the CLI prints the session ID and exits after the first turn.
6.  **`--dry-run` is fully offline**: no model calls and no network calls. It checks configuration (required env vars, `CLOUD_RUN_REGION` ≠ `global`, URL format and no card path in `*_AGENT_URL`, bucket name, `AGENT_ENGINE_ID` for the default mode, a valid `CFOUNDRY_PORT_BASE`), reports which remote tools would be registered and the URL each resolves to, and prints the planned pipeline walk including the revision rule (D5). Reachability checks (card fetches, engine lookup) belong to `cfoundry status`; fetching cards would also wake scaled-to-zero Cloud Run services. In the default mode the report is labelled as coming from the local `.env`, since the deployed Director's URLs were fixed at deploy time and may differ.
7.  **Errors and exit codes**: 0 on a completed run; 1 if the stream or the run fails; 2 for usage errors. A missing `AGENT_ENGINE_ID` in the default mode fails fast with a hint: run `cfoundry deploy --agents director` or use `--local`.
8.  **Ctrl-C** stops the client. A run already executing on Agent Engine may continue server-side (and keep spending) until it finishes; the CLI prints a one-line warning saying so.
9.  **User ID**: taken from `CFOUNDRY_USER_ID` (default `cfoundry-user`), replacing `run_campaign.py`'s hardcoded `workshop-user`.

### 8.4 Local Development Ports & URLs (D2)

The port and URL rules are in §2.5. These rules govern how agents are started locally; the CLI (`cfoundry agent`, `card`, `status`, `run --local`) follows them, and so should anyone starting an agent by hand.

1.  **`PORT` is set per process, never in `.env`.** Every agent calls `load_dotenv()` and finds the same root `.env`, so a `PORT` (or `PUBLIC_PORT`) there would make all five specialists try to bind one port. `load_dotenv()` does not override variables that are already set, so a per-process value always wins. `tests/test_cli.py` fails if `.env.example` ever sets `PORT`, `HOST`, `PUBLIC_PORT`, or `PUBLIC_HOST`.
2.  **`HOST=127.0.0.1` locally.** The code default is `0.0.0.0` (correct inside a container), which on a laptop exposes five unauthenticated agents to the local network, each spending GCP credit. `PUBLIC_HOST` already defaults to `localhost` and `PUBLIC_PORT` to `PORT`, so the agent card is correct with no extra settings.
3.  **The Director's `adk web` needs `--port`.** Its default is 8000; run `uv run adk web agents --port <base+5>` (8086 by default).
4.  **Local URLs after a deploy need `--local-specialists`.** Once `deploy_all_specialists.py` has written Cloud Run URLs into `config.yaml`, only `prefer_local` (`cfoundry run --local --local-specialists`) reaches the local agents (§2.5).
5.  **Running a specialist image locally** (optional) needs extra care: the container listens on 8080 and `PUBLIC_PORT` defaults to that, so with `docker run -p 8082:8080` also pass `-e PUBLIC_PORT=8082`, or the card advertises the wrong port. A Director in a *different* container cannot reach the specialists at `localhost`.

Example, default base:

```bash
PORT=8081 HOST=127.0.0.1 uv run python agents/brand_strategist/agent.py
PORT=8082 HOST=127.0.0.1 uv run python agents/copywriter/agent.py
# … designer 8083, critic 8084, project_manager 8085
uv run adk web agents --port 8086
```

> **Note**: the installed `a2a-sdk` now names `/.well-known/agent-card.json` as the canonical card path and keeps `/.well-known/agent.json` (used by the starter and §2.6) as the previous path. It works today; revisit if an SDK upgrade drops the old path.

* * *

## 9. Reliability & Productionization

Distributed calls fail in messy ways: a quota is hit, a model times out, a service is briefly unreachable [1]. The layers below make sure one transient fault does not sink a campaign run. They are part of the core build (rubric criteria 6 and 7 [3]), not a later phase.

### 9.1 Retries, Backoff & Timeouts

The `google-genai` SDK does **not** retry by default. On pay-as-you-go, Vertex AI uses **Dynamic Shared Quota (DSQ)**, so 429s fire whenever the shared pool is busy, even well under any per-project limit. DSQ 429s are the main real-world trigger for every row below [5].

| Layer | Where | Attempts | Backoff | Timeout | Retries on |
| --- | --- | --- | --- | --- | --- |
| Specialist model calls (Strategist, Copywriter, Designer, Critic) | `agents/<name>/retry.py` | 3 | 2×, 5s initial | 120s | 429, 500, 503, 504 |
| PM model calls | `project_manager/retry.py` | 5 | 2×, 10s initial | 120s | same |
| Image generation | `image_gen_tool.py` (async; images in one step run concurrently, no cap) | 5 | 2×, **30s** initial (DSQ for images recovers slowly) | 180s | same |
| Critic image review | `image_review_tool.py` (async; reviews in one step run concurrently) | 3 (K4, m4-critic D12) | 2×, 5s | 120s | same |
| Director model calls | `creative_director/retry.py` | **6** (D1) | 2×, 5s initial | 120s (`agent.py`) | same |
| Director → specialist (A2A) | `prompt.py` | +1 prompt-level retry on 429 / `RESOURCE_EXHAUSTED` | — | — | tool output text |
| Revision loop (D5) | `prompt.py` + `revision_guard.py` | ≤ 2 rounds per campaign; ≤ 3 completed calls (6 attempts) each for Copywriter / Designer / Critic per user message | — | — | rate-limited calls not counted |
| Notion MCP session | `StdioConnectionParams` | — | — | 30s | — |
| Cloud Run request | deploy flag (`SERVICE_TIMEOUTS`) | — | — | 300s; **Designer 600s** (K10) | — |
| Director → specialist A2A HTTP | `RemoteA2aAgent` httpx client | — | — | 600s | — |
| Signed image links | `get_image_links` | — | — | valid `image_links.expiry_hours` (default 24 h, 1–168) | — |

> **Layering**: an HTTP-level retry happens inside one specialist call and is invisible to the Director. Only after a specialist exhausts its own attempts does the Director see an error, and then it retries the whole A2A call once (§5.2). The Director's larger attempt budget protects its own model calls, which carry the most context.

### 9.2 Tool-Error Recovery (`handle_notion_error`)

The pattern the spec asks for: turn confusing tool errors into actionable hints [1]. It is the second of the PM's `after_tool_callback`s (m5-project-manager D13):

1.  Ignore any tool whose name does not start with `API-` (only Notion MCP tools).
2.  Parse the first text content block as JSON. Notion MCP server 2.6.1 returns Notion's error JSON there with `isError: false` (K17, probed). Return `None` (leave the response as it is) on success or unparseable text.
3.  Map the status to a hint:
    *   **400**: re-read the columns with `API-retrieve-a-data-source`, fix or drop the named property, and retry once.
    *   **404**: either the ID is wrong (use only IDs from tool results) or the page is not shared with the integration; retry once, then stop and say so in Notion Status (K15).
    *   **401**: the token is invalid; stop all Notion calls and report it (K16).
    *   **403**: the integration lacks access; stop and report it (K16).
    *   **409**: retry once.
4.  Return `Notion <status> (<code>) on <tool>: <message>` followed by the hint.

Rate limits are handled before the call, not after: the write guard spaces calls 350 ms apart and refuses the 31st call in a request (D12). Together with the instruction's rules (no people properties, IDs only from tool results, "continue regardless") and the guard's `Blocked: … Do not retry this call.`, a Notion fault can degrade the sync but never the text plan. The same callback shape can be reused for any future tool with misleading errors.

### 9.3 Observability

| Signal | Mechanism | Scope |
| --- | --- | --- |
| Agent Engine traces | `AdkApp(app=root_app, enable_tracing=True)` + `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true` | Director runs (Cloud Trace) |
| GenAI message content in spans | `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true` | Director (forwarded by deploy) |
| Python logging → OTEL | `OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED=true` | `.env.example` only; not forwarded (K5) |
| ADK message content in spans | `ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS=true` | `.env.example` only; not forwarded (K5) |
| Agent lifecycle logs | ADK `LoggingPlugin` on the Director's `App` | Director |
| Application logs | `logging.getLogger("ai_creative_studio.<agent>")` | Every agent → Cloud Logging (stdout on Cloud Run) |

Keep the starter's level for the core build: one Director trace per run plus per-service logs is enough to trace a run and prove the revision loop fired (an M6 requirement [2]). Per-run cost accounting, cross-service trace propagation over A2A, and dashboards are Future Enhancement F1.

> **Privacy note**: the two "capture message content" flags put full prompts, including the brief, into trace spans. The Designer also stores the first 500 characters of each image prompt in the image object's metadata (private bucket). That is fine for a capstone. A real client deployment would make them opt-in.

### 9.4 Secrets & Configuration

| Category | Where it lives | Examples |
| --- | --- | --- |
| Committed | Git | `.env.example` (names + placeholders), `pyproject.toml`, `uv.lock`, Dockerfiles, deploy scripts |
| Git-ignored | Local only (`.gitignore`: `.env`, `.env.*`, except `!.env.example`) | `.env` with real project values and the write-back URLs/IDs |
| Secret Manager | Created by `deploy_all_specialists.py`, mounted with `--set-secrets` | `notion-token`, `notion-project-db-id`, `notion-tasks-db-id` → PM env vars |
| Runtime-injected | Deploy scripts / Dockerfiles | `PORT=8080`, `HOST=0.0.0.0`, `PUBLIC_HOST`, `PUBLIC_PORT=443`, `PROTOCOL=https`, `SIGNING_SERVICE_ACCOUNT` (Agent Engine) |
| Per-process (local dev) | Command line / `cfoundry` | `PORT=<base+n>`, `HOST=127.0.0.1`; never in `.env` (§8.4) |

> **D6 — confirmed 2026-12-01**: split settings from secrets. The table above and the variable table below describe the starter, where `.env` holds everything.
>
> *   **Settings**: non-secret values (project, region, bucket, models, telemetry, agent URLs, engine IDs, port base) go in **`config.yaml`**. It is git-ignored; its template `config.example.yaml` is committed.
> *   **Secrets**: only the three `NOTION_*` values go in **`.env`**. Deployed, they come from Secret Manager. The template `.env.example` sets only those three; since M6 (D26) it also lists every setting's variable, commented out with its `config.yaml` key, so it names every variable the code reads (`tests/test_config.py` keeps the list in step with `KEY_TO_ENV`).
> *   **Runtime contract unchanged**: all code keeps reading the environment variables below, because google-genai, ADK, OpenTelemetry, Cloud Run, and Agent Engine all use them. `src/campaign_foundry/config.py` maps each dotted YAML key to its variable (`KEY_TO_ENV`). Precedence is shell / deploy-injected > `.env` > `config.yaml`. Empty values mean "not set" (consistent with the D2 empty-safe rule). Unknown keys are rejected, so a typo, a secret, or a `PORT`/`HOST` cannot land in `config.yaml`. Missing files are a no-op, so containers are unaffected.
> *   **Shell bridge**: `eval "$(uv run python -m campaign_foundry.config --export)"` exports `config.yaml` values (never `.env`). Since M2 the agents and `cfoundry` call the loader themselves, so this is optional and only matters for other shell tools. Plain `--export` exports every value, so re-running it after editing `config.yaml` refreshes the shell. `--export --keep-set` skips variables already set (non-empty), so the shell keeps winning; only `teardown_gcp.sh` uses it.
> *   **Done in M1 (2026-12-01)**:
>     *   the loader and `config.example.yaml`;
>     *   `config.yaml` git-ignored;
>     *   `.env.example` trimmed to secrets;
>     *   `tests/test_config.py` (offline);
>     *   `tests/test_models.py`: live model checks marked `live` and excluded by default; run with `uv run pytest -m live`.
> *   **Done in M2 (2026-12-04, change `m2-brand-strategist`)**:
>     *   agents and `cfoundry` call `load_settings()` instead of `load_dotenv()`. Specialist containers do not ship the `campaign_foundry` package, so the call tolerates its absence (falls back to `load_dotenv()`); they get env vars from the deploy anyway. Tests isolate themselves from the developer's files (`tests/conftest.py`);
>     *   `deploy/env_utils.py`, `deploy_all_specialists.py`, and `deploy_orchestrator.py` read settings through the loader and write URLs / engine IDs back to `config.yaml` with comments preserved (`update_config_file()`, targeted line replacement);
>     *   `teardown_gcp.sh` reads values via the export bridge (`--export --keep-set`), together with K1.
> *   **Rationale**: one obvious home for each kind of value; `.env` holds nothing worth leaking beyond real secrets; typos are caught early.
> *   **Cost**: one indirection (YAML key ↔ env var name), and the M2 migration above. Until it is done, deploy scripts still expect the values in the environment.

**Never commit**: `.env`, `config.yaml`, API keys, service-account key files, the Notion token or database IDs in plain text, or any hardcoded credential [1]. No service-account key file is needed anywhere: local runs use ADC (`gcloud auth application-default login`) and cloud runs use the attached identities.

**Environment variables** (from `.env.example`):

| Variable | Required | Purpose | Set by |
| --- | --- | --- | --- |
| `GOOGLE_CLOUD_PROJECT` | yes | Project ID | you |
| `GOOGLE_CLOUD_PROJECT_NUMBER` | recommended | Signing-SA email for Agent Engine (otherwise looked up with `gcloud`) | you |
| `GOOGLE_CLOUD_LOCATION` | yes | Model endpoint: `global` | you |
| `CLOUD_RUN_REGION` | yes | Real region for Cloud Run + Agent Engine (e.g. `us-central1`) | you |
| `GCS_IMAGES_BUCKET` | yes | Image bucket (convention: `<project>-campaign-images`; **create it in M1**, since the deploy does not) | you |
| `SIGNING_SERVICE_ACCOUNT` | local only | SA for signed URLs with user ADC | you (local) / deploy (Agent Engine) |
| `GOOGLE_GENAI_USE_VERTEXAI` | yes | `1`: route `google-genai` to Vertex | you |
| `GEMINI_MODEL` | yes | Text model | you |
| `GEMINI_IMAGE_MODEL` | yes | Image model | you |
| `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY` and three more OTEL flags | optional | Tracing (§9.3) | you |
| `STRATEGIST_`, `COPYWRITER_`, `DESIGNER_`, `CRITIC_`, `PM_AGENT_URL` | after deploy | Specialist base URLs (no card path) for the Director; empty → `cfoundry` uses local ports (§2.5) | `deploy_all_specialists.py` |
| `CFOUNDRY_PORT_BASE` | optional | First local port (default 8081); moves all six local ports (§2.5) | you |
| `CFOUNDRY_USER_ID` | optional | User ID for `cfoundry run` sessions (default `cfoundry-user`; §8.3) | you |
| `AGENT_ENGINE_ID`, `AGENT_ENGINE_RESOURCE_NAME` | after deploy | Engine lookup for runs and teardown | `deploy_orchestrator.py` |
| `NOTION_TOKEN`, `NOTION_PROJECT_DATABASE_ID`, `NOTION_TASKS_DATABASE_ID` | optional (all three or none) | PM Notion sync | you → Secret Manager at deploy |
| `NOTION_PROJECTS_DATA_SOURCE`, `NOTION_TASKS_DATA_SOURCE` (`notion.*` in `config.yaml`) | optional (with the three secrets) | The databases' names; the PM finds them by name (M5) | you → `--set-env-vars` for `project-manager` at deploy |

### 9.5 Deployment & Teardown

![Deployment topology](images/06-deployment.png)

**Prerequisites (M1)**: billing on; APIs enabled (Vertex AI, Cloud Run, Cloud Storage, Secret Manager, Artifact Registry, Cloud Resource Manager: Agent Engine's telemetry setup looks the project up at start, `m6-deploy` D19; Telemetry and Cloud Trace for traces); ADC configured; image bucket created.

**Locks (K25, `m6-deploy` D2)**: every agent folder carries a `uv.lock` pinned to the root `uv.lock`'s versions; the containers and the Director's Agent Engine requirements install exactly those. Rerun `uv run python deploy/lock_agents.py` after changing any dependency (root or agent); `tests/test_locks.py` fails until you do.

**Specialists**: `uv run python deploy/deploy_all_specialists.py [--only a,b]` (`m6-deploy` D4, D5). `--only` takes CLI, folder or tool names (the `cfoundry dev up` aliases, e.g. `critic`, `design`, `designer`); an unknown name stops before any `gcloud` call.

1.  Pre-creates the Artifact Registry repo `cloud-run-source-deploy` in `CLOUD_RUN_REGION`, then grants the Vertex AI service agent (`service-<number>@gcp-sa-aiplatform.iam.gserviceaccount.com`) `roles/storage.objectViewer` on the images bucket only, so the deployed Critic's image review can read the `gs://` images. It runs on every deploy, including `--only`; a failed grant stops the deploy.
2.  Deploys the selected services (all five by default) **sequentially** with `gcloud run deploy <name> --source=. --port=8080 --allow-unauthenticated --memory=1Gi --cpu=1 --timeout=300 --min-instances=0 --max-instances=10`; the Designer gets `--timeout=600` (`SERVICE_TIMEOUTS`, K10). Every service gets `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_LOCATION`, and `GEMINI_MODEL`; the Designer and Critic also get `GCS_IMAGES_BUCKET`; the Designer gets `GEMINI_IMAGE_MODEL`. `IMAGE_BACKEND` is never passed, so deployed services always generate real images.
3.  For the PM: stores the Notion secrets, grants the default compute SA `roles/secretmanager.secretAccessor`, and mounts them with `--set-secrets`.
4.  After each deploy: reads the service URL and updates it with `PUBLIC_HOST=<host>`, `PUBLIC_PORT=443`, `PROTOCOL=https` so the agent card advertises its public HTTPS address.
5.  For the Designer: grants its SA `roles/storage.objectCreator` on the bucket.
6.  Writes the deployed services' URLs into `config.yaml` (`agent_urls`) in place, comments kept; with `--only` only those URLs change. Failed services are listed; re-running is safe.

**Orchestrator**: `uv run python deploy/deploy_orchestrator.py --action deploy [--new] [--auto-deploy-specialists]` (`m6-deploy` D1–D4). With `agent_engine.id` set it **updates that engine in place** (`agent_engines.update`, the ID is kept); with it empty, or with `--new`, it creates one and writes `agent_engine.id` and `resource_name` into `config.yaml`. If the configured engine no longer exists it stops and says to rerun with `--new`. Before updating (or creating, when the service agent already exists) it grants the Reasoning Engine service agent (`service-<number>@gcp-sa-aiplatform-re.iam.gserviceaccount.com`) `roles/iam.serviceAccountTokenCreator` on the signing SA only (K24), so deployed links are signed. In a project that has never had an Agent Engine, that service agent only appears with the first engine, so the first create makes the grant right after the engine exists (`m6-deploy` owner D12). It wraps `root_app` in `AdkApp(enable_tracing=True)`, sends the Director's locked dependency set (exported from `agents/creative_director/uv.lock`, K25) with `extra_packages=["creative_director"]`, and passes the five URLs, `GEMINI_MODEL`, `GOOGLE_CLOUD_LOCATION`, `IMAGE_LINK_EXPIRY_HOURS` (checked 1–168 at deploy time), `SIGNING_SERVICE_ACCOUNT` (`signing_service_account`, else the default compute SA), and all four OTEL flags (K5). `--action test` streams `data/briefs/ecoflow.md`; `--action cleanup` deletes the engine after a typed confirmation.

> **Capstone scope**: `--allow-unauthenticated` makes the agent cards publicly reachable, which A2A discovery and the A2A Inspector need. Replacing it with authenticated A2A is Future Enhancement F5.

**Run**: `uv run run_campaign.py` (or `cfoundry run`, D3).

**Teardown**: `bash deploy/teardown_gcp.sh [--include-bucket]` (typed `yes`) first removes the two deploy grants (the token-creator binding on the signing SA and the viewer binding on the images bucket; one already gone is reported as "Not found (already removed)" and skipped), then deletes the five services, the Agent Engine, the Artifact Registry repo, the staging and run-sources buckets, and the three Notion secrets. The **images bucket is kept by default**, with its images (`m6-deploy` D8); `--include-bucket` deletes it too. The summary says "kept" or "deleted". `--dry-run` prints all of this, including the bindings under "IAM bindings (would remove)", without deleting or asking (K1 fixed in M2). The binding members need the project number: from `gcp.project_number` if set, else `gcloud` in a real run.

**Common failure modes** [2]:

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Deploy stalls on Cloud Build polling | Cloud Build rate limit (60 req/min/user) | Wait a minute and re-run (sequential by design) |
| Deploy fails on region | `CLOUD_RUN_REGION=global` | Use a real region |
| Image generation fails or returns no bytes | Model not available at `GOOGLE_CLOUD_LOCATION`; bucket missing or not writable | Use `global`; create the bucket; check the objectCreator grant |
| Director gets 403 or cannot reach a specialist | Missing `--allow-unauthenticated`, empty or malformed `*_AGENT_URL`, or no `PUBLIC_*` config | Check `.env` URLs (no trailing slash) and run `cfoundry card <name>` |
| `run_campaign.py` cannot find the engine | `AGENT_ENGINE_ID` empty | Deploy the orchestrator first |
| PM never uses Notion | One of the five Notion values missing (the log names it), or `notion-mcp-server` not on `PATH` | Set all five; check the PM image (K19) |
| Image links come back unsigned (`"signed": false`) or signing errors | No signing SA resolved, or the runtime identity lacks `iam.serviceAccounts.signBlob` on it | Locally: `cfoundry setup signing` (then `--check`). Deployed: the orchestrator deploy's grant ([Q]) |
| Teardown asks for the project ID or skips the engine | `gcp.project` empty in `config.yaml` (K1 is fixed) | Set `gcp.project`; check with `bash deploy/teardown_gcp.sh --dry-run` |
| The images are still there after teardown | The images bucket is kept by default (`m6-deploy` D8) | Rerun with `--include-bucket` to delete it and its images |
| Teardown prints "project number unknown — bindings NOT removed" | `gcloud projects describe` failed and `gcp.project_number` is empty | Set `gcp.project_number` and rerun (removal is idempotent) |

* * *

## 10. Development Sequence

The system is built **bottom-up**: each specialist works and is verified on its own before the orchestrator wires them together. The most common failure is wiring the orchestrator before the specialists work [2]. The capstone window is four weeks [4]; the milestone plan uses about 10 working days, leaving room for the demo, README, and enhancements.

| # | Milestone | Days | Key output | Self-check (abridged) [2] | Open items landing here |
| --- | --- | --- | --- | --- | --- |
| **M1** | Environment & Cloud Foundation | 1–2 | GCP project, `.env`, `adk web` running | Project and billing set; 5 APIs on; `uv sync` + `uv run adk web agents` work; real `CLOUD_RUN_REGION`; bucket exists; ADC resolves | D2, D4 done |
| **M2** | Brand Strategist & Copywriter | 2–4 | Research agent; Copywriter with the Skill | Four sections with current-year context; no copy from the Strategist; exactly 3 captions in 3 tones with hashtags + CTA; Skill loaded, not hardcoded; captions build on the research | **Done**: K3 and the Copywriter in `m2-copywriter` (D5 rules 1 and 4 amended); D6-M2 (agents, `cfoundry`, deploy write-back, teardown) and K1 in `m2-brand-strategist` |
| **M3** | Designer & Image Generation | 4–5 | Real images in GCS, `gcs_uri` returned | Files land in the bucket; URIs, not bytes; 1:1 and 4:5 visibly differ; one image per concept; quota errors retried | **Done** in `m3-designer` (2026-12-06): K9, K10, K11; Director STEP 3/4 edits; placeholder image backend for development (D18); same product look across images (D23) |
| **M4** | Critic & Quality Gate | 5–7 | Strict APPROVED / NEEDS_REVISION verdict | Exact format every time; `review_image` once per image, scores used as-is; weak sample → NEEDS_REVISION + priority fix; NOT_REVIEWED treated as approved; OVERALL uses the lowest score | **Done** in `m4-critic` (2026-12-07): K4, K12 (K13 closed, not a defect; K14 recorded); caption-numbered feedback (D5 rule 4); a caption with no image → NEEDS_REVISION, named by number (m3-designer D13); hard image rules with a score cap; `ph-` placeholders skipped only under the placeholder backend; Director STEP 4 and re-review edits; verdict parser |
| **M5** | Project Manager & MCP | 7–8 | Timeline + optional Notion sync | Full text timeline without Notion; project and tasks in Notion with it; forced error → recovery hint; no hardcoded Notion values; timeline reflects the approved work | **Done** in `m5-project-manager` (2026-12-08): K6 (PM), K15, K16, K18, K20, K21, K22 (K17 closed, not a defect; K19 for M6); Notion MCP server 2.6.1 with name-based discovery and a write guard; `plan.py` checker; sync-only retries; Director STEP 5 edits |
| **M6** | Orchestrator, A2A & Deployment | 8–10 | Deployed system, end-to-end run, README, demo | All 5 services deployed and URLs written; engine deployed and ID written; full campaign from a one-line brief; loop fires once and ends APPROVED; no logic duplicated; README, `.env.example`, demo; teardown works | **Done**. **`m6-director` applied (2026-12-08)**: Director wiring and compaction, K2/K14, link lifetime, `cfoundry dev up/down`, `cfoundry run --local`, borderline brief, local recorded runs. **`m6-deploy` applied (2026-12-09)**: locked builds (K25), update-in-place Director deploy with the scoped signing grant (K24, made right after a project's first engine, D12), the Critic's bucket read grant, `--only`, specialist INFO logging (D11), `.dockerignore` (D13), the deployed `cfoundry run` / `run_campaign.py` (K23) and offline `--dry-run`, teardown keeping the bucket; verified deployed: all 5 services and the engine deployed and written back, a campaign from a one-line brief (7.3 min, 1 revision round then APPROVED, signed links), the borderline brief (APPROVED first pass), the trace in Trace Explorer, teardown. **`m6-cli` applied (2026-12-09)**: the rest of `cfoundry`: `config` (value and source per setting, secrets masked), `card` and `status`, `deploy` and `teardown` over the deploy scripts (D21, D22), `setup signing`, and the in-process `agent` runners chained through saved output; the default compute service account for signing, with unsigned links plus a note naming `cfoundry setup signing` on any signing failure (D23); `--image-backend` on `cfoundry dev up` and `agent design` (D24); live-checked: `dev up` / `status` / `card`, the text-only runners on the EcoFlow brief (no Notion write under `--no-notion`), placeholder and one real-image Designer run, `setup signing --check`. The original M6 list (D3, K2, K5, the borderline brief, the D5 retitle path, the Critic's bucket-read grant, the review loop end to end, `--image-backend`) is done; D1, D5, K7 done; K1 done in M2 |

**Why this order** [2]: the Strategist's research feeds the Copywriter, whose captions define the Designer's concepts, whose images the Critic needs to review, and the PM plans only approved work. Each specialist is the test fixture for the next. The Director comes last because its prompt and tool registration are mechanical once every specialist's input and output shape is proven.

**Each milestone includes**: the starter TODOs, the self-check list, a `cfoundry agent <name>` path for standalone runs (built incrementally), and a short note of what was verified.

**Submission** [1][4]: a public GitHub repo with all six agents under `agents/`, deploy scripts under `deploy/`, a Dockerfile per specialist, `.env.example`, and a README (setup, local and deployed runs, verification, teardown, sample briefs); no `.env`, keys, or Notion values; a 5–10 minute demo video of one full campaign, ideally showing the revision loop firing. A complete run must include research, copy, real images, a review with at least one revision pass, and a timeline.

### Future Enhancements

> Built only after M6 is complete and submitted. Each addresses a production gap deliberately left out of the core build.

| # | Enhancement | What it adds | Integration points |
| --- | --- | --- | --- |
| **F1** | Per-run observability & cost | One trace per campaign across all six services (trace context over A2A), token and image counts, $ per run, a `cfoundry` report | Forward OTEL flags to Cloud Run (K5); `LoggingPlugin` → custom plugin; Cloud Trace / Monitoring; `GcsArtifactService` for a durable artifact trail (K9) |
| **F2** | Multi-platform output | LinkedIn / TikTok variants with platform-specific copy and aspect ratios | New skill per platform; Designer aspect map; Critic rubric per platform |
| **F3** | Variant generation | N caption/image options per post, with the Critic ranking them | Copywriter/Designer counts as parameters; Critic comparative mode |
| **F4** | Campaign persistence & history | Stored briefs, outputs, verdicts, and image links across sessions; "revise last campaign" | Agent Engine sessions/memory or Firestore; Director tools to load and save |
| **F5** | Production-grade auth | Authenticated A2A (Cloud Run IAM, ID tokens) in place of `--allow-unauthenticated`; dedicated service accounts per service | Deploy flags; `RemoteA2aAgent` HTTP client auth; least-privilege IAM |
| **F6** | Automated verification | Contract tests for the Critic verdict parser and specialist output shapes, A2A card checks in CI, a recorded-response pipeline test | `tests/`; `cfoundry status` / `card` as test helpers |

* * *

## 11. Evaluation Criteria

Each criterion is scored 25 / 50 / 75 / 100; the final score is the weighted average [3].

| # | Criterion | Weight | What 100 looks like (abridged) [3] | Where this doc covers it |
| --- | --- | --- | --- | --- |
| 1 | Multi-Agent Orchestration & Workflow | 20% | Correct order; agent-as-tool; context carried as structured input; verdict enforced before planning; one coherent campaign; generation limits and timeouts on the orchestrator | §2.3–2.4, §5 |
| 2 | Quality Gate & Revision Loop | 20% | Strict POSTS / VISUALS / OVERALL verdict with 1–10 scores; `review_image` per image; verdict parsed; the right specialist re-run, looping until approved; only approved work reaches planning | §3.2–3.3 (D5), §4.4 |
| 3 | A2A Communication & Distributed Architecture | 15% | Five independent A2A services with valid cards; `RemoteA2aAgent` from env URLs; no duplicated logic; inspectable; independently updatable | §2.5–2.6, §5.1 |
| 4 | Multimodal Image Generation | 15% | Gemini image model called from the tool; GCS upload; `gcs_uri` returned; aspect ratio via prompt; at least one image per caption; images fetchable downstream | §3.4, §4.3 |
| 5 | ADK Skills & MCP Integration | 10% | Skill loaded and used for 3 distinct captions; full timeline; Notion via MCP when configured; `after_tool_callback` recovery | §4.2, §4.5, §9.2 |
| 6 | Reliability & Verification | 10% | Retries with backoff, with the orchestrator above the specialists; transient errors absorbed; hands-on verification of every agent; scope respected | §9.1, §10 |
| 7 | Deployment, Code Quality & Documentation | 10% | Dockerfiles; deploy scripts with URL write-back; env-driven config; secrets in Secret Manager; modular code; clear README; demo | §6, §8, §9.4–9.5 |

**How to stand out** [1]: treat it as a system, not six prompts. Make the revision loop **visibly** fire in the demo (a deliberately borderline brief), keep the Critic's format rock-solid, and handle real cloud failures gracefully. For FDE positioning, the differentiators this project adds beyond the rubric are: the `cfoundry` CLI as an operator surface (`status`, `card`, `config`, `--dry-run`), a written record of every starter defect found and fixed (§7.2), explicit decisions with rationale (D1–D5), and a demo that narrates the architecture while the run happens.

* * *

## 12. Glossary

| Term | Definition |
| --- | --- |
| **A2A** | Agent-to-Agent protocol: a standard way for one agent to discover and call another over HTTP |
| **Agent card** | JSON at `/.well-known/agent.json` describing an A2A agent's name, skills, and endpoint |
| **ADK** | Google's Agent Development Kit: agents, tools, callbacks, Skills, apps, A2A bootstrap |
| **ADK Skill** | A folder of instructions and reference files (`SKILL.md`, `references/`, `assets/`) that an agent loads on demand |
| **SkillToolset** | ADK toolset that exposes skills to a model (`list_skills`, `load_skill`) |
| **MCP / McpToolset** | Model Context Protocol, a standard adapter to external tools; `McpToolset` connects an ADK agent to an MCP server (here over stdio) |
| **FunctionTool** | ADK wrapper that exposes a Python function to the model as a tool |
| **RemoteA2aAgent / AgentTool** | A proxy for a remote A2A agent, and the wrapper that makes any agent callable as a tool |
| **Agent-as-tool** | The orchestrator treats each specialist as a callable tool rather than embedding its logic |
| **`gcs_uri`** | `gs://bucket/path` pointer to an image in Cloud Storage; the image hand-off contract |
| **GCS** | Google Cloud Storage |
| **Cloud Run** | Serverless container platform hosting the five specialists |
| **Agent Engine** | Vertex AI's managed runtime for agents (reasoning engines), hosting the Director |
| **DSQ** | Dynamic Shared Quota: Vertex AI pay-as-you-go capacity shared across customers; the source of most 429s |
| **Quality gate** | The Critic's machine-readable verdict that decides whether work advances |
| **Revision loop** | Re-running the Copywriter or Designer with Critic feedback and re-reviewing, within the D5 bound |
| **EventsCompactionConfig** | ADK `App` setting that periodically summarizes session events to stay under token limits |
| **Staging bucket** | `gs://{project}-agent-staging`, where Agent Engine deploys upload the packaged code |
| **Signed URL** | Time-limited (1 h, v4) HTTPS link to a private GCS object, minted via IAM Sign Blob |
| **`cfoundry`** | This project's Typer CLI: `run`, `agent <name>`, `card`, `deploy`, `teardown`, `status`, `config` |

* * *

## 13. References

[1] "Multi-Agent Creative Studio for Instagram Campaign Generation (MCP/A2A/GoogleADK) — Project Guide, Build Requirements & Evaluation Criteria." Course material (not published). The single source of truth for requirements.

[2] "Project Milestones & FAQs — Multi-Agent Creative Studio." Course material (not published). Milestones M1–M6 with self-checks; FAQ.

[3] "Multi-Agent Creative Studio — Capstone Grading Rubric." Course material (not published). Seven weighted criteria, 25–100 scale.

[4] "Capstone Project — Logistics & Projects Overview" (instructor: Shajan Dasan). Course material (not published). Four-week window, submission rules, demo video.

[5] Starter repository: https://github.com/ANI-IN/Multi-Agent-Creative-Studio (`workshop/starter/`), as forked into this repo (`agents/`, `deploy/`, `run_campaign.py`).

[6] Reference walkthrough (codelab): https://ani-in.github.io/Multi-Agent-Creative-Studio/#0. Per course rules, consult only after attempting each step.

[7] "Capstone Week 1" kickoff slides (Boyu Wang, Nov 2026). Course material (not published). Course context and the project overview; no Creative Studio requirements beyond [1].
