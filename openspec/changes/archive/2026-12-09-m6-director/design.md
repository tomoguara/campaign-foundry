# Design: `m6-director`

## Context

See `proposal.md` for why. Constraints that shape the approach:

- **Agent packages are self-contained.** The Director deploys to Agent Engine with `extra_packages=["creative_director"]`; each specialist container is built from its own folder. Neither can import `campaign_foundry`. Shared code is copied into each agent folder (the existing pattern: `retry.py`).
- **The Director reads URLs at import.** `create_creative_director()` runs at module import (`root_agent, root_app = …`), so the environment must be set before import (D3 rule 3).
- **ADK 1.31.1 facts:**
  - `RemoteA2aAgent` resolves its card lazily on first use, so building the Director with URLs set makes no network call;
  - `EventsCompactionConfig(summarizer, compaction_interval, overlap_size, …)`;
  - `LlmEventSummarizer(llm=Gemini(model=…))`;
  - `InMemoryRunner(app=…)`.
- **D2 registry.** `src/campaign_foundry/cli/_common.py` holds `URL_ENV`, the local ports and `resolve_agent_url(prefer_local=…)`. `cfoundry run` already validates its options (D3 rules 1–2); execution is a stub.
- **The PM is a separate service.** It cannot read the Director's settings, so anything it must know (the link lifetime) travels in the request.
- **Owner rules:**
  - processes are stopped by PID, never by `pkill -f`;
  - nothing prints `.env` values;
  - tests never load the developer's settings, except live tests;
  - diagrams are PlantUML `.puml` + `.png`.

## Goals / Non-Goals

**Goals**
- The Director calls all five specialists over A2A, locally, with the prompt as it stands.
- One command brings up all five local specialists, and one command runs a campaign in-process.
- Image links open, locally included, and say how long they last everywhere they appear.
- No model name is hardcoded anywhere.

**Non-Goals**
- Any deploy, IAM grant or Agent Engine work. `m6-deploy` also forwards `IMAGE_LINK_EXPIRY_HOURS`; until then the deployed Director would use the default of 24.
- `cfoundry run`'s default mode and `--dry-run` (`m6-deploy`).
- Rewriting the orchestration prompt beyond the link-lifetime wording. A prompt defect found in the manual runs is fixed under section 8 of the tasks and recorded there.
- Calling the `agent *` runners over A2A (`m6-cli`).

## Decisions

### D1. One specialist table in the Director ([D], [E])

`agents/creative_director/agent.py` gets a module-level table: `SPECIALISTS = (Specialist(tool_name, url_env, description, summary_line), …)` in pipeline order. A loop builds:
- a `RemoteA2aAgent(name=tool_name, description=description, agent_card=f"{url.rstrip('/')}/.well-known/agent.json")` for each set URL;
- the matching `AgentTool`;
- the matching available-agents line.

The `summary_line` keeps the starter's one-line role text for the prompt's list. The `description` is the specialist's card description, copied as a string.

- **Drift tests (offline).** These parse each specialist's `agent.py` with `ast` rather than importing it: importing the PM would start its MCP setup, and every import needs a model. The tests read the `description=` keyword, or the PM's `DESCRIPTION` constant, and assert equality. A second test asserts that `{s.url_env for s in SPECIALISTS} == set(URL_ENV.values())`.
- **Missing URLs.** One `logger.warning` lists the unset variable names. The Director still starts; the prompt is unchanged.
- **Card path.** `agent.json` stays. A future a2a-sdk that drops it is caught by `cfoundry card` / `status` (`m6-cli`).
- **Alternatives considered:**
  - The starter's five copy-pasted blocks were rejected: five places to change and no single list for the tests.
  - Importing `URL_ENV` from `campaign_foundry` was rejected: unavailable on Agent Engine.

### D2. Compaction ([F])

```python
App(name="creative_director", root_agent=agent, plugins=[LoggingPlugin()],
    events_compaction_config=EventsCompactionConfig(
        summarizer=LlmEventSummarizer(llm=Gemini(model=model)),
        compaction_interval=3, overlap_size=1))
```

`model` is the same value the Director uses (D3). The manual real-image run (task 8.3) records the prompt token count of the longest model call, read from the `LoggingPlugin` output. A follow-up turn after compaction (task 8.4, the retitle) checks that the Director still has the captions.

