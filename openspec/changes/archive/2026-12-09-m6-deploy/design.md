# Design: `m6-deploy`

## Context

See `proposal.md` for why, and the two delta specs for the required behaviour. Constraints that shape the approach:

- **Two Agent Engine APIs are installed** (`google-cloud-aiplatform` 1.165.1):
  - **The module-level API** (`vertexai.agent_engines.create(...)` / `update(resource_name, ...)`): the deploy uses it. `update` takes the same keyword arguments as `create` (`agent_engine`, `requirements`, `extra_packages`, `env_vars`, …), and `extra_packages=["creative_director"]` resolves relative to `agents/`.
  - **The client API** (`vertexai.Client(...).agent_engines.get(name=...)`): `run_campaign.py` uses it. `create_session(user_id)` and `stream_query(user_id, session_id, message)` yield dict events (`content.parts[].text` / `function_call` / `function_response`).
- **Container builds are unlocked today.** Every Dockerfile copies only `pyproject.toml` and runs `uv sync --no-install-project --no-dev`; even the Designer's `uv.lock` is never copied. The Director's requirements are a hand-written list of seven ranges. Its `pyproject.toml` declares only `google-genai` and `google-adk[a2a]`, yet the code also imports `google.cloud.storage` and `dotenv`, and Agent Engine needs `google-cloud-aiplatform[agent_engines]` and `cloudpickle`.
- **`uv lock` ignores `UV_CONSTRAINT`.** In an apply-time probe on a copy of the Critic, 22 of 121 packages differed from the root lock. Writing the root's pins as `[tool.uv] constraint-dependencies` in a temporary copy of the agent's `pyproject.toml` gave **0 mismatches**.
- **What already exists:**
  - the specialist deploy grants the Designer's runtime service account `roles/storage.objectCreator` on the bucket (`grant_designer_gcs_access`), the pattern for [R];
  - `env_utils.update_config_with_urls(dict)` writes only the keys it is given;
  - `cfoundry run` validates its options and runs `--local`, through `_session`/`_turn` and `_stream.render_event` for ADK events.
- **Service agents** (to confirm with the first deploy):
  - Agent Engine runs as the Reasoning Engine service agent, `service-<number>@gcp-sa-aiplatform-re.iam.gserviceaccount.com` (explore §5);
  - Gemini reads `gs://` URIs as the Vertex AI service agent, `service-<number>@gcp-sa-aiplatform.iam.gserviceaccount.com` (m4-critic D24).
- **Owner rules:**
  - processes are stopped by PID;
  - no `.env` value or secret is printed;
  - real-image runs are stated with their billed image counts first, and approved images are inspected right after a run;
  - Notion pages created by checks are trashed;
  - the owner commits.

## Goals / Non-Goals

**Goals**
- A first deploy from a clean project works with the scripts alone, and redeploying the Director after a prompt fix keeps its engine.
- What is deployed is what was tested: the same package versions as the root lock, in every container and on Agent Engine.
- Deployed links open, and the deployed Critic can read the images, with each IAM grant scoped to one resource and removed by teardown.
- One output format for a campaign, whether local, deployed through `cfoundry run`, or deployed through `run_campaign.py`.

**Non-Goals**
- `cfoundry deploy`, `teardown`, `status`, `card` and `config`, the `agent *` runners, and `cfoundry setup signing` with the default signing service account. These are `m6-cli`; the scripts here expose `main(args)` so `m6-cli` can import them.
- A dedicated runtime service account for Agent Engine (an F-item; [Q] chose the scoped grant).
- Automated live tests of the deployed system: the deployed checks are manual and recorded (explore §15).
- Changing `min-instances=0` or the PM's 300 s timeout ([V]).

## Decisions

### D1. Update the engine in place ([U])

`deploy_orchestrator.py --action deploy` builds one keyword set (`agent_engine`, `requirements`, `extra_packages`, `env_vars`, `display_name`). With `agent_engine.id` set it calls `agent_engines.update(resource_name=…, **kwargs)`; with it empty, or with `--new`, it calls `create(**kwargs)` and writes the ID and resource name back (existing D6 write-back).

