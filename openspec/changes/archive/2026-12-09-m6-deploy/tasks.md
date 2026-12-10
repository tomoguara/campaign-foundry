# Tasks

## 1. Locked builds (K25, design D2, owner D6)

- [x] 1.1 Complete `agents/creative_director/pyproject.toml`: add `google-cloud-aiplatform[agent_engines]`, `cloudpickle`, `google-cloud-storage`, `python-dotenv`, `pydantic`. Add `tests/test_locks.py::test_director_declares_its_imports`: every top-level import in `agents/creative_director/*.py` maps, through an import-name → distribution table with the standard library excluded, to a declared dependency. Verify that the test passes, and that it fails with the package named when `google-cloud-storage` is temporarily removed.
- [x] 1.2 Add `deploy/lock_agents.py` (design D2). It:
  - exports the root pins (`uv export --frozen --no-hashes --no-emit-project`);
  - for each of the six agents, copies `pyproject.toml` to a temporary directory and appends the pins as `[tool.uv] constraint-dependencies`;
  - runs `uv lock` there and copies the `uv.lock` back;
  - never edits the agent's `pyproject.toml`.
  
  Run it. Verify:
  - six `agents/*/uv.lock` files exist;
  - `git diff agents/*/pyproject.toml` shows only 1.1's change;
  - `tests/test_locks.py::test_agent_locks_match_root` passes (every package common to an agent lock and the root lock has the same version) and fails, naming the agent and the package, on a doctored lock.
- [x] 1.3 Change the five specialist Dockerfiles to copy `pyproject.toml` and `uv.lock`, then `uv sync --frozen --no-install-project --no-dev`. Verify with an offline test: every specialist Dockerfile copies `uv.lock` and uses `--frozen`. The real builds are checked locally in 1.4.
- [x] 1.4 *Added before apply (owner D7, 2026-12-09):* a local Docker check of the five specialist images. The host is arm64 and the local builder builds `linux/arm64` only; Cloud Build's amd64 build is still checked in 7.2 (owner declined D8, amd64 emulation). For each specialist:
  - `docker build` from its folder;
  - start the container with `PORT=8080`, `HOST=0.0.0.0` and `GEMINI_MODEL` set, port mapped to `127.0.0.1` only;
  - fetch `/.well-known/agent.json`;
  - stop it by container ID.

  For K19, run `docker run --rm --entrypoint sh <pm image> -c 'whoami; which notion-mcp-server'` in the PM image. Makes no model calls, mounts no credentials, passes no `.env`. Verify and record:
  - all five builds succeed, and each build log shows `uv sync --frozen` installing from the lock;
  - each card returns 200 with the right `name`;
  - the PM check prints `appuser` and a path to `notion-mcp-server`;
  - the images are removed afterwards (`docker rmi`), and no container is left running.
- [x] 1.5 Docs: `project_context.md` §7.2 K25 → done (locks generated, the check). In the deploy section, add "rerun `uv run python deploy/lock_agents.py` after changing dependencies". Verify: `grep -n "lock_agents" docs/design-docs/project_context.md` finds the line.

**Records (2026-12-09), group 1:**
- **1.1:** `python-dotenv` and `google-cloud-storage` were already declared; the design's list of five was wrong about those two. Added: `google-cloud-aiplatform[agent_engines]`, `cloudpickle` and `pydantic`, plus **`google-auth`**, which `get_image_links` imports (`google.auth`, `google.oauth2`) and which was only arriving through `google-cloud-storage`. `tests/test_locks.py` maps every import, including those inside functions, and passes; the removal test names `google-cloud-storage`.
- **1.2:** `deploy/lock_agents.py` locked all six agents against 131 root pins. Every package in every agent lock is in the root lock at the same version; the only extra entry is each agent's own project. The Designer's old `uv.lock` was regenerated. No agent `pyproject.toml` changed apart from 1.1's.
- **1.3, beyond the task text:** the `CMD` also became `uv run --frozen python agent.py`. Without `--frozen`, `uv run` checks the lock against `pyproject.toml` at start-up, and the locks are built from a copy carrying the root pins as constraints, so it would re-resolve. Proven in 1.4: in the Critic image with `--network none`, `uv run python …` failed with `dns error` (it tried to resolve), while `uv run --frozen python …` started.
- **1.4 (local Docker, arm64):**
  - all five images built (23–68 s each); each ran `uv sync --frozen` and installed 119 packages from the lock;
  - each container started with only `PORT`, `HOST` and `GEMINI_MODEL` (no credentials, no `.env`, ports bound to `127.0.0.1`), and each card at `/.well-known/agent.json` returned 200 with its `name` within about 6 s;
  - no container re-resolved or downloaded at start-up;
  - **K19 confirmed locally:** the PM image runs as `appuser`, and `notion-mcp-server` is at `/usr/local/bin/notion-mcp-server`;
  - containers were stopped by ID and removed with their images; the owner's one unrelated container was not touched.
- **1.5:** K23–K26 had no rows in `project_context.md` §7.2 (they were confirmed in the explore doc only). Added them, with K25 marked done, and the locking note in §9.5.

