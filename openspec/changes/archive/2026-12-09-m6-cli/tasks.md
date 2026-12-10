# Tasks

## 1. Shared pieces and `cfoundry config` (design D1, D5)

- [x] 1.1 Move brief input (`-b` xor `-f`, `-` = stdin, empty brief = usage error) and agent import from `cli/run.py` into a new `cli/_runner.py`. Add to it the in-process turn helper: `InMemoryRunner`, the final reply text, `--verbose` diagnostics on stderr, and Ctrl-C → exit 130 with no traceback. `run --local` uses the new module. Verify that `uv run pytest -q tests/test_cli.py` passes unchanged (behavior kept), plus new unit tests for the helper: final text returned, diagnostics only with `--verbose`, interrupt → 130.
- [x] 1.2 Record the shell environment in `cli/__init__.py` before settings load, and implement `cfoundry config` (design D5). It prints each `KEY_TO_ENV` setting with its value and source (`shell`, `config.yaml`, `default`, `unset`), then each `.env` key and the three Notion keys as `set` or `not set`. It exits 1 naming `config.example.yaml` when no `config.yaml` is found. Verify with offline tests:
  - a shell value shows source `shell`;
  - a file value shows `config.yaml`;
  - `port_base` with nothing set shows `default`;
  - a `NOTION_TOKEN` sentinel value never appears in stdout or stderr;
  - with no `config.yaml`, it exits 1.
- [x] 1.3 Add a cross-command secrets test: run each implemented command offline with `--verbose` where it exists and sentinel Notion values set, and assert no sentinel appears in the output. Extend the test as each later group lands its commands. Verify that it passes now for `config` and `run --dry-run`.
- [x] 1.4 Docs: in `docs/how-to-guide/cfoundry-cli.md`, document `cfoundry config` with an example output that has masked secrets. Verify that the documented command runs as written: `uv run cfoundry config` exits 0 locally and shows `set` / `not set` for the Notion keys. Check the output yourself; never paste a value into the doc.

## 2. `cfoundry card` and `status` (design D4)

- [x] 2.1 Implement `card <specialist>`:
  - URL from `resolve_agent_url`;
  - fetched with `urllib`, with a 30 s timeout for a remote URL and 5 s for a local one;
  - up = HTTP 200, JSON, and `name` equal to the registered agent name;
  - prints the name, URL, description and skill names;
  - `director` → exit 2 with no network call.

  Verify with an offline HTTP stub server:
  - a good card → exit 0, with all four fields printed;
  - a wrong name → exit 1, naming the URL, the expected name and the name found;
  - connection refused → exit 1, naming the URL;
  - `director` → 2.
- [x] 2.2 Implement `status`:
  - the five cards in parallel threads;
  - an engine lookup through the `_remote` client, only when `agent_engine.id` is set; otherwise the engine row reads `not configured`, which doesn't count as down;
  - one row per item; exit 1 if any checked item is down.

  Verify offline:
  - all up with no engine → exit 0, with `not configured` shown;
  - the Designer down → its row shows the reason, and the command exits 1;
  - the engine set but the faked lookup fails → exit 1;
  - the engine set and found → exit 0.
- [x] 2.3 Docs: `cfoundry-cli.md` documents `card` and `status`. In `how-to-deploy-campaign-foundry.md`, replace the `curl` card loop with `cfoundry status` and remove the "planned for `m6-cli`" note. Verify with `grep -n "planned for .m6-cli" docs/how-to-guide/*.md`: no hit. Run the guide's link check (`linkcheck.py` in the scratchpad, or an equivalent) with no broken anchors.

## 3. `cfoundry deploy` and `teardown` (design D6, D7, owner D21, D22)

- [x] 3.1 Implement `deploy` (design D6):
  - `--agents/-a` (repeatable: `all`, `director`, or a specialist; default `all`) and `--new`;
  - names resolved with `dev.resolve_names` before any import;
  - the scripts loaded by path and their `main(argv)` called: specialists first, then the URLs written to `config.yaml` reloaded into the process environment, then the Director;
  - a `SystemExit(1)` from the specialists stops before the Director.

  Verify with offline tests that stub both `main`s:
  - `-a critic -a copy` → specialists only, with `["--only", "critic,copy"]`;
  - no `--agents` → specialists, then the Director, and the Director sees the URLs written by the stubbed specialist deploy;
  - a specialist failure → the Director is not called, and the command exits 1;
  - `-a director --new` → the Director gets `--new`;
  - `-a critic --new` and an unknown name → exit 2 with no stub called.