`token_threshold` is not set; it is revisited only if a run approaches the model's limit.

**Amendment (2026-12-08, apply task 8.4; owner chose "summary prompt + honesty rule").** The compaction check showed that ADK's default summary kept only the caption titles. After the third message, the Director had captions rewritten and presented them "as delivered". Two causes: the default template asks for a concise summary, and `LlmEventSummarizer` formats only text parts, so it never sees the specialists' replies (function responses). Changes:
- the summarizer is `DeliverableSummarizer`, a subclass of `LlmEventSummarizer` that also formats tool calls (`<author> called <tool>`) and specialist replies (`<tool> returned: <result>`);
- its `prompt_template` is `COMPACTION_PROMPT`, which copies the LATEST version of each deliverable verbatim: the brief, the Key Strategic Insights, the three captions, every designer block (Concept name, Prompt, `Generated:` URI, Format), the last verdict's scores and OVERALL block with the round count, the plan with its Notion Status line, and the image links with their lifetime header. Its only placeholder is `{conversation_history}`;
- `prompt.py` gets the rule "Never pass off rewritten work as delivered": if the exact text is missing, say so and offer to have it produced again.

Interval 3 and overlap 1 are unchanged.

### D3. Model required: one copied helper ([G])

The canonical helper is a new `src/campaign_foundry/model_check.py` with one function:

```python
def require_text_model() -> str:
    """Return GEMINI_MODEL, or raise RuntimeError naming gemini.model / GEMINI_MODEL."""
```

- **Copies.** Byte-identical copies go to `agents/<each of six>/model_check.py`, imported the same way as `retry.py` (relative import, with a direct-execution fallback). `tests/test_model_required.py` asserts that the copies are identical to the canonical file. It also imports each agent with `GEMINI_MODEL` removed and expects the error.
- **Deploy scripts.** `deploy/deploy_all_specialists.py`, `deploy/deploy_orchestrator.py` and `deploy/env_utils.py` call the canonical helper after settings load, before any `gcloud` or Vertex AI call. This edits only the K2 lines; the rest of the deploy work belongs to `m6-deploy`.
- **The Critic's `review_image`.** It returns `{"status": "error", …}` with the same message, keeping the tool contract ("Recovery hints for review failures"), rather than raising inside a tool.
- **Alternative considered:** a shared installable package for the agents. Rejected: it changes five Dockerfiles and the Agent Engine packaging for one function.

### D4. Link lifetime ([L], [N], [K])

**Setting.** `config.py` maps `image_links.expiry_hours` → `IMAGE_LINK_EXPIRY_HOURS`; `config.example.yaml` ships `24` with the range in a comment.

**`get_image_links`:**
- It parses the value: unset or empty means 24; anything that isn't an integer in 1–168 returns an error naming the setting.
- It signs with `timedelta(hours=n)`.
- It returns `{"status": "success", "links": […], "signed": bool, "expires_in_hours": n}`. `expires_in_hours` is omitted when `signed` is false.

**Prompt (`prompt.py`):**
- The STEP 5 header becomes `Generated Images (links expire <expires_in_hours> h after the run):`, or `Generated Images (links are not signed):` when `signed` is false.
- FINAL's image header uses the same wording.
- The retry rule says to refresh the links "if they may have expired (see the lifetime `get_image_links` returned)".
- The example request shows `24 h`. The template contains no braces (`.format()`).

**PM instruction:**
- The input description names both header forms.
- The Generated Images body rule takes N from the header and writes `(expires N h)`; for the unsigned header it writes `(unsigned)` with the unsigned note.
- Existing offline phrase tests in `test_project_manager.py` and `test_director_prompt.py` are updated, and new ones are added for both headers.

**Local signing ([K]).** This is documentation and an owner step only. The setup guide's existing signing section becomes a required step before the real-image run:
- set `signing_service_account` to the compute SA;
- `gcloud iam service-accounts add-iam-policy-binding <SA> --member=user:<you> --role=roles/iam.serviceAccountTokenCreator`.

Task 8.1 confirms `"signed": true` locally.

### D5. `cfoundry dev up` / `dev down` ([M], [O])