## 2. Orchestrator deploy (design D1, D3, D4 signing, D9)

- [x] 2.1 Replace the hand-written `requirements` with the pinned list exported from `agents/creative_director/uv.lock`. Verify with a `tests/test_deploy.py` test: the requirements passed to the faked `create` contain `google-genai==<root version>`, with every line pinned with `==`.
- [x] 2.2 Add `orchestrator_env()` (design D3). It carries:
  - the five URLs, `GEMINI_MODEL`, `GOOGLE_CLOUD_LOCATION` and `GOOGLE_GENAI_USE_VERTEXAI`;
  - all four `telemetry.*` flags;
  - `IMAGE_LINK_EXPIRY_HOURS`, validated 1–168;
  - `SIGNING_SERVICE_ACCOUNT`: `signing_service_account` when set, else `<number>-compute@…`.
  
  Verify with offline tests:
  - `image_links.expiry_hours: 48` gives `IMAGE_LINK_EXPIRY_HOURS=48`;
  - all four flags are present;
  - `200` stops the deploy before any call, naming `image_links.expiry_hours`;
  - the signer falls back to the compute service account when unset.
- [x] 2.3 Update in place (design D1). With `agent_engine.id` set, call `agent_engines.update(resource_name=…, **same kwargs)`; with it empty, or with `--new`, call `create` and write back. If the configured engine is missing, stop with the `--new` hint. Verify with faked APIs:
  - ID set → `update` called with the same kwargs as `create` would get, and `config.yaml` is unchanged;
  - `--new` → `create`, and the new ID is written;
  - empty ID → `create`;
  - engine not found → exit non-zero with "--new" in the message, and no `create`.
- [x] 2.4 Signing grant (design D4, [Q]). Before `create` or `update`, run `gcloud iam service-accounts add-iam-policy-binding <signer> --member=serviceAccount:service-<number>@gcp-sa-aiplatform-re.iam.gserviceaccount.com --role=roles/iam.serviceAccountTokenCreator`, printing the member, role and resource; a failure stops the deploy. Verify with the faked command runner:
  - the exact command is recorded before the create/update call;
  - no `projects add-iam-policy-binding` call is made;
  - a failing grant stops the deploy with no create/update.
- [x] 2.5 Leftovers (design D9):
  - `--action test` reads `data/briefs/ecoflow.md`;
  - the "Single-stage deployment works fine!…" lines are removed;
  - `main(args)` is exposed.
  
  Verify:
  - a test asserts that the test action sends `ecoflow.md`'s content;
  - `grep -n "GreenBrew\|Single-stage" deploy/deploy_orchestrator.py` finds nothing.
- [x] 2.6 Docs: `project_context.md` §7.2 K5 and K24 → applied (verified in group 7); §8 deploy text describes update-in-place, `--new`, and the signing grant. Verify by reading the edited sections, and that `uv run pytest -q tests/test_deploy.py` passes.

**Records (2026-12-09), group 2:** `deploy/deploy_orchestrator.py` was rewritten around testable functions: `project_number()` (no longer called at import), `orchestrator_env()`, `director_requirements()`, `grant_signing()`, `deploy_orchestrator(new=…)` and `main(argv)`. It is tested in the new `tests/test_deploy_orchestrator.py` (13 tests: requirements pinned to the root versions; lifetime 48 forwarded; 200 refused; all four flags; the signer fallback; update in place with `config.yaml` unchanged; `--new` and an empty ID create and write the ID; a missing engine stops with `--new`; the exact scoped grant command, with no project-level binding; a failed grant stops before create; the test action sends `ecoflow.md`; no leftovers).
- **Found and fixed:** `cleanup_agent_engine` called `client.agent_engines.delete(resource_name=…)`, but the installed SDK's keyword is `name` (`delete(*, name, force, config)`), so `--action cleanup` would have failed with a `TypeError`. It now passes `name=…, force=True`.
- **Test-harness incident:** the first test run made one real `gcloud iam service-accounts add-iam-policy-binding` call. `grant_signing`'s default argument `run=subprocess.run` was bound at definition time, so the patch did not reach it. The call named the fake account `123456-compute@…` and failed with `NOT_FOUND`: nothing in the project changed. Fixed by looking up `subprocess.run` at call time; the tests now record the command instead.

## 3. Specialist deploy (design D4 Critic read, D5)

- [x] 3.1 `--only a,b`, resolved with the `cfoundry dev` alias table; write back only the deployed URLs; `main(args)` exposed. Verify with offline tests:
  - `--only critic` deploys one service and passes only `{critic URL}` to `update_config_with_urls`;
  - `--only design` (CLI name) and `--only designer` (folder name) both select the Designer;
  - `--only critc` exits non-zero naming `critc`, with no `gcloud` call recorded.
