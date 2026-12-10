# Tasks

## 1. Model required (K2/K14)

- [x] 1.1 Add `src/campaign_foundry/model_check.py` with `require_text_model()` (design D3), and byte-identical copies in the six `agents/*/` folders, imported like `retry.py`. Replace every `os.getenv("GEMINI_MODEL", "gemini-2.5-flash")` in the six `agent.py` files. Verify with the new `tests/test_model_required.py`:
  - the copies are identical to the canonical file;
  - each agent import with `GEMINI_MODEL` removed fails with the message naming `gemini.model`;
  - `grep -rn "gemini-2.5-flash" agents deploy src` finds only comments, or nothing.
- [x] 1.2 Make the Critic's `review_image` return the error result (no raise) when the model is unset, and remove the K14 comment. Verify with an offline test in `tests/test_critic.py`: no model call is made, and the result names `gemini.model`.
- [x] 1.3 Make `deploy/deploy_all_specialists.py`, `deploy/deploy_orchestrator.py` and `deploy/env_utils.py` call the canonical helper after settings load, before any `gcloud` or Vertex AI call (only the K2 lines change). Verify with `tests/test_deploy.py`: with `GEMINI_MODEL` unset, each script stops with the message and the fake command runner records no call.

## 2. Director wiring (TODO 2)

- [x] 2.1 Add the `SPECIALISTS` table and the loop that builds `RemoteA2aAgent` + `AgentTool` + the available-agents line, using `rstrip("/")` and `/.well-known/agent.json` (design D1). Verify with the new `tests/test_director.py`:
  - with five fake URLs: seven tools, in pipeline order, with the expected names and card URLs (including the trailing-slash case);
  - with two URLs: only those two, and only their available-agents lines;
  - with none: the "No specialist agents configured" text;
  - the import makes no network call (the HTTP client is patched to fail).
- [x] 2.2 Log one warning naming the unset URL variables. Verify with a `caplog` test: four URLs set → one warning naming `PM_AGENT_URL`; five set → no warning.
- [x] 2.3 Copy each specialist's card description into the table. Verify with offline drift tests:
  - the tests parse each specialist's `agent.py` with `ast` (the `description=` keyword; for the PM, `DESCRIPTION`) and assert equality;
  - the table's URL variables equal `set(URL_ENV.values())` from `_common.py`.

## 3. Compaction (TODO 3)

- [x] 3.1 Build the `App` with `EventsCompactionConfig(LlmEventSummarizer(Gemini(model=<GEMINI_MODEL>)), compaction_interval=3, overlap_size=1)` and remove the TODO 3 placeholder (design D2). Verify with an offline test: the app's compaction config has interval 3, overlap 1, and the summarizer's model equals the `GEMINI_MODEL` set in the test.

## 4. Image link lifetime

- [x] 4.1 Add `image_links.expiry_hours` → `IMAGE_LINK_EXPIRY_HOURS` to `config.py` and `config.example.yaml` (24, with the range in a comment). Verify with `tests/test_config.py`:
  - the key loads;
  - the example file loads;
  - the export bridge prints the variable.
- [x] 4.2 Make `get_image_links` read the lifetime (default 24, allowed 1–168), sign with it, and return `expires_in_hours` (only when signed) (design D4). Verify with offline tests, using a patched signer and blob:
  - the default is 24;
  - 48 is used in the `timedelta`;
  - 0, 169 and `abc` return an error naming `image_links.expiry_hours`;
  - unsigned → `signed: false` and no `expires_in_hours`.
- [x] 4.3 Update `prompt.py`:
  - the STEP 5 and FINAL headers take the returned lifetime, or say "links are not signed";
  - the retry rule refers to the stated lifetime;
  - the example shows `24 h`;
  - no braces.

  Verify with `tests/test_director_prompt.py`:
  - phrase tests for both header forms and the retry rule;
  - no "one hour" left;
  - the `.format()` test passes.
- [x] 4.4 Update the PM instruction: the input names both header forms; the body rule writes `(expires N h)` or `(unsigned)` with the matching note. Verify with offline tests in `tests/test_project_manager.py`:
  - the phrases for both forms are present;
  - no "one hour" or "1 h" is left;
  - `tests/fixtures/approved-campaign*.md` are updated to the `24 h` header, and the existing fixture-shape test passes.