- [x] 3.2 Implement `teardown` (design D7, D21):
  - runs `bash deploy/teardown_gcp.sh` with `--dry-run` and `--include-bucket` passed through;
  - `--yes/-y` writes `yes\n` to stdin; otherwise stdin is inherited;
  - the exit code is passed through.

  Verify offline with the fake-`gcloud` `PATH` from `tests/test_teardown.py`:
  - `--dry-run` → exit 0, no delete command, no prompt read;
  - `--yes` → teardown proceeds without input and the bucket is kept;
  - `--yes --include-bucket` → the bucket delete runs;
  - no `--yes` with `no` on stdin → cancelled, exit 0, nothing deleted.
- [x] 3.3 Docs: `cfoundry-cli.md` documents `deploy` and `teardown` with their options. `how-to-deploy-campaign-foundry.md` shows the `cfoundry` command first and keeps the script commands as equivalents. Verify by reading the edited sections, and that `uv run cfoundry deploy --help` and `uv run cfoundry teardown --help` list the documented options.

## 4. Signing: `setup signing` and the `get_image_links` default (design D8, D9, owner D23)

- [x] 4.1 `get_image_links` (design D9):
  - default account `<GOOGLE_CLOUD_PROJECT_NUMBER>-compute@developer.gserviceaccount.com` when no account is configured and the credentials carry none;
  - unsigned when there is no project number;
  - any refresh or signing error → plain links, `signed: false`, and `note: "links are not signed: run cfoundry setup signing"`, with the error logged.

  Verify with offline tests on faked credentials and signer:
  - the default is chosen;
  - a configured account wins;
  - no number → unsigned;
  - a sign error → unsigned with the note, and `status` is `success`;
  - `tests/test_link_repair.py` and the Director prompt tests still pass.
- [x] 4.2 Implement `cfoundry setup signing` (design D8):
  - account and member type from `gcloud config get-value account`;
  - project number from `gcp.project_number`, else `gcloud projects describe`, then written back;
  - the signing account;
  - the grant on that service account only;
  - `signing_service_account` written with `update_config_file`;
  - a `signBlob` test, retried every 10 s for up to 2 minutes, then exit 1 naming `--check`.

  Verify offline with a fake `gcloud` and a faked signer (sleep patched):
  - first setup → exactly one `add-iam-policy-binding` on the service account and none at project level, with `config.yaml` updated;
  - a service-account login → `serviceAccount:` member;
  - the sign fails twice, then succeeds → exit 0;
  - the sign always fails → exit 1 with the `--check` hint, and the binding and config value kept.
- [x] 4.3 Implement `setup signing --check`: steps 1–3, a policy read for the binding, and one test sign. It grants nothing and writes nothing; exit 0 only when signing works. Verify offline: the binding missing → exit 1 with no `add-iam-policy-binding` call and `config.yaml` byte-for-byte unchanged; all good → exit 0.
- [x] 4.4 Docs:
  - the setup guide's Step 13 becomes `cfoundry setup signing`, with the manual `gcloud` commands kept as the equivalent;
  - its troubleshooting row and checklist line name the command;
  - `cfoundry-cli.md` documents `setup signing` and `--check`;
  - project context §5 / [AC] is marked done.
  
  Verify with `grep -n "setup signing" docs/how-to-guide/how-to-set-up-campaign-foundry.md docs/how-to-guide/cfoundry-cli.md`: hits in Step 13, the troubleshooting row, the checklist and the CLI doc.

## 5. Single-agent runners (design D1–D3, D10)

- [x] 5.1 Add `cli/_requests.py` (design D2), with one builder per runner:
  - the brief plus headed upstream texts;
  - Key Strategic Insights only for the Designer;
  - the Critic's full-review shape, with "Captions without an image" from the `--design` blocks;
  - the PM request with `gs://` URIs only.

  Verify with offline tests: each built request parses with the specialist's own request parser or matches its spec example, and the Critic request lists exactly the captions whose design block has no `gs://` URI.