If the configured engine no longer exists (deleted by hand), the deploy stops with a hint to rerun with `--new`. It never silently creates a second engine, so a stale ID never hides a cost.

*Alternatives:*
- Always create, as today: every prompt fix leaves an orphan engine.
- Delete then create: the ID changes and an in-flight demo session dies.

### D2. Locked builds from the root lock (K25, [S])

A new `deploy/lock_agents.py` locks each agent to the root lock's versions:
1. Exports the root pins (`uv export --frozen --no-hashes --no-emit-project`).
2. For each of the six agents, copies its `pyproject.toml` to a temporary directory and appends the pins as `[tool.uv] constraint-dependencies`.
3. Runs `uv lock` there and copies the resulting `uv.lock` back into the agent folder.

The agent's own `pyproject.toml` is never changed.
- **Containers:** each Dockerfile copies `pyproject.toml` and `uv.lock` and runs `uv sync --frozen --no-install-project --no-dev`.
- **Director:**
  - its `pyproject.toml` gains the packages it actually needs: `google-cloud-aiplatform[agent_engines]`, `cloudpickle`, `google-cloud-storage`, `python-dotenv`, `pydantic`;
  - the deploy's `requirements` become the pinned list exported from `agents/creative_director/uv.lock`, replacing the hand-written ranges.