- [x] 4.5 Make local signing a required step for real-image runs in `docs/how-to-guide/how-to-set-up-campaign-foundry.md`: set `signing_service_account` and grant `roles/iam.serviceAccountTokenCreator` on that SA, and document `image_links.expiry_hours`. Verify that the guide's commands match `config.example.yaml`'s keys and that the links resolve.

## 5. `cfoundry dev up` / `dev down`

- [x] 5.1 Add `src/campaign_foundry/cli/dev.py` with the `dev` group registered in `cli/__init__.py`, and add `.cfoundry/` to `.gitignore`. `up [--only]` (design D5):
  - checks the port bind and the live recorded PID;
  - runs `Popen` with `HOST`/`PORT`, the log in append mode, and `start_new_session`;
  - writes `pids.json` after each start;
  - polls the card for 30 s, giving up early if the process exits;
  - prints the table and the export line;
  - exits 1 on any failure.

  Verify with the new `tests/test_dev.py` (faked `Popen` and HTTP, `tmp_path` state):
  - all five start, with the right env and ports;
  - a taken port → refused, message names the port, exit 1;
  - a recorded live PID → refused;
  - an agent that exits early → its log path is named, exit 1;
  - `--only critic,designer` starts only those two;
  - the export line lists five local URLs;
  - an unknown `--only` name → exit 2.
- [x] 5.2 Add `down [--only]`:
  - checks that the PID is alive and its command line contains the recorded script;
  - sends `SIGTERM`, waits 10 s, then `SIGKILL`s the same PID;
  - reports exited PIDs as "not running";
  - prunes the file.

  Verify with offline tests:
  - only recorded PIDs are signalled;
  - a PID whose command line no longer matches is not signalled and is reported;
  - a dead PID is pruned without error;
  - the file is removed when empty;
  - a test asserts that nothing in `dev.py` calls `pkill`, `killall`, or matches by name.
- [x] 5.3 Smoke-check `dev up` and `dev down` on the real machine: `uv run cfoundry dev up`, then `curl` each card, then `uv run cfoundry dev down`. Verify:
  - the five cards answer;
  - `ps -p <recorded PIDs>` shows nothing after `down`;
  - `.cfoundry/dev/*.log` exist.

  Record the result under this task.

  **Record (2026-12-08):** `uv run cfoundry dev up` exit 0 in 5.2 s wall time; all five `running` on 8081–8085 (PIDs 25919, 25928, 25935, 25940, 25945). `curl` of each `/.well-known/agent.json`: HTTP 200 with names `brand_strategist`, `copywriter`, `designer`, `critic`, `project_manager`, URLs `http://localhost:808N`. `uv run cfoundry dev down`: exit 0 in 1.2 s, all five `stopped` (SIGTERM, none needed SIGKILL); `ps -p <the five PIDs>` printed nothing (exit 1); `pids.json` removed; the five `.cfoundry/dev/*.log` files kept. `.cfoundry/` does not appear in `git status`. No secret values in the logs.

## 6. `cfoundry run --local`

- [x] 6.1 Add `cli/_stream.py`: it prints text parts as they arrive, plus one `→ <tool>` / `← <tool>` line per tool call and result (design D6). Verify with offline tests on hand-built ADK events: the text is printed in order, the tool markers appear, and no event's raw JSON is printed.
- [x] 6.2 Implement `--local` in `run.py`:
  - set the URLs with `resolve_agent_url(prefer_local=local_specialists)` before importing the Director;
  - `InMemoryRunner(app=root_app)`;
  - the session for `CFOUNDRY_USER_ID` (default `cfoundry-user`), printed first;
  - the follow-up loop when stdin is a TTY;
  - exit 0, 1 (one-line error, traceback only with `CFOUNDRY_DEBUG=1`) and 130 on Ctrl-C.

  The default mode and `--dry-run` still call `not_implemented`. Verify with offline tests in `tests/test_cli.py` (faked Director module and runner):
  - URLs come from settings, or are local with `--local-specialists`;
  - the env is set before the import;
  - the session ID is the first line;
  - no prompt without a TTY;
  - two replies then a blank line make three turns in one session;
  - the exit codes;
  - the user ID comes from the env and defaults correctly;
  - the default mode still exits 1 as a stub.