- [x] 5.2 `agent strategist` (`-q` as another name for `-b`; a missing-label warning from `SECTION_LABELS`) and `agent copy` (`--research`; `check_captions` warnings). Verify with the stub runner:
  - stdout is the reply, unadorned;
  - a missing label or a two-caption reply → the stderr warning and exit 0;
  - `-b` with `-f` → exit 2 with no runner created;
  - `-f -` reads stdin.
- [x] 5.3 `agent design`:
  - `--captions`, `--research` and `--download DIR`;
  - `--image-backend` (design D10); per owner D24 it is added to `cfoundry dev up`, not to `run --local`;
  - an empty `GCS_IMAGES_BUCKET` → exit 2;
  - exit 0 when at least one image was made, 1 when none.

  Verify with the stub runner and a fake artifact store:
  - `--download` writes `<slug>.<ext>` files;
  - all `Generated: ERROR` → exit 1;
  - `--image-backend placeholder` sets `IMAGE_BACKEND` before the agent import;
  - `cfoundry dev up --image-backend placeholder` starts the specialists with `IMAGE_BACKEND=placeholder` (faked `Popen`);
  - `cfoundry run` has no `--image-backend` (exit 2 as an unknown option).
- [x] 5.4 `agent critic` (`--captions`, `--design`, `--research`; exit 0/3/1 via `parse_verdict`) and `agent pm` (`--captions`, `--design`, `--verdict`, `--no-notion`, `--plan`; exit 0/1 via `plan_problems`; `--plan` with `--no-notion` → 2). Verify with canned replies:
  - approved → 0, not approved → 3, unreadable → 1;
  - a clean plan → 0;
  - a rejected plan → printed, exit 1;
  - `--no-notion` → the agent is built without Notion tools;
  - `--plan --no-notion` → 2.
- [x] 5.5 `agent director`: model, registered tools with their URLs, and unset URL variables, with no model or network call. Verify offline: with only `CRITIC_AGENT_URL` unset, four tools are listed and the Critic is named; a patched socket raises on any connection attempt and the command still exits 0.
- [x] 5.6 Update `tests/test_cli.py`: remove the stub assertions for every implemented command, keep the registry tests, and extend the 1.3 secrets test to all runners. Verify that `uv run pytest -q` passes in full, that `rg "not_implemented\(" src/campaign_foundry/cli` finds no callers left, and remove the helper if it is unused.
- [x] 5.7 Docs: `cfoundry-cli.md` documents the six runners and a chained example (`strategist` → `copy` → `design` → `critic` → `pm --no-notion`), plus `dev up --image-backend`. Project context §8.2 shows the new options and marks every command done. Verify that `uv run cfoundry agent <name> --help` lists exactly the documented options, for each runner.

**Records (2026-12-09), groups 1–5:**
- Owner D24 (during 5.3): `--image-backend` moved from `run --local` to `cfoundry dev up`. Under `--local` the Director calls the Designer and Critic as separate A2A processes, which a variable in the CLI process doesn't reach. The `creative-director` delta, design D10 and task 5.3 were amended to match.
- Owner D25 (during 1.2): `cfoundry config` also labels sources `.env` and `unset`; the `cli` spec text now lists all five.
- Added in 5.7: the five agent guides' "(Planned)" CLI sections, banners and `[stub]` troubleshooting rows now describe the working commands. The README status now lists the whole CLI. `--plan` also takes `-p`.
- Suite: 604 passed, 22 deselected (live). The CLI and Director tests also pass with stray `GOOGLE_CLOUD_PROJECT_NUMBER`, `SIGNING_SERVICE_ACCOUNT` and `GEMINI_MODEL` values set in the environment. `openspec validate m6-cli --strict` is OK.

## 6. Owner review pause

- [x] 6.1 Stop for the owner's review of groups 1–5 (diff, full offline suite, `openspec validate m6-cli --strict`) before any live check. Verify: the owner's go-ahead is recorded here. **Go-ahead given 2026-12-09** ("Yes, go ahead with group 7").

## 7. Live checks (opt-in, design D11)