There is a new `src/campaign_foundry/cli/dev.py`, a `dev` Typer group registered in `cli/__init__.py`, with the runtime state in `.cfoundry/dev/` (added to `.gitignore`).

**`up [--only a,b]`.** For each selected specialist, in pipeline order:
- **Refuse if:**
  - the PID file already records it with a live process;
  - its port cannot be bound on `127.0.0.1` (a socket bind probe).
- **Start:**
  - `subprocess.Popen([sys.executable, str(agent_dir(name) / "agent.py")], env=os.environ | {"HOST": "127.0.0.1", "PORT": str(port)}, stdout=log, stderr=STDOUT, start_new_session=True)`;
  - the log is opened in append mode at `.cfoundry/dev/<name>.log`.
- **Record:** `{name: {"pid", "port", "script", "started"}}` in `pids.json`, written after each start so a crash midway still records what runs.
- **Wait:** poll `http://127.0.0.1:<port>/.well-known/agent.json` every 0.5 s, up to 30 s, giving up early if the process exits. A failure names the agent and its log path.
- **Print:**
  - a table (agent, port, PID, state);
  - the line `export STRATEGIST_AGENT_URL=http://localhost:8081 …` (local URLs only; no secret);
  - a hint that `cfoundry run --local --local-specialists` needs no export.
- **Exit code:** 1 if any agent failed; the ones that started are left running and recorded.

The child inherits the CLI's already-loaded environment, so `config.yaml` and `.env` apply, and `IMAGE_BACKEND` applies when you set it in the shell. Nothing is echoed.

**`down [--only …]`.** For each recorded entry:
- confirm that the PID is alive and its command line still contains the recorded script path (`ps -o command= -p <pid>`); this guards against a reused PID;
- send `SIGTERM` to that PID only, wait up to 10 s, then `SIGKILL` the same PID;
- report an already-exited PID as "not running";
- drop each stopped entry; remove the file when it is empty.

No process is ever found by name or pattern.

**Alternatives considered:**
- Foreground mode with prefixed output was rejected ([O]): it needs a terminal per session and has no `down`.
- `honcho` / `supervisord` were rejected: a new dependency for five processes.

### D6. `cfoundry run --local` ([M], D3)

`run.py` gains an execution path for `--local`. The default mode and `--dry-run` keep calling `not_implemented` until `m6-deploy`.

1. **URLs.** For each specialist, `os.environ[URL_ENV[n]] = resolve_agent_url(n, prefer_local=local_specialists)`.
2. **Import.** Put `AGENTS_ROOT` on `sys.path` and import `creative_director.agent` (importing after step 1 is required). A missing model fails here with the D3 error → exit 1.
3. **Runner.**
   - `InMemoryRunner(app=root_app)`;
   - create a session for `CFOUNDRY_USER_ID` (default `cfoundry-user`);
   - print `session: <id>` first.
4. **Stream.**
   - A small helper, `cli/_stream.py`, prints the text parts of each event as they arrive, plus a one-line marker per tool call (`→ copywriter`) and per tool result (`← copywriter`).
   - `m6-deploy` reuses the same helper for the Agent Engine stream.
5. **Follow-up.**
   - If `sys.stdin.isatty()`: prompt `reply (blank to quit) >` and send the reply into the same session, until the user enters a blank line.
   - Otherwise: exit after the first turn.
6. **Exit codes.**
   - 0: completed.
   - 1: any exception from the run, printed as one line (`error: …`) with no traceback unless `CFOUNDRY_DEBUG=1`.
   - 2: usage errors (already in place).
   - Ctrl-C exits 130 after a one-line message; locally nothing keeps running server-side.

### D7. Tests ([H])

**Offline** (`tests/test_director.py`, `tests/test_dev.py`, `tests/test_model_required.py`, plus updates):
- **Registry and wiring.**
  - Import the Director with five fake URLs and a model, then assert the tool names, the card URLs (including the trailing-slash case), and the available-agents text.
  - Partial and no-URL cases, with the warning.
  - Description drift, and `URL_ENV` agreement.
- **Compaction.** Assert the config values and the summarizer model.
- **Lifetime.**
  - Range parsing, the result shape and the error.
  - Prompt and PM phrase tests for both headers.
  - The `.format()` check stays.