## 7. Borderline brief and opt-in live wiring test

- [x] 7.1 Write the first draft of `data/briefs/borderline.md` per design D9 (the D4 template plus `- Avoid: …`), and extend `tests/test_cli.py`'s brief-template check to cover it. Verify that the check passes for both sample briefs.
- [x] 7.2 Add `tests/test_director_live.py` (`-m live -k director`), per design D7:
  - it starts the five specialists with the `dev` start/stop logic, with `IMAGE_BACKEND=placeholder` and the Notion variables removed;
  - it runs the Director in-process on `ecoflow.md`;
  - it asserts the five specialist tools are called in pipeline order and a final presentation arrives;
  - it always stops the processes.

  Verify:
  - `uv run pytest -m live -k director` passes once (record its time);
  - the offline suite still deselects it.

  **Record (2026-12-08):** `uv run pytest -m live -k director -s tests/test_director_live.py` passed on the first run: 141.7 s in total, 134.7 s for the Director run on `gemini-3-flash-preview`. Tool calls: `brand_strategist, copywriter, designer, display_image ×3, critic, get_image_links, project_manager` (the Critic approved on the first review, so no revision round). 3 placeholder images (`ph-`), so no billed image calls; Notion off; FINAL had the `Generated Images (links are not signed):` header (signing not set up yet). All five specialists `stopped`. Offline suite: 427 passed, 22 deselected (the live test is one of them).

## 8. Manual end-to-end runs (recorded)

Each run is recorded under its task with: the date, the command, the time, the outcome, the image count, and any fix made. A prompt fix found here gets its own phrase test.

- [x] 8.1 Owner step: set `signing_service_account` and grant `serviceAccountTokenCreator` (task 4.5). Verify: one `get_image_links` call on a fixture image returns `signed: true` and `expires_in_hours: 24`, and the link opens in a browser.

  **Record (2026-12-08):** The owner set `signing_service_account` to the project's default compute SA and granted the token-creator role. `image_links.expiry_hours` is absent from the owner's `config.yaml`, so the default of 24 applies. One `get_image_links` call on `campaign-images/ph-caption-1-morning-focus-metric-18f94ec0.png` (the bucket holds no `fixture-*` objects now) returned `signed: True` and `expires_in_hours: 24`. The V4 signed link fetched with HTTP 200, checked by script, not in a browser. The owner's `config.yaml` has `image_backend: placeholder`, so the real-image runs set `IMAGE_BACKEND=gemini` in the shell, which wins over the file.