- [x] 7.1 Card and status, local and free: `cfoundry dev up`, then `cfoundry card critic` and `cfoundry status` with no URLs configured, then `cfoundry dev down`. Verify and record: five rows up, the engine `not configured`, exit 0; and after `dev down`, `status` exits 1.
- [x] 7.2 Text-only runners on `data/briefs/ecoflow.md`, chained through saved files: `strategist`, `copy`, `critic` (with `--captions` only), and `pm --no-notion`. Verify and record each exit code, the warnings (if any), and the run time. No images and no Notion calls are made.
- [x] 7.3 `agent design` with `--image-backend placeholder`, using the 7.2 captions. Verify and record: three placeholder blocks, exit 0, no image model call.
- [x] 7.4 The one real-image run (owner cap). Announce first: **1 image billed**. Run `agent design` with a one-caption file, the Gemini backend and `--download`, then inspect the image right after. Verify and record: exit 0, one block with a `gs://` URI, and the downloaded file viewed and described.
- [x] 7.5 Signing:
  - run `cfoundry setup signing --check` and record the result;
  - with the owner's confirmation, run `cfoundry setup signing`. It makes one IAM grant on the compute service account only, and it is idempotent if already granted;
  - run `--check` again.

  Verify and record: exit codes, the binding on the service account only (project policy unchanged), `config.yaml` updated, and a signed test link.
- [x] 7.6 Integration: run the full offline suite, `openspec validate m6-cli --strict`, and the docs link check. Update project context §10 (M6 complete, `m6-cli` applied) and §8.2. Verify that all three pass and that §10 shows M6 done.

**Records (2026-12-09), group 7:**
- 7.1: `dev up` started five specialists (image backend `placeholder`, from `config.yaml`). `card critic` exited 0. `status` showed five rows up and the engine `not configured`, exit 0. After `dev down`, everything was down and `status` exited 1. The ports were free.
- 7.2 (EcoFlow brief): `strategist` exited 0 in 18 s (four sections). `copy` exited 0 in 16 s (three captions, no warnings). `critic --captions` exited 0 in 12 s (POSTS 8/10 APPROVED, VISUALS N/A).
  - Defect found and fixed: the first `pm --no-notion` (exit 0, 58 s) still wrote to Notion: one project and 10 tasks. Those 11 pages were moved to the trash through the API.
  - The cause: the agent loads `.env` again at import, which restored the Notion keys the runner had removed. `--no-notion` now sets them empty, and the loader never overrides a set variable. A regression test (`test_pm_no_notion_survives_the_agents_own_settings_load`) fails on the old code.
  - The rerun exited 0 in 12 s, with `Notion Status: Notion not configured - text timeline only`, and created 0 Notion pages (checked through the API).
- 7.3: three `ph-` placeholder blocks with `gs://` URIs, exit 0, 21 s. No image model call was made.
  - Defect found and fixed: `--verbose` printed `-0.0s` for parallel calls of one tool, because start times were keyed by tool name. Each call now keeps its own start (`ToolCall.started`, through the `_now()` seam), with a regression test (`test_parallel_calls_of_one_tool_are_timed_each`).
- 7.4: 1 image billed. Exit 0 in 22 s, one block with a `gs://` URI, and the file saved by `--download`. Viewed: 928×1152 (4:5, as the block states). A matte white steel bottle with "EcoFlow" spelled correctly, on a white desk with a grey notebook, a silver pen and a blurred plant, and no devices. It matches the concept.
- 7.5 `--check`: exit 0. The token-creator role for the user on the default compute SA: yes. `signing_service_account` is set in `config.yaml`, and test signing works. The binding and the setting were already in place from `m6-deploy`.
- 7.5 real `setup signing` (owner confirmed, to prove the command end to end): exit 0 in 1 s. It reported the grant on the compute SA only, wrote `signing_service_account`, and the test signing worked on the first attempt. IAM snapshots taken before and after, ignoring etags, match: the project policy is unchanged, and the SA policy still has its one token-creator binding (already present, so the grant was idempotent). `config.yaml` content is identical. `--check` again: exit 0. A signed test link: `get_image_links` on the 7.4 image returned `signed: true` with `X-Goog-Signature`, and fetching it returned HTTP 200 `image/png`, 1,409,192 bytes, the same size as the downloaded file.
- 7.6: the full suite passed (606 passed, 22 deselected). `openspec validate m6-cli --strict` is OK, and the docs link check found 0 bad links.
  - Project context: the §10 M6 row is Done (with its missing cell separator restored), and §8.2 adds `dev up --image-backend` (D24). The README status shows M6 done.

## Workflow follow-up

- The owner reviews and commits.
- Archive `m6-cli`, syncing `cli` (new) and `creative-director`.