- **Local Docker check (owner D7):** the five images are built and started locally before any deploy. The host is arm64 and the builder builds `linux/arm64` only. That checks the Dockerfiles, `uv sync --frozen` from the locks (whose versions are platform-independent), card serving, and K19 (`notion-mcp-server` on `appuser`'s `PATH`). The amd64 build itself is first seen in Cloud Build. Local amd64 emulation (D8) was declined: it would change the host's binfmt settings, and Cloud Build covers it.
- **Offline tests:**
  - every agent's lock agrees with the root on every common package, naming the agent and the package on a mismatch;
  - every top-level import in `agents/creative_director/*.py` maps to a declared distribution, through a small import-name → distribution table, standard library excluded.

*Alternatives:*
- Exact pins in each `pyproject.toml`: six copies of about 130 pins, edited by hand.
- Keep the hand list plus a consistency test: still leaves transitive dependencies unpinned.

### D3. One environment builder for the Director (K5, link lifetime)

`orchestrator_env()` returns the Agent Engine `env_vars` and is unit-tested. It carries:
- the five URLs, `GEMINI_MODEL`, `GOOGLE_CLOUD_LOCATION` and `GOOGLE_GENAI_USE_VERTEXAI` (as today);
- all four `telemetry.*` flags from settings;
- `IMAGE_LINK_EXPIRY_HOURS`, validated against 1–168 at deploy time with the same check as `get_image_links`, so a bad value fails the deploy rather than every deployed campaign;
- `SIGNING_SERVICE_ACCOUNT`: `signing_service_account` when set, else `<number>-compute@developer.gserviceaccount.com`, consistent with [AC].

The specialist deploy passes no OpenTelemetry flag: stdout logging on Cloud Run is enough (explore §8).

### D4. Scoped IAM grants, removed by teardown ([Q], [R], [W])

- **Signing ([Q], K24).** Before an update, and before a create when the service agent already exists, the orchestrator deploy grants the Reasoning Engine service agent `roles/iam.serviceAccountTokenCreator` on the signing service account only (`gcloud iam service-accounts add-iam-policy-binding`).
- **Critic read ([R]).** Next to the Designer's grant, the specialist deploy grants the Vertex AI service agent `roles/storage.objectViewer` on the images bucket only (`gcloud storage buckets add-iam-policy-binding`). It runs on every deploy, including with `--only`, because it is idempotent and cheap.
- **Shared behaviour.** Both grants:
  - print the member, role and resource;
  - use `add-iam-policy-binding`, which is idempotent;
  - stop the deploy with the `gcloud` error on failure, naming the service agent. A missing agent means the API was never used, and the fix is in the setup guide.
- **Teardown** removes both with `remove-iam-policy-binding`. "Not found" is reported as already removed. `--dry-run` lists both.

*Alternative:* project-level grants, which are simpler but let the service agents read every bucket and sign as every service account.

### D5. `--only` and the subset write-back ([V])

The specialist deploy takes `--only a,b` and resolves names with the same alias table as `cfoundry dev up` (CLI, folder or tool name; `campaign_foundry.cli.dev`), so an unknown name stops before any `gcloud` call. Only the deployed services' URLs go to `update_config_with_urls`, which already writes only the keys it is given. The module's docstring loses "parallel" (K8), and `main(args)` is exposed for `m6-cli`.

### D6. One remote streaming path ([Z], K23)

A new `src/campaign_foundry/cli/_remote.py` serves both `cfoundry run` (default mode) and `run_campaign.py`:
- `connect(settings)` returns the engine handle and fails fast with the `agent_engine.id` hint before any client is built;
- `remote_turn(engine, user_id, session_id, text, out)` normalises each dict event into the same three outputs as `_stream.render_event`: text, `→ tool` and `← tool`.

`cfoundry run` without `--local`:
- reuses the `--local` session loop (follow-up prompt, `CFOUNDRY_USER_ID`, exit codes) with the remote turn function;
- on Ctrl-C, prints "the run may continue on Agent Engine (and keep spending) until it finishes" and exits 130.

`run_campaign.py` stays the course's thin entry point. It:
- calls `load_settings()`;
- takes an optional brief argument, defaulting to `ecoflow.md`;
- uses `connect` and one `remote_turn`.

*Alternative:* duplicate the loop in the script. That is how today's script drifted.

### D7. Offline `--dry-run` (project D3 rule 6)

`dry_run_report(mode, local_specialists)` is a pure function over the resolved environment. It returns:
- a list of checks, each with a pass or fail and the setting it names: required variables, region ≠ `global`, URL format with no card path, bucket name, `agent_engine.id` in the default mode, `CFOUNDRY_PORT_BASE`;
- the five tools with their resolved URLs, using `resolve_agent_url`;
- the pipeline walk with the 2-round cap.

It never imports the Director module, which would need `GEMINI_MODEL`, and never opens a socket. The test runs it with `socket.socket` patched to raise. Exit 0 if every check passes, else 1. In the default mode the report carries the "local configuration; the deployed Director's URLs were fixed at deploy time" label.

### D8. Teardown keeps the bucket ([W])

`teardown_gcp.sh` gains `--include-bucket`. Without it, the images bucket is left (with its objects) and only the staging and run-sources buckets are deleted, and the summary and `--dry-run` say "kept". The two IAM bindings are removed in both cases (D4). The offline dry-run tests cover both flag states.

### D9. Leftovers (K8, K26, the test brief)

- `--action test` reads `data/briefs/ecoflow.md`, replacing GreenBrew.
- The "Single-stage deployment works fine!…" lines are removed.
- `project_context.md` §9.5 step 6 says the deploy writes `config.yaml`.

### D10. Deployed verification, manual and recorded ([Y], [X], owner D2)

In this order, each recorded in `tasks.md`:
1. **Before any deploy:** read the Agent Engine pricing and limits docs, and record whether an idle engine bills and any `stream_query` limit. This decides the tear-down cadence.
2. **Deploy the specialists:**
   - URLs written back;
   - each card answers;
   - the [R] binding exists.
3. **K19:** one direct A2A request to the deployed PM with Notion configured, so no images are made. The log shows "Notion configured" and the tool calls. The pages are trashed afterwards.
4. **Deploy the Director:**
   - ID written back;
   - the [Q] binding exists;
   - a redeploy keeps the ID (D1).
5. **Run 1:** `uv run run_campaign.py "<one-line brief>"`, with real images:
   - every link returns 200 (K24, signed);
   - the Critic's image reviews succeed (the [R] read);
   - FINAL is complete;
   - the approved images are inspected by eye right after.
6. **Run 2:** `cfoundry run -f data/briefs/borderline.md`, with real images: the loop fires and ends APPROVED, the trace link is recorded, and the images are inspected.
7. **Timings** for runs 1 and 2, for the deploy guide.
8. **Teardown:**
   - `--dry-run` first, then the real teardown;
   - the services, engine and buckets are listed as gone, apart from the kept images bucket;
   - both bindings are gone.

**Cost**, stated before the runs: runs 1 and 2 bill about 6 images, or up to 18 with two revision rounds each; steps 3 and 4 bill none. `--action test` is covered offline and not run deployed, which saves a third paid campaign.

### D11–D14. Found during the deployed verification (owner, 2026-12-09)

- **D12 (first engine).** Google creates the Reasoning Engine service agent with the project's first Agent Engine, so the first deploy's grant failed with "does not exist" before anything was created. On a create, that error now defers the grant until right after the engine exists (the ID is written first), retrying for about 60 s; if it still fails, the deploy stops with the exact command. Updates still grant first, and any grant failure stops them.
- **D11 (specialist logs).** No specialist configured Python logging, so their INFO lines never reached Cloud Run's log. Run as the A2A server, each specialist now sends the `ai_creative_studio.*` loggers to stderr at INFO, with the root logger left at WARNING, so third-party request and payload logs stay off. The PM logs one INFO line per Notion tool call, with the tool name only.
- **D13 (`.dockerignore`).** No specialist had a `.dockerignore`, so `COPY . .` shipped whatever was in the folder. A local `.venv` (arm64, created by a local smoke test) replaced the image's own and the PM revision failed to start with "Exec format error". Every image also carried `.adk/` (local ADK session data). Each specialist now has a `.dockerignore` excluding `.venv/`, `.adk/`, `__pycache__/`, `*.pyc`, `.env` and `.env.*`; a local build confirmed it.
- **D14 (partial deploy).** `deploy_all_specialists.py` exited 0 when some services failed. It now exits 1, naming the services not deployed, after writing back the URLs of the ones that were.
- **D20 (Notion Status note).** Found in the owner's pre-archive run of the live PM guard test: with task writes blocked, the model wrote `Project created: <url>; 0 of 9 tasks created (database access blocked)`, which the plan contract rejects. `normalize_status_line` now drops anything after "tasks created" in that form, and the prompt says nothing may follow it. The reason stays in the guard's warning log.


- **[Agent Engine stream limit]** A campaign with two rounds can take about 10 minutes, and an unknown `stream_query` limit could cut it off. → D10 step 1 reads the limits first, and runs 1 and 2 record the timings. If a limit bites, record it and raise it with the owner before changing the design.
- **[Wrong service agent]** If a grant names the wrong identity, links come back unsigned or reviews fail with 403. → Runs 1 and 2 check both directly (`signed: true`, HTTP 200, no `review failed`). The grant's printed member makes a fix one line. The m6-director D12 review retry limits the cost of a 403.
- **[Idle engine cost]** An idle engine may bill on free-trial credit. → D10 step 1 decides; by default, tear down after each deployed session.
- **[Stale locks]** `uv sync --frozen` trusts a lock even after `pyproject.toml` changes. → The offline tests fail on drift from the root and on undeclared Director imports; `lock_agents.py` is rerun after dependency changes, which the deploy guide states.
- **[Update keeps old state]** An in-place update reuses the engine; a broken deploy leaves the previous version in service until fixed. → Acceptable: that is the behaviour we want during a demo. `--new` is the escape hatch.
- **[Teardown no longer deletes the bucket]** This is BREAKING for anyone relying on the old behaviour. → The summary and `--dry-run` say "kept"; `--include-bucket` restores the old behaviour, and the deploy guide states it.
- **[Deployed runs cost real images]** The deploy never passes `IMAGE_BACKEND`. → D10 limits deployed campaigns to the two runs the owner approved.

## Migration Plan

1. Land the offline changes: locks, Dockerfiles, the deploy, run and teardown changes, and the tests. The suite passes.
2. First deploy, following D10. Nothing is deployed today, so there is nothing to migrate.
3. **Rollback:** `teardown_gcp.sh` removes everything the deploys created, keeping the images bucket. A bad Director deploy is fixed by redeploying, which updates in place, or by `--new`.

## Open Questions

- Whether an idle Agent Engine bills, and the `stream_query` time limit: read in D10 step 1. Either answer changes only the tear-down cadence and the guide's text, not this design.