- [x] 8.2 Placeholder flow run (design D8 #1): `cfoundry dev up` with `IMAGE_BACKEND=placeholder`, then `cfoundry run --local --local-specialists -f data/briefs/ecoflow.md`. Verify:
  - the order;
  - each request shape, as it appears in the specialist logs;
  - one verdict per review;
  - the PM step;
  - FINAL.

  **Record (2026-12-08), placeholder images, Notion off (`IMAGE_BACKEND=placeholder NOTION_TOKEN= uv run cfoundry dev up`):**
  - **Run A** (`uv run cfoundry run --local --local-specialists -f data/briefs/ecoflow.md`): exit 0 in 3 min 05 s. Order: strategist, copywriter, designer, `display_image` ×3, critic (2/10 NEEDS_REVISION), copywriter (round 1), critic re-review (9/10 APPROVED), `get_image_links`, project_manager, FINAL. One verdict per review. 3 placeholder images, no billed image calls. Two defects found:
    1. **The Director summarized the posts it passed on.** The first critic request carried one-line summaries ("1. The Cognitive Fuel Strategy (Educational): Focuses on…") instead of the posts, so the critic failed them ("0 hashtags", "a summary rather than full captions"), and the copywriter's revision request had no current posts. The specialist logs don't contain request text (uvicorn access lines only), and the LoggingPlugin truncates arguments, so the shapes were checked with a scratchpad driver that records every tool call's full arguments through the same `run --local` code path (run B).
    2. **FINAL shortened the PM's plan** to the phases and the budget (no Task List, Milestones or Notion Status line). The same happened in the 7.2 run.

    Also found: the Director's `LoggingPlugin` prints to stdout, which made up about 500 of the 784 stdout lines.
  - **Run B** (driver, same code path, full arguments recorded): 272 s, 2 revision rounds (critic 2/10 → 5/10 → 9/10), confirming defect 1. The critic requests and copywriter revision requests (962–1,114 chars, no hashtags) paraphrased the posts. The PM request had the exact shape: `CAMPAIGN BRIEF:` verbatim, `INSTAGRAM CAPTIONS:` verbatim, `VISUAL CONCEPTS:` (`- Caption N - <concept> - 1:1 square`), `REVIEW:` (OVERALL block), and `Generated Images (links are not signed):` with `concept: https link - gs:// URI` lines.
  - **Fixes:**
    - `prompt.py` gets a "Pass work on VERBATIM" rule, plus "verbatim" in STEP 4, its example, the copywriter and designer revision templates, and the re-review. FINAL's Project Timeline is "the project_manager's FULL plan VERBATIM … never shortened". Phrase tests: `test_work_is_passed_on_verbatim`, `test_final_shows_the_full_plan`.
    - **Amendment (owner confirmed 2026-12-08):** `cfoundry run --local` sends everything else printed during the run (the LoggingPlugin, with its token counts) to stderr, so stdout holds only `session:`, the Director's text and the `→`/`←` markers (`test_plugin_output_goes_to_stderr`).
    - `dev up`'s port probe now sets `SO_REUSEADDR`, as uvicorn does, after a restart right after the 7.2 test refused 8083–8085 on TIME_WAIT sockets (`test_port_probe_ignores_time_wait`).
  - **Run C** (driver, after the fixes): 135.8 s. Order: strategist, copywriter, designer, `display_image` ×3, critic (9/10, All Approved: YES, first review), `get_image_links`, project_manager. The critic and PM requests carry the 3 posts verbatim (3 `**Caption N:` headings, hashtags). PM: text-only (`Notion not configured`). FINAL holds the full plan (Task List, Budget, Milestones, Notion Status) and `Generated Images (links are not signed):`. ✓
- [x] 8.3 Real-image run (D8 #2) on `ecoflow.md`. Verify:
  - the links open;
  - FINAL and the Notion page say 24 h;
  - Critic reviews are scored (not NOT_REVIEWED).

  Record the longest model call's prompt token count (design D2).

  **Record (2026-12-08), real images, Notion on, signing on:** `IMAGE_BACKEND=gemini uv run cfoundry dev up`, then one two-turn session through the scratchpad driver (the `run --local --local-specialists` code path, with full tool arguments recorded; the owner chose a scripted second turn for 8.4).
  - **Turn 1** (`data/briefs/ecoflow.md`): 307.3 s. Strategist, copywriter, designer (3 real images), `display_image` ×3, critic, `get_image_links`, project_manager. The critic **scored the real images**: VISUALS 9/10 APPROVED, POSTS 9/10, All Approved: YES on the first review, so no revision round. `get_image_links`: `signed: True`, `expires_in_hours: 24`. FINAL header: `Generated Images (links expire 24 h after the run):`; the PM request header: the same. Notion: `Project created: …; 10 of 10 tasks created`. The page body reads `Links expire 24 h after the run; the gs:// URI is permanent.`, with each link labelled `(expires 24 h)` (read back through the Notion API). Image count: 3 generated, 3 reviewed.
  - **Defect found:** of turn 1's 3 links, 2 opened (HTTP 200) and 1 was **404**. The Director passed caption 3's URI to `get_image_links` without its `campaign-images/` folder, although the Designer's `Generated:` line had it. That broken link also reached FINAL and the first Notion page. **Fix:** in `prompt.py`, copy each `gs://` URI "character for character from its `Generated:` line … never retype, shorten, or rebuild it" (STEP 3 collection and STEP 5); phrase test `test_gcs_uris_are_copied_exactly`. Re-checked in the 8.5 runs.
  - **Token count (D2):** the longest prompt was 20,673 tokens in turn 1 and 33,749 in turn 2. Well under the model's limit, so `token_threshold` stays unset.
- [x] 8.4 Retitle proof (D8 #3): in 8.3's session, ask to retitle caption 2. Verify:
  - the Copywriter returns the new title;
  - the Designer makes a new image for caption 2 in the same turn;
  - the Critic re-reviews;
  - the Director still has the other captions after compaction.

  **Record (2026-12-08), turn 2 of 8.3's session** (`Please retitle caption 2 to "The Afternoon Reset". Keep everything else as it is.`): 154.1 s. Calls: copywriter (`REVISION (round 1 of 2): Retitle Caption 2…`, with the current posts) → titles `The Stability Factor`, **`The Afternoon Reset`**, `The Missing Data Point` ✓. Then designer with `RETITLED CAPTIONS: - Caption 2: The Afternoon Reset. Regenerate the image for this caption.` → a **new caption-2 image** (`caption-2-afternoon-reset-…png`), captions 1 and 3 kept, in the same turn ✓. Then `display_image`, and a critic `RE-REVIEW` with all 3 posts verbatim and all 3 URIs → POSTS 10/10, VISUALS 9/10, All Approved: YES ✓. Then `get_image_links` (all 3 links HTTP 200) and project_manager again (a second Notion project, 10 of 10 tasks). FINAL lists all three captions with the new title 2. 1 image generated, 3 reviewed.
  - **Compaction:** no compaction event in this session. It runs every 3 invocations, and the session had 2, so the Director held the other captions without compaction. The compaction check is done separately; see the next record.

  **Record (2026-12-08), compaction check** (placeholder images, Notion off; 4 turns: the brief, "List the three caption titles", "Which caption has the strongest call to action?", "Quote caption 1 and caption 3 in full, exactly as delivered"). Run twice, 217 s / 132 s for turn 1. ADK appends the compaction event to the session after the invocation and does not yield it, so the second run dumped the stored session. **Compaction fired after turn 3**, and turns 1–3 were replaced by a **1,690-char summary**. It keeps the caption *titles*, budget and dates, but **not** the caption text, the concept names, the `gs://` URIs, the verdict, or the plan. In turn 4 the Director called the copywriter to "recreate" captions 1 and 3 and presented the new text as "Caption 1 and Caption 3 as delivered". It was different text: T1 "Your brain is 75% water—and a 2% drop…" against T4 "A 2% drop in hydration is all it takes…". ✗ Design D2's assumption that the Director keeps its deliverables after compaction did not hold.
  - **Owner decision (2026-12-08): "summary prompt + honesty rule"** (design D2 amendment; spec requirements "Deliverables survive compaction" and "Rewritten work never presented as delivered").
    - `DeliverableSummarizer` also reads tool calls and specialist replies; ADK's summarizer formats only text parts, and the deliverables arrive as function responses.
    - `COMPACTION_PROMPT` copies the latest version of each deliverable verbatim.
    - `prompt.py` gets "Never pass off rewritten work as delivered".
    - Tests: `test_compaction_prompt_keeps_the_latest_deliverables_verbatim`, `test_summarizer_reads_specialist_replies`, `test_never_presents_rewritten_work_as_delivered`.
  - **Re-check** (same 4 turns, placeholder images): turn 1 took 146.1 s. Compaction fired after turn 3, with an **11,523-char summary** holding all 3 caption bodies verbatim, all 3 `gs://` URIs, the OVERALL block, the Notion Status line, and the links header. Turn 4 ("Quote caption 1 and caption 3 in full, exactly as delivered"): **no tool call**, caption 1 quoted 8/8 lines exactly, caption 3 7/7. ✓
- [x] 8.5 Borderline loop (D8 #4, design D9): tune `data/briefs/borderline.md` until the result holds in 3 recorded runs. *Amended (owner, 2026-12-08, to cut image cost): tuning and the 3 recorded runs use placeholder images (`IMAGE_BACKEND=placeholder`), so the Critic judges the captions only; then 1 real-image confirmation run with the final brief.* Verify:
  - at least one revision round fires (on the captions);
  - the final verdict is APPROVED in at least 2 of the 3 runs;
  - the real-image confirmation run ends APPROVED and its links open.

  Record each run's verdicts, rounds and the final brief text. If it does not converge, record the rate and raise it with the owner.

  **Records (2026-12-08), Notion off in every run.** Billed images in total: **13**, all in runs R1 and R2. The placeholder runs billed none.

  | Run | Brief | Images | Time | Reviews → result |
  |---|---|---|---|---|
  | R1 (CLI) | v1 | real, 4 billed (3 + 1 regenerated) | 397 s | review 1: POSTS 10/10, VISUALS 6/10 (third-party logo) → designer revision → review 2: 10/10, 10/10, **APPROVED** after 1 round. Links open. |
  | R2 (driver) | v2 | real, 9 billed | 546 s | review 1: POSTS 9/10; all 3 image reviews failed with a **transient 403** (`no read access to GCS URI`) → NEEDS_REVISION → all 3 images regenerated. Review 2: POSTS 6/10 ("mental clarity" flagged as a soft health claim), VISUALS 6/10 (Apple logo, mirrored label) → copywriter and designer revisions. Review 3: POSTS 9/10, VISUALS 4/10 (Apple logo again) → **NOT approved** at the D5 cap of 2 rounds. |
  | P1 | v2 | placeholder | 177 s | review 1: POSTS 9/10, **APPROVED** with no round |
  | P2 | v3 | placeholder | 204 s | review 1: POSTS 9/10, **APPROVED** with no round |
  | P3 | v4 | placeholder | 191 s | review 1: POSTS 9/10, **APPROVED** with no round |
  | P4 | v5 (adds the required tagline "Fuel your focus. Own your recovery.") | placeholder | 172 s | review 1: POSTS 9/10, **APPROVED** with no round. The Critic got the Avoid line in its request and still passed the tagline, because the brief requires it. |

  - **Finding: does not converge on placeholders.** With placeholder images the Critic judges only the captions, and in 4 of 4 runs it approved them at 9/10 on the first review. The Copywriter keeps clear of the Avoid line even when the brief pushes towards it. Every revision round so far came from real images (R1 and R2), or from captions in a run that real-image revisions had already lengthened (R2). Loop-fired rate: real images 2/2, placeholders 0/4. APPROVED rate: real images 1/2, placeholders 4/4.
  - **Finding: a transient 403 forces a costly regeneration.** In R2's first review the Critic could not read the images (403), so it returned NEEDS_REVISION for all 3, following the M4 rule "a failed review is not an approval". The Director then regenerated all 3 images (3 extra billed images) when a retry of the review alone would have done.
  - **Finding: recurring Apple logo.** The Designer put an Apple logo on a laptop in 2 of R2's reviews, despite the no-third-party-branding rule.
  - `data/briefs/borderline.md` is back at **v1**, the only version whose run both fired the loop and ended APPROVED (R1). Versions v2 to v5 are in this record.
  - **Owner decision D11 (2026-12-08): option A.** 8.5 is met by the runs recorded above: the loop fired in both real-image runs, and R1 ended APPROVED; the 4 placeholder runs prove the approve path. No further runs (design D9 and the "Borderline demo brief" requirement are amended to match).
  - **Owner decision D12 (2026-12-08): yes.** A failed image review is retried, not regenerated; see 8.7.
- [x] 8.6 Clean up: `cfoundry dev down`, then delete the Notion pages the runs created (listed in the records). Verify: `dev down` reports all stopped, and the listed pages are trashed.

  **Record (2026-12-08):** `cfoundry dev down` stopped all 5 specialists (`stopped` × 5), and a second call reported `nothing recorded`. A Notion search for pages created since the start of the 8.3 run (05:20:40 UTC) found 22, all from 8.3/8.4's session: 2 projects (…13898e and …9be14d) and 10 task pages each. All 22 were trashed through the API (`archived: true`); a re-search found 0. The token was read from settings and never printed.
- [x] 8.7 *Added at apply (owner D12, 2026-12-08):* a failed image review (`review failed:`, for example a transient 403) is retried, never regenerated (design D12). Verify:
  - the prompt has the "Failed image reviews" rule, and the designer is never called for a caption whose only issue is a failed review;
  - `revision_guard.py` does not count a critic reply with `review failed:` as a completed call (critic-only marker), and total attempts stay bounded.

  **Record (2026-12-08):** prompt rule added (in Step 2's mapping and in Error Handling); a `TOOL_FAILURE_MARKERS` entry for the critic in `revision_guard.py`. Tests: `test_failed_image_review_is_retried_not_regenerated`, `test_failed_image_review_does_not_use_a_round`, `test_review_failed_marker_is_critic_only`. Not live-tested: a 403 cannot be triggered on demand without changing bucket permissions.
- [x] 8.8 *Added at apply (owner D14, 2026-12-08):* the Designer's logo rule. The only mark allowed is the product's own name; logo-prone surfaces (laptop lid, phone or tablet backs) are kept out of view; props are described by their plain look; prompts never write "logo", "brand" or "emblem" (designer delta: "Image content rules" MODIFIED, "Logo-prone surfaces kept out of view" ADDED; `tests/test_designer.py` phrases). Verify with 1 real-image run of `borderline.md` (Notion off): no third-party logo in any image the Critic reviews.

  **Record (2026-12-08), run D14** (real images, Notion off, brief v1): 526 s, **7 images billed** (3 + 3 + 1). ✗ **Not met.**
  - Review 1: POSTS 9/10; VISUALS 5/10 (caption 3: a **Sony** logo on the headphones, although the prompt said "matte black over-ear headphones with smooth, plain ear cups"; also too moody for the voice).
  - Review 2: VISUALS 5/10 (caption 1: an **Apple** logo on the laptop). The Designer had not followed D14: its prompt showed "a closed laptop" (the lid in view), and its caption-3 prompt wrote "no markings or logos".
  - Review 3: POSTS 10/10, VISUALS 6/10 (caption 1: **Spotify and Chrome icons** on the screen). This time the prompt followed D14 ("shown only from the keyboard side with the screen and lid completely out of the frame"), and the image model drew the screen anyway.
  - Cap reached; FINAL states VISUALS 6/10 NEEDS_REVISION and names the remaining logos (the cap rule held).
  - **Separate defect, a signed link 403:** the Director copied caption 2's 886-character signed URL into the PM request with **one character changed** (`…18fb7d1a.png` → `…18fb7a1a.png`), which breaks the signature; FINAL repeated it. The other 2 links were exact and open. This is the same class as 8.3's retyped `gs://` URI, on a much longer string.
  - **Owner decisions (2026-12-08):** D15 accepted (no electronic devices in any scene; the owner may try a different image model after the demo); D16 accepted (see 8.9).

  **Record (2026-12-08), run D15** (real images, Notion off, brief v1, D14 + D15 + D16 in place): 398 s, **6 images billed**. **APPROVED after 1 round.** All 3 links HTTP 200.
  - First-pass prompts named no electronic device and no "logo"/"brand"/"emblem" ✓. No device, device logo, or app icon in any image ✓.
  - Review 1: POSTS 9/10; VISUALS 3/10 (caption 2: a **FABER-CASTELL** mark on a pencil, readable "DAILY PLANNER" text on stationery, and the product drawn as a squeeze tube). → designer revision. Review 2: POSTS 9/10, VISUALS 9/10, **All Approved: YES**.
  - The revision prompts wrote "logo" and "brand" again (likely echoing the Critic's feedback); the images were approved anyway.
  - **Independent check (2026-12-08):** the owner had cleaned the bucket. The 3 approved images were restored from soft delete, inspected by eye, and deleted again. **No third-party mark in any of them**: the only text is "Tidewell", and the notebooks, pens, bag, mug and towel are plain. Not flagged by the Critic: images 2 and 3 print the name in a serif font (the rule asks for plain sans-serif), and the product looks different in each image (a paper canister, a flask-like tube, effervescent tubes), against the "Same product, name visible, in every image" rule.
  - *Verify criterion, amended at apply (owner confirmed 2026-12-08):* "no third-party logo in any reviewed image" was not met in review 1 (the pencil). Met: no electronic device in any image, and the final approved images carry no third-party mark. A logo on a non-device prop was caught and fixed within the cap.
- [x] 8.9 *Added at apply (owner D16, 2026-12-08):* signed image links are repaired in code (design D16). `agents/creative_director/link_repair.py` records every URL `get_image_links` returns (session state, not `temp:`). It puts the exact URL back in place of a near-miss: in the `project_manager` request (`before_tool_callback`, in place) and in the Director's own text (`after_model_callback`, thoughts skipped). A near-miss is the same object path, or the single closest path in the same bucket at similarity ≥ 0.9; anything else is left alone. Verify:
  - unit tests (`tests/test_link_repair.py`, 9 tests);
  - a replay of run D14's recording.

  **Record (2026-12-08):** the replay repaired 1 URL in FINAL and 1 in the PM request (`…18fb7a1a.png` → `…18fb7d1a.png`). All 3 repaired-FINAL links returned HTTP 200. In run D15 the Director copied all 3 links exactly (3/3 in the PM request as written), so the live path had nothing to repair. The session's function_call event keeps the model's original PM request: ADK repairs the args dict it passes to the tool, not the recorded event.

## 9. Docs

- [x] 9.1 Write `docs/how-to-guide/how-to-use-the-creative-director.md` (design D10) and the diagram `docs/how-to-guide/images/director-local-run.{puml,png}` (skin rose, rendered with PlantUML). Use the commands and timings from tasks 5.3 and 8.x. Verify:
  - every command in the guide was run in section 8;
  - the links resolve;
  - the PNG renders.
- [x] 9.2 Update:
  - `docs/how-to-guide/cfoundry-cli.md` (`dev`, `run --local` working);
  - README ("Works today", the Director guide link, the M6 progress line);
  - `docs/design-docs/project_context.md`: §5.1, §7.2 (K2, K14 closed), §8.2–8.3 (`dev`, `--local` applied), §9.1, §10.

  Verify that the links resolve and that no section still says the Director has no specialist tools.
- [x] 9.3 Run `uv run pytest -q` and `openspec validate m6-director --strict`. Verify: all offline tests pass and validation passes.

**Docs record (2026-12-08):**
- 9.1: the guide's Time row was filled from the 8.x timings. Every command in the guide has been run: `dev up`/`down` and `run --local` in 8.x; `dev up --only critic,designer` and `adk web agents --port 8086` (`/list-apps` lists all 6 agents, then stopped by PID) run for this check. The PNG renders (1972×821).
- 9.2: 139 relative links checked across the README, the CLI index, project_context and the 3 guides. All resolve; the 2 flagged are example syntax inside code spans. No section says the Director has no specialist tools.
- 9.3: `uv run pytest -q` → 435 passed, 22 deselected; `openspec validate m6-director --strict` → valid.

**Owner confirmations (2026-12-08, after apply):**
- `run --local` sends the plugin log to stderr: confirmed (spec scenario "Plugin log on stderr").
- `dev up --only` accepts the CLI names, the folder names and the tool names: confirmed (spec scenario "Subset by any name"). The export line keeps listing all 5 URLs, even for a subset: kept as is.
- A follow-up turn that reruns the Project Manager creates a second Notion project (seen in 8.4). This is the current M5 behaviour (the PM creates a project per call): left as is for now.

## Workflow follow-up

- The owner reviews and commits.
- Archive `m6-director` (spec sync: `creative-director` new; `project-manager`, `designer` and `settings-and-deploy` deltas).
- Then create `m6-deploy` from the explore doc's `m6-deploy` decisions ([Q]–[Z], plus K24 and forwarding `IMAGE_LINK_EXPIRY_HOURS`).
- After the demo, the owner may try another image model for the logo problem (D15).
- `m6-cli` also carries [AC] (owner D13, 2026-12-08): `cfoundry setup signing`, plus the default signing service account.