- [x] 3.2 Critic read grant ([R]): `gcloud storage buckets add-iam-policy-binding gs://<bucket> --member=serviceAccount:service-<number>@gcp-sa-aiplatform.iam.gserviceaccount.com --role=roles/storage.objectViewer`. It runs on every deploy, including `--only`, and is printed; a failure stops the deploy. Verify with the faked runner:
  - the command is recorded once per deploy, also with `--only copy`;
  - no project-level binding is made.
- [x] 3.3 Remove the "parallel" claim from the module docstring (K8), and pass no OpenTelemetry variable to any Cloud Run service. Verify:
  - `grep -n -i parallel deploy/deploy_all_specialists.py` finds nothing;
  - a test asserts that no `--set-env-vars` value contains `OTEL_` or `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY`.
- [x] 3.4 Docs: `project_context.md` §7.2 K8 → done; §9.5 step 6 says the deploy writes `config.yaml` (K26 → done); the deploy section lists `--only` and the Critic grant. Verify with `grep -n "writes .*\.env" docs/design-docs/project_context.md`: no hit in §9.5.

**Records (2026-12-09), group 3:** `deploy/deploy_all_specialists.py` gained `select_agents()` (reuses `cfoundry dev`'s `resolve_names`; unknown name → exit 2 before any `gcloud` call), `grant_critic_image_read()` (once per deploy, after the Artifact Registry step and before the first service; a failed project-number lookup or grant raises and the deploy exits 1 with nothing deployed), and `main(argv)`. Tested offline in the new `tests/test_deploy_specialists.py` (9 tests): `--only critic` deploys one service and writes back only `{critic: URL}`; `design` and `designer` both select the Designer; `critc` exits non-zero naming it with no `gcloud` call; the bucket-only grant is recorded once for a full deploy and for `--only copy`, with no project-level binding; a failed grant deploys nothing; with all telemetry variables set in the shell, no `--set-env-vars` value contains `OTEL_` or `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY`. `grep -n -i parallel` finds nothing. Docs: besides §9.5, the same stale ".env" write-back text was fixed in §2.5, §3.6, the §8 layout and §8 note 4 (K26).

## 4. Running a deployed campaign (design D6, D7, owner D5)

- [x] 4.1 Add `src/campaign_foundry/cli/_remote.py` (design D6):
  - `connect(settings)` fails fast before building any client when `agent_engine.id` is empty;
  - `remote_turn(engine, user_id, session_id, text, out)` normalises dict events into the same text / `→ tool` / `← tool` output as `_stream.render_event`.
  
  Verify with offline tests on recorded-shape dict events: a text part, a `function_call`, a `function_response`, and a thought part (skipped) render exactly as the ADK-event path does.
- [x] 4.2 `cfoundry run` default mode: reuse the `--local` session loop with the remote turn; `CFOUNDRY_USER_ID`; exit codes 0/1/2; Ctrl-C prints the "may continue on Agent Engine (and keep spending)" warning and exits 130. Verify with `tests/test_cli.py`, using a fake engine:
  - a piped brief prints the session ID first and exits 0 with no prompt;
  - a terminal reply goes to the same session ID;
  - a stream error → one-line `error:` and exit 1;
  - an empty `agent_engine.id` → the message naming `agent_engine.id` and `--local`, exit 1, and no client constructed;
  - `KeyboardInterrupt` → the warning and exit 130.
- [x] 4.3 `--dry-run` (design D7): `dry_run_report()` checks the required variables, region ≠ `global`, URL format with no card path, the bucket name, `agent_engine.id` (default mode only) and `CFOUNDRY_PORT_BASE`; lists the five tools with their resolved URLs; prints the pipeline with the 2-round cap; labels default-mode URLs as local configuration. Exit 0 if everything passes, else 1. Verify with tests:
  - `socket.socket` is patched to raise, and the dry run still completes;
  - `--local --local-specialists --dry-run` lists `http://localhost:8081` … `8085`;
  - the default mode with an empty engine ID names `agent_engine.id` and exits 1;
  - the default-mode label is present;
  - the Director module is never imported (`sys.modules` check).
- [x] 4.4 `run_campaign.py` (K23, owner D5): `load_settings()`; an optional first argument is the brief, defaulting to `ecoflow.md`; the session ID is printed; `CFOUNDRY_USER_ID`; it uses `_remote.connect` and `remote_turn`. Verify with offline tests, importing the script with a fake client:
  - settings only in a temporary `config.yaml` give the resource name `projects/<p>/locations/<r>/reasoningEngines/<id>`;
  - an argument becomes the message;
  - no argument sends `ecoflow.md`'s content;
  - an empty ID stops with no client built.
- [x] 4.5 Docs: in `docs/how-to-guide/cfoundry-cli.md`, `run` (default mode) and `--dry-run` become **Works**; `project_context.md` §8.3 "Applied" covers the default mode and `--dry-run`, and §7.2 K23 → done. Verify: `uv run cfoundry run --help` matches the documented options, and `uv run cfoundry run --local --local-specialists --dry-run -f data/briefs/ecoflow.md` prints the report and exits 0 (no network needed).

**Records (2026-12-09), group 4:** new `src/campaign_foundry/cli/_remote.py` (`resource_name`, `connect`, `create_session`, `as_event`, `remote_turn`, using the SDK's `async_create_session` / `async_stream_query`) and `src/campaign_foundry/cli/_dry_run.py` (`dry_run_report`, a `DryRunReport` of checks, tools, label and pipeline). `run.py` now runs one session loop for both modes (`_start_local` / `_start_remote`). `run_campaign.py` was rewritten on `_remote` with `main(argv)`. Tests: the new `tests/test_cli_remote.py` (22 tests). The render test builds real ADK `Event`s, renders each one directly and as its `model_dump(mode="json", exclude_none=True)` dict (the shape Agent Engine streams), and gets identical lines; the thought part and the user event are skipped. The remaining tests cover every 4.2–4.4 case, plus one per failing dry-run setting and a drift check of the tool names and the cap against the Director's source. The four `tests/test_cli.py` tests that expected the old stub were updated. Full suite: 502 passed. Real CLI, no network: `cfoundry run --local --local-specialists --dry-run -f data/briefs/ecoflow.md` gives all checks passed and exit 0; the default-mode dry run fails only `agent_engine.id` (nothing is deployed yet) and exits 1; `uv run run_campaign.py` prints the `agent_engine.id` error and exits 1. The live default mode is first exercised in group 7.

## 5. Teardown (design D4 removal, D8)

- [x] 5.1 `--include-bucket`: without it, keep the images bucket and its objects, and delete only the staging and run-sources buckets; with it, also delete `GCS_IMAGES_BUCKET`. The summary says "kept" or "deleted". Verify with offline dry-run tests (the existing teardown test pattern):
  - without the flag, the images bucket is listed as kept;
  - with the flag, it is listed for deletion;
  - the custom bucket name `my-own-bucket` is used, not a project-derived one.
- [x] 5.2 Remove both bindings (`gcloud iam service-accounts remove-iam-policy-binding …`, `gcloud storage buckets remove-iam-policy-binding …`), reporting "not found" as already removed and continuing. `--dry-run` lists both. Verify:
  - a dry-run test shows both bindings under "would remove";
  - a test with a stub `gcloud` on `PATH` that fails the remove with "not found" sees teardown continue and exit 0.
- [x] 5.3 Docs: `project_context.md` §9.5 teardown paragraph and the troubleshooting table: the bucket is kept by default, `--include-bucket`, the grants removed. Verify: `bash deploy/teardown_gcp.sh --dry-run` output matches the documented text (it needs `config.yaml` only, and deletes nothing).

**Records (2026-12-09), group 5:** `deploy/teardown_gcp.sh` gained `--include-bucket` (the images bucket is kept by default, and the dry run and the summary say "kept" or "deleted") and removes both deploy grants right after the confirmation, before any bucket goes. A failure containing "not found" is reported as "Not found (already removed)"; any other failure is a warning; neither stops the teardown. The binding members use `gcp.project_number` when set, else `gcloud projects describe` (real run only); the signer is `signing_service_account`, else the default compute SA, as in the orchestrator deploy. `tests/test_teardown.py` now has 10 tests: the two existing bucket assertions were updated, and 4 were added. The new tests cover: kept by default, with the staging and run-sources buckets still listed; `--include-bucket` lists `my-own-bucket`; the dry run lists both exact bindings; and a real (non-dry) run with a stub `gcloud` on `PATH` whose removes fail with "not found". That run reports both, exits 0, deletes only the staging and run-sources buckets, and makes no `add-iam-policy-binding` call. The real `bash deploy/teardown_gcp.sh --dry-run` (`config.yaml` only, no deletes) prints the kept bucket and both bindings, as documented in §9.5; two troubleshooting rows were added.

## 6. Offline integration check

- [x] 6.1 Run `uv run pytest -q` and `openspec validate m6-deploy --strict`. Verify: all offline tests pass, and validation passes. **Pause here** and show the owner the diff summary before anything is deployed.

**Records (2026-12-09), group 6:** `uv run pytest -q`: 506 passed (22 deselected), and `openspec validate m6-deploy --strict` is valid. Paused for the owner's review before any deploy.

## 7. Deployed verification (design D10, manual and recorded)

Each step is recorded in this file with its date, commands, timings and outcome. No `.env` value or secret is printed. Real-image runs are announced with their image counts before they start.

- [x] 7.1 Read the Agent Engine pricing and limits docs. Record: whether an idle engine bills, any `stream_query` or request time limit, and the resulting tear-down cadence. Verify: the record cites each doc's URL and its date.
  **Record (2026-12-09).** The docs now call Agent Engine **"Agent Runtime"** (Gemini Enterprise Agent Platform); the old `cloud.google.com/vertex-ai/generative-ai/docs/agent-engine/*` URLs redirect. All pages below show "Last updated 2026-12-09 UTC", read via curl.
  - **Idle billing.** <https://cloud.google.com/vertex-ai/pricing> (Agent Compute section; no date shown): "Agent Compute ($0.085/vCPU-h) … Agent Memory ($0.009/GiB-h) … rounded to the nearest second. For Runtime, idle time spent waiting for the next prompt between turns is not billed." Sessions and Memory Bank storage/operations billing started 2026-09-01 (Agent Storage $0.30/GiB-month).
    - <https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/runtime/deploy-an-agent>: "`min_instances` … default value is 1. Note: While this feature is in Preview, even if you configure a higher number of minimum instances, you won't be billed for time when an agent is idle. This billing behavior is subject to change." It also says "idle Agent Runtime instances can scale down after 15 minutes (900 seconds)".
    - **So an idle deployed Director bills nothing today**, beyond tiny session storage. The Cloud Run specialists run with `--min-instances=0`, so they don't bill when idle either.
  - **Time limit.** <https://docs.cloud.google.com/gemini-enterprise-agent-platform/scale/runtime/use-an-adk-agent>: "The maximum duration for a streamQuery request is 15 minutes. For workflows that require longer execution times, use Long-running query jobs instead."
    - The local real-image runs took 397–546 s (m6-director R1, R2, D14), so one turn fits. **Risk:** a 2-round revision turn on a slow image quota could get near 15 min. Runs 7.5 and 7.6 record their timings against this cap.
  - **Quotas.** <https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/quotas> ("Agent Runtime quotas", per project and region): 10 create/delete/update per minute; 90 Query/StreamQuery per minute; 500 session writes per minute. None of them matters at demo scale.
  - **Tear-down cadence.** Idle is not billed (while in Preview), so there is no need to tear down between runs or before a demo day. Tear down after the verification (7.7) and after the demo, mainly for tidiness and because the Preview billing note may change. Redeploying keeps the ID (D1).
- [x] 7.2 Deploy the specialists: `uv run python deploy/deploy_all_specialists.py`. Verify:
  - five URLs are written to `config.yaml`;
  - each card at `<url>/.well-known/agent.json` returns 200 with the right `name`;
  - `gcloud storage buckets get-iam-policy` shows the [R] binding;
  - each service's build log shows `uv sync --frozen` (the amd64 build; arm64 was checked in 1.4).
  **Record (2026-12-09).** `uv run python deploy/deploy_all_specialists.py` exited 0 in **1206.9 s (20 min 7 s)** wall time: Artifact Registry repo create, the [R] grant, then 5 sequential Cloud Builds.
  - **URLs:** the `config.yaml` diff touches exactly the five `agent_urls` lines (empty → `https://<service>-sydrq65ada-uc.a.run.app`).
  - **Cards:** each `/.well-known/agent.json` returned 200, with `name` brand_strategist / copywriter / designer / critic / project_manager (the Director's tool names) and `url` `https://<service>…:443`.
  - **[R] binding:** `gcloud storage buckets get-iam-policy` shows `roles/storage.objectViewer` for `service-<number>@gcp-sa-aiplatform.iam.gserviceaccount.com` (bucket only), next to the Designer's `objectCreator`.
  - **Locked builds (amd64):** all five Cloud Build logs show `Step 6/16 : RUN uv sync --frozen --no-install-project --no-dev` → "Installed 119 packages", the same count as the arm64 check in 1.4.
  - **K5:** env names per service hold no `OTEL_*` or telemetry variable. The PM's three Notion values are secret references, and only the PM has the data-source names.
  - **Cosmetic, pre-existing:** the Artifact Registry create prints its normal progress on stderr, which the script shows as "Warning: Create request issued…". The repo was created. This is left as is and noted for the deploy guide.
- [x] 7.3 K19 on Cloud Run (the `PATH` was already checked locally in 1.4): one direct A2A request to the deployed PM with Notion configured, so no images are made. Verify:
  - the Cloud Run log shows "Notion configured" and the Notion tool calls;
  - the reply's Notion Status line is a success;
  - the created pages are trashed through the API afterwards, with no token printed.
  **Record (2026-12-09).** One direct A2A `message/send` (JSON-RPC, a2a-sdk 0.3.26 shape) to the deployed PM with `tests/data/…/approved-campaign.md` (the M5 live request; no images). It used a scratchpad driver that reuses the M5 live-test helpers (`request`, `parse_plan`, `NotionAPI`).
  - **Reply:** `completed` in 33.3 s. Notion Status: `Project created: https://app.notion.com/p/EcoFlow-Smart-Water-Bottle-Instagram-campaign-2026-12-09-…; 10 of 10 tasks created`, a success. K19 holds on Cloud Run: `notion-mcp-server` ran as `appuser` from its `PATH` with the Secret Manager values.
  - **Cleanup:** 11 pages (the project and 10 tasks) were moved to the trash through the REST API, with 0 left and 0 errors. No token or database ID was printed.
  - ✗ **Log check not met:** the Cloud Run log has the request (`POST / 200`) but no "Notion configured" line and no tool-call lines. None of the specialists configures Python logging, so every `logger.info` is dropped on Cloud Run; even "Starting Project Manager…" is missing. This gap predates m6-deploy and is raised with the owner as D11. The tool calls are evidenced by the 11 pages created.
  **Re-check after D11 and D13 (2026-12-09).**
  - **Specialist redeploy:** 4 of 5 redeployed (1391 s). The PM revision failed to start ("Exec format error" on `/app/.venv/bin/python`): a local `.venv` from a smoke test had replaced the image's own (D13), and the old revision kept serving.
  - **PM only:** after the fix, `--only pm` deployed in 354 s.
  - **Same A2A request:** 31.7 s, Notion Status success (project and 10 of 10 tasks), 11 pages moved to the trash, 0 left.
  - ✓ **Log check met.** The Cloud Run log now shows `INFO ai_creative_studio.project_manager: Notion configured (data sources: Projects, Tasks)` and 13 `Notion tool call N: <tool>` lines (`API-post-search`, 11 × `API-post-page`, `API-update-page-markdown`). No log line contains token-like text (`ntn_`, `secret_`, `Bearer`: 0).
  - The other four specialists run the D11 code but were built before the `.dockerignore`; their next deploy picks it up.
- [x] 7.4 Deploy the Director: `uv run python deploy/deploy_orchestrator.py --action deploy`. Then deploy again. Verify:
  - the ID and resource name are written;
  - the [Q] binding is on the signing service account;
  - the second deploy updates in place: same ID, `config.yaml` unchanged.
  **Record (2026-12-09).**
  - **Attempt 1** stopped in 2.2 s, before anything was created. The grant failed with `INVALID_ARGUMENT: Service account service-<number>@gcp-sa-aiplatform-re… does not exist`: this project had never had an Agent Engine, and Google creates that service agent with the first one. Owner **D12** (see design): defer the grant until right after the first create. 3 offline tests were added; the spec gained the scenario "First engine in the project".
  - **Attempt 2** (create) exited 0 in **386.5 s**. 118 pinned requirements were sent; the staging bucket was created. Engine `…/reasoningEngines/8156899359103909888`. `agent_engine.id` and `resource_name` were written to `config.yaml`, then the deferred grant succeeded on the first try.
  - **[Q] binding:** `gcloud iam service-accounts get-iam-policy <compute SA>` shows `roles/iam.serviceAccountTokenCreator` for `service-<number>@gcp-sa-aiplatform-re…`, with no condition. The other member there is the owner's own account, from m6-director local signing. The project policy gains no token-creator binding for that agent.
  - **Attempt 3** (redeploy) printed "UPDATING", granted (idempotent) and updated in place in **224.4 s**: same ID, `config.yaml` byte-identical, still exactly one membership for the agent.
- [x] 7.5 Run 1 (owner D2; about 3 images, up to 9): `uv run run_campaign.py "<one-line brief>"`. Verify:
  - the session ID is printed;
  - FINAL is complete;
  - `Generated Images (links expire 24 h after the run):` appears, and every link returns 200 (K24);
  - no `review failed` (the [R] read);
  - the approved images are inspected by eye right after the run.
  
  Record the timing and the billed image count.
  **Record (2026-12-09).**
  - **Attempt 1** failed in 2.1 s, before any request reached the Director (nothing billed): `AssertionError: assert self._connector is not None` in the genai aiohttp client. `_remote.connect()` dropped its `vertexai.Client` after fetching the engine, and `Client.__del__` closed the session on the running loop. The fake-client tests could not see it.
    - **Fix:** `connect()` keeps the client for the process's life (`_CLIENTS`). A regression test fails if the client is collected; it was checked to fail with the keep-alive disabled.
    - **Free check:** a session was created and deleted on the real engine.
    - The brief also switched from a real brand to a fictional product ("Loopa").
  - **Attempt 2** (`uv run run_campaign.py "Create a complete Instagram campaign for: Product: Loopa, a reusable glass coffee cup … Budget: $1,000; Timeline: 3 weeks"`) exited 0 in **436.7 s** (7.3 min; the streamQuery cap is 15 min).
    - **Output:** `session: 6891296020232142848` first, then the stream. Tool order: brand_strategist, copywriter, designer, display_image ×3, critic (Posts 10/10 APPROVED, Visuals 6/10 NEEDS_REVISION on caption 2), designer (caption 2 only), display_image, critic (Posts 9/10, Visuals 8/10, approved after 1 round), get_image_links, project_manager.
    - **Billed images: 4** (3 + 1 regenerated).
  - **FINAL:** complete (strategy, captions, visuals, review, Project Timeline). Notion Status: project created, 10 of 10 tasks. There is no "review failed" anywhere, so the Critic read the `gs://` images ([R]).
  - **Links (K24):** "Generated Images (links expire 24 h after the run):" with 3 links, each a V4 signed URL (`X-Goog-Expires=86400`) returning HTTP 200 (PNG 928×1152).
  - **Inspected by eye right after the run:** all three show the "Loopa" cork-band glass cup, with no third-party logos or marks and no electronic devices (D15 holds).
    - Caption 2 (revised): a small coloured badge-like shape shows through the coffee, plus an abstract geometric card with no text. Minor.
    - Caption 3: latte art sits on top of what looks like a closed wooden lid, a physically implausible artefact the Critic did not flag. Noted for the post-demo model trial (D15).
  - **Notion:** run 1's 11 pages were moved to the trash through the API (0 left).
- [x] 7.6 Run 2 (owner D2; about 3 images, up to 9): `uv run cfoundry run -f data/briefs/borderline.md`. Verify:
  - at least one revision round, then APPROVED;
  - the Agent Engine trace link is recorded with the session ID;
  - the links return 200;
  - the approved images are inspected right after.
  
  Record the timing and image count. If it is not APPROVED, record the verdict and raise it with the owner (D5 cap unchanged).
  **Record (2026-12-09), partial; not ticked (awaiting the owner).** `uv run cfoundry run -f data/briefs/borderline.md` (stdin not a terminal, one turn) exited 0 in **389.1 s** (6.5 min).
  - **Output:** `session: 1278684984621662208` first. Tool order: brand_strategist, copywriter, designer, display_image ×3, critic, get_image_links, project_manager. **Billed images: 3** (7 across runs 1 and 2).
  - ✗ **Revision loop not exercised:** the Critic approved on the first pass (All Approved: YES, 8/10, no priority revisions). It praised the copy for keeping to the brief's "Avoid: any health or medical benefit claims" line. So "at least one revision round, then APPROVED" is not met (raised with the owner).
  - ✓ **Links:** "links expire 24 h after the run" header; 3 V4 signed links (`X-Goog-Expires=86400`), all HTTP 200 (PNG 1024×1024). No review failed.
  - **Inspected by eye:** all three show the fictional "Tidewell" tube, with no third-party logos.
    - Caption 1: a garbled pseudo-text line under the name.
    - Caption 3: a flat-lay with a **car key fob**, arguably an electronic device (a borderline D15 slip the Critic did not flag).
  - ✗ **Trace not found:** the Cloud Trace v1 `traces.list` from the run's start returned 0 traces. A second, wider query hit `RESOURCE_EXHAUSTED`, and querying stopped.
    - The engine's env has all four telemetry flags `true`, `cloudtrace` and `telemetry` APIs are enabled, and the engine's stderr shows no exporter error.
    - The app is wrapped in `AdkApp(enable_tracing=True)`. Raised with the owner.
  - **Notion:** run 2's 11 pages were moved to the trash through the API (0 left).
  **D17 (owner):** accept run 1 as the deployed proof of the revision loop (6/10 visuals → one Designer revision → approved); run 2 stands as a borderline brief approved on the first pass. No further spend.
  **D18 investigation (2026-12-09, no images billed):**
  - **What tracing should do:** with `AdkApp(enable_tracing=True)` and `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY=true`, the SDK's `_tracing_enabled()` is true and spans go through an OTLP HTTP exporter to `telemetry.googleapis.com/v1/traces`.
  - **Packages:** all the needed ones are in the locked requirements (`opentelemetry-exporter-otlp-proto-http` 1.38.0 and the rest).
    - Our lock downgrades the base image's OpenTelemetry from 1.45.2 to 1.38.0 (root pin).
    - `opentelemetry-instrumentation-google-genai`, `-httpx` and `-grpc` are absent ("proceeding without … instrumentation"), which only costs span detail.
  - **Platform error at instance start (11:17:04):** the platform's own `/code/app/api/telemetry_utils.py` logged `ERROR: Failed to look up the project's other identifier`, caused by `PERMISSION_DENIED: Cloud Resource Manager API has not been used in project … or it is disabled`. `cloudresourcemanager.googleapis.com` is confirmed not enabled.
  - **Result:** Cloud Trace holds 1 trace in the last 4 h (a Cloud Run `/.well-known/agent.json` request) and none from the engine. No exporter error was logged.
  **D19 (owner): enable the Cloud Resource Manager API and test.**
  - `cloudresourcemanager.googleapis.com` was enabled, then the Director redeployed (update in place, 218.3 s, same ID, `config.yaml` unchanged).
  - The startup error "Failed to look up the project's other identifier" is gone; only the optional-instrumentation warnings remain.
  - One text-only turn (`cfoundry run -b "… Do not call any specialist."`, session `22462163562004480`) answered with no tool calls and no images.
  - **The hypothesis was wrong.** The `serviceruntime` request-count metric for `telemetry.googleapis.com` shows `TraceService.Export` returning **200** throughout, including during run 1 (11:53–11:59 UTC) and run 2 (12:00–12:06), before the API was enabled. There were 42 trace exports and 31 log exports in 3 h.
  - **So the spans reached Cloud Trace all along.** The legacy Cloud Trace v1 `traces.list` API, used for the check, does not return spans ingested through the OTLP telemetry API; they are viewed in Trace Explorer.
  - Enabling the API stays: it removes a platform startup error, and it is added to the prerequisites.
  - **Trace link for run 2** (session `1278684984621662208`, 12:00–12:07 UTC): Trace Explorer, <https://console.cloud.google.com/traces/explorer?project=campaign-foundry-txo357>, filtered to that window. Visibility is confirmed by the owner in the console.
  - ✓ **Owner confirmed (2026-12-09):** the Director's spans show in Trace Explorer. 7.6 is ticked with D17 (revision loop shown by run 1).
- [x] 7.7 Teardown: `bash deploy/teardown_gcp.sh --dry-run`, then the real teardown. Verify:
  - `gcloud run services list`, the Agent Engine list and `gcloud storage buckets list` show the services, engine, staging and run-sources buckets gone;
  - the images bucket is still there;
  - both IAM bindings are gone;
  - any Notion pages from runs 1 and 2 are trashed.
  **Record (2026-12-09).**
  - **Dry run:** `bash deploy/teardown_gcp.sh --dry-run` listed the 5 services, the Artifact Registry repo, the staging and run-sources buckets, "Images bucket … kept", both bindings under "IAM bindings (would remove)", the 3 secrets and the engine.
  - **Real teardown:** `yes` was piped to the confirmation. Exit 0 in **58.5 s**. Both bindings came back "✓ Removed", and every resource "✓ Deleted"; the summary reads "Images bucket: … kept".
  - **Independent checks afterwards:**
    - `gcloud run services list`: 0 services;
    - `reasoningEngines` list (REST): 0 engines;
    - `gcloud storage buckets list`: only `campaign-foundry-txo357-campaign-images`, holding 7 objects (the 7 billed images of runs 1 and 2);
    - Artifact Registry repos in us-central1: 0;
    - Notion secrets: 0;
    - the signing SA's policy has 0 members from `gcp-sa-aiplatform-re`; the owner's own token-creator membership is untouched;
    - the bucket's policy has no `objectViewer` for the Vertex AI service agent.
  - **Notion:** the pages from 7.3 (×2) and runs 1 and 2 were already moved to the trash (0 left each time).
  - **Total billed images in group 7: 7** (planned up to 18).

## 8. Deploy guide and demo script (design D10 results, [AB], [X])

These are written after group 7 because they use its measured timings and recorded commands.

- [x] 8.1 Write `docs/how-to-guide/how-to-deploy-campaign-foundry.md`: prerequisites, locking, deploy (specialists, Director, `--only`, `--new`), status by card fetch, running (`run_campaign.py`, `cfoundry run`, `--dry-run`), costs and timings from 7.1/7.5/7.6, teardown (`--include-bucket`), troubleshooting (the §9.5 table, the grant errors), and a "where to look" section (session ID, trace, Cloud Run logs). Verify:
  - every command in the guide was run in groups 4–7;
  - its links resolve;
  - any diagram is PlantUML `.puml` + `.png` (skin rose).
- [x] 8.2 Write the demo script (`docs/how-to-guide/demo-script.md`): the order of the screens (FINAL, trace, Cloud Run logs), what to say about the architecture while run 2 runs, and the warm-up step. Verify: the owner can follow it from the recorded commands, and its links resolve.
- [x] 8.3 Update the README ("Works today", the deployed path, both new guides in the Documentation table, the M6 line), the CLI index, and `project_context.md` §10. Verify:
  - every guide in `docs/how-to-guide/` is linked from the README (the check used after `m6-director`);
  - `uv run pytest -q` and `openspec validate m6-deploy --strict` pass.

**Records (2026-12-09), group 8:**
- **Guides written:** `docs/how-to-guide/how-to-deploy-campaign-foundry.md` (11 sections, with group 7's measured timings and findings) and `docs/how-to-guide/demo-script.md` (warm-up, a timed talk track, the screens in order, the fallbacks).
- **Commands:** every command in both was run in groups 4–7. The two added forms were run on 2026-12-09:
  - the card loop, through `eval "$(uv run python -m campaign_foundry.config --export)"`, resolved all five URLs (404 after the teardown, as expected);
  - `gcloud services enable` was run for `cloudresourcemanager`; `telemetry` and `cloudtrace` were already enabled.
- **Diagram:** the deploy guide reuses the existing PlantUML `06-deployment.puml/.png` (skin rose); no new diagram.
- **Links:** a relative-link and anchor check found 0 bad links in both new guides. The four external doc URLs return 200 (console links need a sign-in and were not fetched).
- **8.3 updates:** the README (status, the M6 row, "Works today", "Not yet", the Documentation table), the CLI index (guide links on the two run rows; working equivalents for `deploy`, `card` / `status`, `teardown`), `project_context.md` §10 M6, plus the stale status lines in the Director and setup guides.
- **README check:** every guide in `docs/how-to-guide/` is linked from the README. The checker's one hit, `[concept](link)` in the Director guide, is a format example from before this change.
- **Final checks:** `uv run pytest -q`: 521 passed; `openspec validate m6-deploy --strict`: valid.

## Workflow follow-up

- The owner reviews and commits.
- Archive `m6-deploy` (spec sync: `creative-director` and `settings-and-deploy` deltas).
- Then create `m6-cli` from the explore doc ([AA], [AC]).