- **`dev`.**
  - `Popen` and the card polling are faked.
  - Tests cover:
    - the port taken;
    - a stale PID file;
    - a timeout naming the log;
    - `--only`;
    - `down` stopping by PID only (it refuses a PID whose command line no longer matches);
    - the export line.
- **`run --local`.**
  - The Director import and the runner are faked.
  - Tests cover:
    - URL resolution with and without `--local-specialists`;
    - the session ID printed first;
    - no prompt without a TTY;
    - the exit codes;
    - `CFOUNDRY_USER_ID`.
- **Isolation.** Every test uses `monkeypatch` for the environment and `tmp_path` for `.cfoundry/`, and never loads the developer's settings.

**Opt-in live** (`-m live -k director`, `tests/test_director_live.py`):
- A fixture runs `dev up` logic with `IMAGE_BACKEND=placeholder`, so the Designer makes `ph-` images and the Critic skips them; it tears down with `dev down` logic.
- The test runs the Director in-process on `data/briefs/ecoflow.md`.
- It asserts that the five specialist tools are called in pipeline order and that a final presentation arrives.
- No images are generated. Notion is not configured for the test (the Notion variables are removed from the specialists' environment), so the PM runs text-only.

### D8. Manual recorded runs ([I])

These are recorded in `tasks.md` like the m5 7.2 records: the date, the command, the time, the outcome, and anything fixed. Each one uses `cfoundry dev up`, then `cfoundry run --local --local-specialists -f …` or `adk web`:
1. **Placeholder flow** on `ecoflow.md`. Check:
   - the order;
   - the request shapes, as they appear in each specialist's log;
   - one verdict per review;
   - the PM step;
   - FINAL.
2. **One real-image run** on `ecoflow.md`, with signing set up. Check:
   - `signed: true` and the links open;
   - the 24 h wording in FINAL and in Notion;
   - the token count (D2).
3. **The retitle proof:** a follow-up in run 2's session, "retitle caption 2 to …". The Designer redraws caption 2 in the same turn and the Critic re-reviews.
4. **The borderline loop** (D9): three runs, with the verdicts and rounds recorded. *Amended at apply (owner, 2026-12-08, to cut image cost):* tuning and the three recorded runs use placeholder images, so the Critic judges only the captions (the Avoid-line loop), and one real-image run with the final brief confirms the loop end to end.

### D9. Borderline brief ([J])

`data/briefs/borderline.md` follows the D4 template, with an `- Avoid:` line aimed at a claim a first draft is likely to make. The first draft of the brief is a hydration product with `- Avoid: any health or medical benefit claims (no "boosts energy", "detox", "improves focus")`, in a brand voice that pulls towards those claims.

It is tuned against placeholder-image runs (D8 #4, amended) until it fires at least one round and ends APPROVED in 2 of 3 runs, then confirmed by one real-image run. Tuning changes the brief only, never the D5 cap.

*Amended at apply (owner decision D11, 2026-12-08):* placeholder runs cannot fire the caption loop. In 4 of 4 runs (brief v2 to v5) the Critic approved the captions at 9/10 on the first review; the Copywriter stays clear of the Avoid line even when the brief pushes towards it. The loop is therefore proven by the real-image runs already made: it fired in 2 of 2, and 1 of the 2 ended APPROVED (R1, 1 round); R2 hit the cap and reported NOT approved openly. The approve path is proven by the 4 placeholder runs. No further runs. The brief stays at v1, R1's version.

`tests/test_cli.py`'s brief-template check is extended to cover the new file.

### D12. Failed image review retried, not regenerated (added at apply, owner 2026-12-08)

In borderline run R2 the Critic could not read any of the 3 images (a transient 403). Under the M4 rule "a failed review is not an approval" it returned VISUALS NEEDS_REVISION, and the Director regenerated all 3 images: 3 billed images that fixed nothing.

- **Prompt:** a VISUALS issue `Caption N: review failed: …` is retried with the same critic request, labelled "REVIEW RETRY (not a revision round)", and never sent to the designer. If other issues need revision, the round's re-review retries the failed images too. If it fails again, the Director continues and states the failure in FINAL.
- **Code (`revision_guard.py`):** a critic reply containing `review failed:` counts like a 429: not as a completed call, so the retry uses no round. Total attempts stay bounded at 6 per user message. A reply with both a failed image and a real posts issue is also not counted, so the Critic may complete up to one extra review; the Copywriter and Designer caps, which bound the revision rounds, are unchanged.
- The Critic's M4 rule is unchanged: a failed review is still never an approval.

### D14–D15. Designer: only the product's own mark; no electronic devices (added at apply, owner 2026-12-08)

The image model draws real brand logos on devices even when the prompt says "unbranded … no logos": an Apple logo in R2 and run D14, Sony on headphones, and app icons on a screen the prompt had put "out of frame". D14 states the rule as an allowlist (the only mark is the product's own name) and bans the words "logo", "brand" and "emblem" in image prompts. D15 removes electronic devices from scenes altogether; work and training are shown with non-electronic props. In run D15 no device or device logo appeared, and a logo on a pencil was caught and fixed within the cap. The owner may try a different image model after the demo.

### D16. Signed links repaired in code (added at apply, owner 2026-12-08)

An LLM copying 900-character signed URLs eventually changes a character (run D14: 1 of 3 links, 403). `link_repair.py` keeps the URLs `get_image_links` returned and puts them back, exactly, wherever the Director wrote a near-miss: in the PM request (before the tool runs) and in its own text (after each model response). It only replaces a URL that matches a recorded link by object path, or by one unambiguous closest path in the same bucket (similarity ≥ 0.9). It never invents a link.

### D10. Docs ([AB], [P])

- **New `docs/how-to-guide/how-to-use-the-creative-director.md`**:
  - what it does;
  - `dev up/down`;
  - `run --local` with and without `--local-specialists`;
  - `adk web` against local specialists (the export line) and against deployed ones (the URLs in `config.yaml`);
  - the request shapes in one place, by reference;
  - the revision loop and its cap;
  - reading FINAL;
  - follow-up turns;
  - link lifetime and signing;
  - troubleshooting.
  - It has one PlantUML diagram, `images/director-local-run.{puml,png}`.
- **Setup guide:** the signing step becomes required for real-image runs.
- **CLI index:** `dev`, and `run --local` marked working.
- **README:** "Works today".
- **`project_context.md`:**
  - §5.1 (the Director);
  - §7.2 (K2, K14 closed);
  - §8.2–8.3 (`dev`, and that `--local` is applied);
  - §9.1;
  - §10 (M6 progress).

## Risks / Trade-offs

- **The prompt fails against real specialists in ways the phrase tests can't show** (wrong order, a malformed request shape). → The placeholder flow run comes first and is cheap. Fixes go into `prompt.py` with a phrase test each and are recorded under section 8 of the tasks.
- **Real-image runs cost trial credit** (3–9 generations and reviews each; the borderline tuning may take several). → Develop on placeholders; real images only for D8 #2–#4; record each run's image count.
- **Compaction never fires inside one long first turn**, so a single campaign gets no benefit. → It is accepted, and measured (D2). The guard keeps the loop bounded regardless.
- **The borderline brief may not converge to APPROVED in 2 of 3 runs.** → Tune the avoid-line and voice. If it still doesn't converge after reasonable tuning, record the observed rate and raise it as an open item instead of changing D5.
- **`dev up` leaves processes running after a crash, or a PID is reused.** → The PID file is written after every start; `down` checks the command line before signalling; `up` refuses a recorded live entry.
- **K2 fail-fast breaks a setup with no `gemini.model`.** → The error names the exact key. `config.example.yaml` already sets it, and the setup guide says so.
- **Notion writes during manual runs** create pages in the real workspace. → This is expected (the PM step is part of the check). The `test_notion` cleanup does not apply here, so the run record lists the pages to delete by hand.

## Migration Plan

- No deploy, nothing to roll back in the cloud.
- **Locally:**
  - optionally add `image_links.expiry_hours: 24` to your `config.yaml`; when the key is absent, the default of 24 applies;
  - set `signing_service_account` and grant yourself `serviceAccountTokenCreator` on it.
- `.cfoundry/` is new and gitignored.

## Open Questions

- The exact wording of the borderline brief. It is settled by the D8 #4 runs, not in advance (project D4 note 6).
- Whether the longest call's token count makes `token_threshold` worth setting. Decided from the D2 measurement; it changes only a config value.
