# Design: M3 — Designer and Multimodal Image Generation

Decisions D1–D23 are numbered for this change only, separately from the project-level D1–D6 in `docs/design-docs/project_context.md`. The discussion of D1–D17 is recorded in the author's explore notes (not published; explore complete 2026-12-05). D18–D23 (development cost; D19 and D20 deferred; D22 implemented in M6; D23 from the final Gemini pass) were added on 2026-12-06.

## Context

See proposal.md for motivation. Current state:
- `agents/designer/image_gen_tool.py` is the starter: the bucket check, the settings reads, the aspect-hint map, the artifact save, and a broad `except` are provided; the model call, the byte extraction, and the upload (TODO 1–3) are open.
- `agents/designer/agent.py` has the D6 settings block (M2). Its `SYSTEM_INSTRUCTION` and the `Agent(...)` call are provided; `tools=[FunctionTool(func=generate_image)]`; `__main__` defaults `PORT` to 8080.
- The Copywriter's contract (`copywriter` spec) gives three captions headed `**Caption [N]: [Theme Title] ([Register])**`. Images map to captions **by number**, and a title changes only when the Critic asks (project D5 rules 1 and 4, amended 2026-12-04).
- Consumers of the Designer's output:
  - `get_image_links` recovers the concept by stripping `-<8 hex>.<ext>` from the blob name;
  - the Critic (M4) infers the MIME type from the URI extension and lets Vertex fetch the object;
  - the Director collects URIs and concept names from the reply (`prompt.py` STEP 3).

Verified during the explore:
- **Probe** (2026-12-05, `gemini-3.1-flash-image` on `global`, no GCS writes): prompt hint "square 1:1" → PNG 1024×1024; "portrait 4:5" → 928×1152; prompt hint + `ImageConfig(aspect_ratio="4:5")` → 928×1152, accepted. One image part, no text, about 8–9 s each.
- **Installed**: `google-genai` 1.75.0 (Designer `uv.lock` 1.74.0), `google-adk` 1.31.1, `google-cloud-storage` 3.17.2; no Pillow.
- **ADK**:
  - `to_a2a()` builds its `Runner` with `InMemoryArtifactService()`;
  - parallel function calls run under `asyncio.gather`;
  - `RemoteA2aAgent` uses an httpx client with `DEFAULT_TIMEOUT = 600.0` s.
- **Deploy**: `deploy_all_specialists.py` builds one `gcloud run deploy` command per service with a hard-coded `--timeout=300`.

## Goals / Non-Goals

**Goals:**
- A working image tool whose results the Director, the Critic, and `get_image_links` can rely on without parsing guesswork.
- A Designer that behaves correctly for the three requests it really receives, and never throws away approved images in a revision.
- K9–K11 settled in code or docs.

**Non-Goals:**
- Any change to `review_image` or the Critic's rubric. The "missing image → NEEDS_REVISION" rule is an M4 follow-up.
- Director A2A wiring, compaction, and end-to-end runs (M6).
- Implementing the `cfoundry agent` runner.
- An ADK Skill for visual guidance.
- Resizing images, JPEG output, and per-run blob prefixes.
- A local text model (D19) or a local image model (D20); both are deferred.

## Decisions

### D1 — One new capability, `designer`
One spec, `designer`, holds the output contract, the instruction rules, the tool and storage contract, the errors, the artifact rule (K9), the port, the deployed request timeout (K10), and the development image backend (D18). There is no delta to `copywriter` or `settings-and-deploy`. The `prompt.py` edits (D13) are doc-and-test changes, because the Director has no spec yet (M6), as with m2-copywriter task 6.2. **Alternative**: the timeout as a `settings-and-deploy` delta, since that spec owns the deploy script. It was rejected because the timeout exists for the Designer's behaviour.

### D2 — Output contract
One block per caption, in caption order:

```text
**For Caption 2: "Built for Your 3pm Slump (Educational)"**

Concept: Desk Hydration Reset
- Concept name: caption-2-built-for-your-3pm-slump
- Prompt: [full image prompt]
- Generated: gs://<bucket>/campaign-images/caption-2-built-for-your-3pm-slump-3fa9c1d2.png
- Style: ...
- Colors: ...
- Mood: ...
- Format: 4:5 portrait (928x1152)
```

- The heading copies the caption's full title, register included. The Director detects a retitle by comparing titles, so an exact copy keeps that comparison trivial.
- `Concept name:` is the string the Director passes to `display_image` and the Critic.
- On failure: `- Generated: ERROR - <message>`.
- No preamble or closing text; English.
- **K11**: `Format:` gives the ratio, the orientation, and the real size from the tool result. **Alternatives**: keep the Instagram label "1080x1350", which states a size the file doesn't have; or resize to 1080 px, which needs Pillow and a re-encode, gains no detail, and Instagram rescales anyway.

### D3 — `concept_name = caption-<N>-<slug>`
The number is the join key (it survives retitles); the slug keeps the bucket and the link labels readable. The tool slugifies whatever it receives (lowercase; `[a-z0-9-]`; runs of other characters become one `-`; trimmed; at most 60 characters; fallback `image`) and returns the slug it used. This guarantees a valid path segment and a clean round trip through `get_image_links`' regex. **Alternatives**: the free-form starter example `caption1_concept_a`; bare `caption-N`, which is unreadable in the bucket.

### D4 — Instruction: full rewrite
The provided wording is kept where it is right: the role line, one concept and image per caption, prompt / style / palette / mood, "call `generate_image`", "include the returned `gcs_uri`", and continue past a failed image. The rewrite adds:
- three request forms: brief + captions (research "sometimes", wherever it appears); a standalone request (one image per image asked for, one by default); and a revision (D5);
- the aspect rule (D6) and the content rules (D7);
- "write all concepts, then call `generate_image` for every caption in one step", so the async tool runs the calls concurrently (D8);
- after a refused image, rewrite that caption's prompt **once**, then report `Generated: ERROR - …`;
- the D2 format block with the D3 naming rule;
- a scope line: visuals only, no caption rewrites, research, or schedules;
- no other agent named, following the M2 precedent.

The `Agent(...)` call, marked PROVIDED, is unchanged; the edit is recorded here as in m2-copywriter D4. **Alternative**: a minimal edit for the new format only. It was rejected because it leaves the revision gap, which costs paid images and discards approved visuals.

### D5 — Revision mode
Form 3 of the instruction:

```text
3. A revision, marked "REVISION (round N of 2)", with the captions, your current
   concepts and their gcs_uri values, the critic's feedback, and sometimes a
   "RETITLED CAPTIONS" list. Regenerate the image for every caption the feedback
   names and every caption in RETITLED CAPTIONS (use its new title). If the feedback
   asks for visual changes without naming captions, regenerate all images. For every
   other caption, repeat its current block unchanged, including its gcs_uri.
   Return one block per caption, in caption order, with no change notes.
```

A regenerated image gets a new object; the superseded object stays in the bucket, and the Director forwards only current URIs (project D5 rule 7). **Alternatives**: for feedback that names no caption, regenerate only the "worst" image, which the Designer cannot see scores for; or always regenerate all, which pays up to six images per campaign and discards approved ones.

### D6 — Aspect ratio
- **Choice**: 4:5 portrait unless the brief's `Image format` line says 1:1. A regenerated image keeps its ratio unless the feedback asks for another. The self-check "1:1 and 4:5 visibly differ" is met by the tool-level check (D16), not by mixing formats in a campaign.
- **Mechanism**: the prompt hint ("Generate this as a square 1:1 image." / "…a portrait 4:5 image.", without pixel sizes) **and** `GenerateContentConfig(image_config=ImageConfig(aspect_ratio=…))`. The hint keeps the course's and the rubric's method visible; the config makes the shape deterministic. The course statement "aspect ratio is not a real API parameter" is recorded as outdated for this model.
- **Validation**: only `1:1` and `4:5`. Anything else returns an error before any model call.
- **Alternatives**: hint only; config only; the model choosing per concept, which is not reproducible; mixing by design, which couples a product rule to a grading checkbox.

### D7 — Image content rules
1. No words, captions, or hashtags, except the product's own name on the product itself.
2. No real brand logos or competitor products.
3. No recognisable real people.
4. Respect the brief's "avoid" line.

The product-name exception keeps product shots realistic. If the Critic flags garbled labels in M4, tighten it to no text at all. D23 turns the exception into a requirement and adds "screens show no readable text" to rule 1.

### D8 — Tool body
- **Async**: `await client.aio.models.generate_content(model=…, contents=prompt, config=GenerateContentConfig(response_modalities=["IMAGE", "TEXT"], image_config=…, http_options=HttpOptions(retry_options=HttpRetryOptions(attempts=5, exp_base=2, initial_delay=30, http_status_codes=[429, 500, 503, 504]), timeout=180_000)))`; the upload runs in `await asyncio.to_thread(...)`. ADK gathers parallel calls, so three images take about one image's time instead of three, and the A2A server stays responsive.
- **No concurrency cap**: DSQ is shared across all customers, so three parallel calls barely change contention, and backoff does the work. A module-level semaphore of 2 is the prepared fallback if the live checks show concurrent 429s (see Risks).
- **Part selection**: the first part with non-empty `inline_data` where `part.thought` is not true.
- **No image**: an error naming `finish_reason`, `prompt_feedback.block_reason`, or the first 200 characters of a text part. Empty `candidates` are handled explicitly, not via `IndexError`. There is no in-tool retry: content failures need a different prompt, which only the model can write (D4's one rewrite).
- **Clients** are created per call (`genai.Client(vertexai=True, project=…, location=…)`, `storage.Client()`), which is cheap next to an 8 s generation and easy to patch in tests.

### D9 — Result and errors
- **Success**: `{"status": "success", "gcs_uri", "concept_name", "aspect_ratio", "mime_type", "width", "height"}`. Width and height are read from the PNG IHDR or the JPEG SOF header with `struct` (no Pillow). Never bytes, base64, or data URLs.
- **Errors**: `{"status": "error", "error": "<hint>"}`, mapped by type, each keeping a short raw detail:

| Failure | Hint |
| --- | --- |
| `GCS_IMAGES_BUCKET` unset | set `gcs.images_bucket` in `config.yaml` |
| GCS `NotFound` | bucket `<b>` not found; create it or fix `gcs.images_bucket` (no `gs://` prefix) |
| GCS `Forbidden` | no write access to `<b>`; grant `roles/storage.objectCreator` |
| `genai.errors.APIError` 404 | image model `<m>` not found at `<location>`; check `gemini.image_model` and `gcp.location=global` |
| `APIError` 400 mentioning the image config / aspect ratio | the model rejected `image_config`; this image model may not support it |
| `APIError` 429 (after retries) | 429: image quota exhausted after retries; try again in a few minutes |
| anything else | `<ExceptionType>: <message[:300]>` |

Keeping "429" preserves the Director's 429 handling and `revision_guard`'s rate-limit markers.

### D10 — Storage
- **Name** unchanged: `campaign-images/{slug}-{uuid4().hex[:8]}.{png|jpg}`, read by `get_image_links`, the Critic, and teardown.
- **Content type** from the MIME type.
- **Custom metadata**: `model`, `aspect_ratio`, `concept_name`, `prompt` (first 500 characters). This is a traceable record per object, and it is the debugging trail that K9 removes from memory. `project_context.md` §9.3's privacy note gains the prompt metadata.
- Output stays PNG.
- **Deferred**: JPEG output; a per-run prefix, which would change three consumers.

### D11 — K9: artifact save only outside A2A
`image_gen_tool.SAVE_ARTIFACTS = True`; `agent.py`'s `__main__` sets it to `False` before `to_a2a(...)`. `adk web` and in-process runners import the module without running `__main__`, so they keep the preview, while every A2A start (Cloud Run, or a local `python agents/designer/agent.py`) skips it without configuration. The upload precedes the save, so the bucket holds every image. The starter comment ("skipped on Cloud Run") is corrected. **Alternatives**: keep the save and document the memory growth; remove the save, which loses the standalone preview; an env var, which every A2A start would have to remember. A durable artifact trail (`GcsArtifactService`) belongs to F1/F4.

### D12 — K10: time budget
The worst case with the sync client was three sequential images with backoff, which can pass Cloud Run's 300 s and lose the successful images. Fix: D8's concurrency, plus a per-service timeout map in `deploy_all_specialists.py`:

```python
SERVICE_TIMEOUTS = {"designer": 600}   # seconds; others DEFAULT_TIMEOUT = 300
f"--timeout={SERVICE_TIMEOUTS.get(name, 300)}"
```

600 s equals the Director's A2A client timeout; a higher value would buy nothing. The image retry stays 5 / 2× / 30 s, 180 s, the course's DSQ advice. **Alternatives**: a smaller retry budget, which goes against that advice; accepting the risk; 900 s (the explore draft), which was corrected because the Director stops waiting at 600 s.

### D13 — Director prompt edits (`agents/creative_director/prompt.py`)
1. STEP 3 calls the Designer with the original brief, the posts, and the **Key Strategic Insights** section from STEP 1. This addresses the "designer never reads the research" pain point at about 150 words of input.
2. STEP 3 VERIFY: at least one `gs://` URI. Captions showing `Generated: ERROR` are named, and the run **continues**; it stops only when no image exists. The STEP 4 Critic request adds "Captions without an image: N, …". **M4 follow-up** (recorded in `project_context.md` §10): the Critic marks such a caption NEEDS_REVISION and names its number, so the existing loop and cap regenerate it.
3. `display_image` and the Critic request take `concept_name` from each block's `Concept name:` line.

Phrase tests go in `tests/test_director_prompt.py`. **Alternatives**: the full research, which doubles the input; stopping on any failed image (today), which wastes the paid research and copy; the Director re-calling the Designer before the Critic, which would use a `revision_guard` slot outside the loop.

### D14 — Agent construction and port
- The starter `description` is kept; the `project_context.md` §2.5 registry row is updated to match (the M2 precedent).
- Text model and `retry.py` unchanged.
- `__main__` default `PORT` is 8083; `"design"` joins `ON_D2_SCHEME` in `tests/test_agent_ports.py`.
- Dockerfile and `pyproject.toml` unchanged: `ImageConfig` is available at the current floor, and the container resolves the latest version.

### D15 — `cfoundry agent design` contract (design only)

| Aspect | Contract |
| --- | --- |
| Invocation | In-process ADK `Runner` around `root_agent`, with `InMemoryArtifactService` (not via `__main__`, so artifacts are saved) |
| Input | `--brief/-b TEXT` or `--brief-file/-f PATH` (`-` = stdin), exactly one; optional `--captions/-c PATH` (the plain-text stdout of `cfoundry agent copy`); optional `--research/-r PATH`, from which only **Key Strategic Insights** is passed, as the Director does |
| Request | The brief, then the captions and insights under clear headings, as one message (D4 form 1 or 2) |
| Output | The blocks on stdout, unadorned |
| `--download DIR` | Also saves each image as `DIR/<slug>.<ext>` |
| Diagnostics | With `--verbose`, on stderr: text and image model, session ID, each `generate_image` call (ratio, status, duration, size) |
| Warnings | On stderr, never a failure: block count ≠ caption count; any `Generated: ERROR`; a missing `Concept name:`; `Format:` ≠ the tool-reported size |
| Exit codes | 0 when at least one image was made · 1 when none, or on a runtime failure · 2 on a usage error (no brief, unreadable file, `ConfigError`, empty `GCS_IMAGES_BUCKET`) |
| Deferred | `--json`; revision input (M6); `--aspect` (the brief's `Image format` line covers it) |

The stub (`--concepts/-c FILE`, JSON) is replaced when the runner is implemented, not in this change.

### D16 — Verification
Which backend each check runs on is set by D21.
- **Offline** (`tests/test_designer.py`, with `genai.Client` and `storage.Client` patched; fake async responses):
  - aspect hints, `image_config`, rejection;
  - part selection, including thought parts, empty data, no candidates, and text only;
  - slugging;
  - the blob name round-tripping through `get_image_links`' regex;
  - content type and metadata;
  - result fields; header sizes for a PNG and a JPEG;
  - a no-bytes guard (no `bytes` values, no strings over 500 characters);
  - mapped errors with fake exceptions;
  - `to_thread` upload; `SAVE_ARTIFACTS`; one `FunctionTool`;
  - instruction phrases.
- **Other offline tests**: the port test (`design` → 8083); a deploy-command test (Designer `--timeout=600`, others 300) patching `run_command_async`; Director phrase tests.
- **Live**, inside `-m live`:
  - the tool test: `test-` concept names, 1:1 and 4:5, ratios ≈1.0 and ≈0.8, metadata present; 2 images;
  - the agent test: brief + `tests/fixtures/ecoflow-captions.md` (real Copywriter output) via `InMemoryRunner`, giving 3 blocks, 3 objects, and the block format; 3 images.

  Both delete exactly the objects they created.
- **Manual** checks in `adk web`, recorded in `tasks.md`:
  1. full request;
  2. bucket listing;
  3. trace shows no bytes;
  4. 1:1 vs. 4:5;
  5. standalone;
  6. revision, with caption 2 only plus a general-feedback variant;
  7. missing bucket → hinted error;
  8. refused prompt → one rewrite then error (best effort);
  9. service on 8083 and its card;
  10. offline suite.

### D17 — Docs
- **New guide**: `docs/how-to-guide/how-to-use-the-designer.md`, in the seven-part structure. "Writing good input" holds a table of the three request forms plus the brief's `Image format` and avoid lines. Troubleshooting covers:
  - no image / a safety refusal;
  - 403 or 404 on the bucket;
  - 429 and slow retries;
  - `image_config` rejected by another image model;
  - no preview in `adk web`;
  - wrong shape;
  - why not 1080 px (K11);
  - port in use.
- **Diagram** (owner instruction): the draft `designer-data-flow.puml` from the author's explore notes, updated to these decisions (no "open"/"?" marks; `Concept name`; Key Strategic Insights input; `ImageConfig`; K9 skip under A2A; 600 s timeout), moved to `docs/how-to-guide/images/designer-data-flow.{puml,png}`, re-rendered, and embedded in the guide.
- **CLI index**: the `design` row and the Guides table. **README**: M3 status and the Documentation table.
- **`project_context.md`**:
  - §2.4 #4 (format and size; concept name);
  - §2.5 description;
  - §3.4 (`ImageConfig` finding, real sizes, slug);
  - §4.3;
  - §5.2 (STEP 3/4);
  - §7.2 K9, K10, K11;
  - §9.1 (async, no cap);
  - §9.3 privacy note (prompt metadata);
  - §9.5 (Designer 600 s);
  - §10 (M3 done; M4 missing-image rule and caption numbers; `GcsArtifactService` under F1/F4).

### D18 — Placeholder image backend for development
Added 2026-12-06, after the explore, to cut billed image calls during development.
- **Setting**: `image_backend` in `config.yaml` (`IMAGE_BACKEND`), added to `KEY_TO_ENV` and, commented out, to `config.example.yaml`. Values: `gemini` (the default when unset) or `placeholder`. The tool reads it on every call. Any other value returns an error result naming the two values, with no model call and no upload.
- **`placeholder`**: no `genai.Client` is created. The tool builds a solid-colour PNG with `zlib` and `struct` (no Pillow) at the sizes the probe recorded for Gemini: 1:1 → 1024×1024, 4:5 → 928×1152. The colour comes from a hash of the blob name, so every image differs and a regenerated image visibly changes.
- **Everything after the model call is shared**: aspect validation, the slug, the upload, metadata (with `model: placeholder`), the size reader, the result, and `SAVE_ARTIFACTS`. The development pass (D21) therefore exercises the whole contract except the model call.
- **Not covered by `placeholder`**: image content and the D7 rules, refusals and the one rewrite, 429 retries, `image_config` acceptance, and real latency (the concurrency timing). These belong to the final Gemini pass.
- **Never deployed**: `deploy_all_specialists.py` builds `--set-env-vars` from an explicit list, and `IMAGE_BACKEND` is not in it, so the deployed Designer always uses Gemini. A deploy test pins this (D21).

**Alternatives**:
- `image_model: placeholder`. Rejected: the deploy script forwards `GEMINI_IMAGE_MODEL`, so a forgotten switch would deploy placeholders and would need a guard.
- An SVG placeholder. Rejected: the contract is `.png`/`.jpg`, and in M4 the Critic sends the image to Gemini, which does not accept SVG.
- A local image model (D20).

### D19 — Local text model through Ollama (deferred)
Running the Designer's own reasoning on a local Ollama model would save little once images are placeholders: the text calls cost cents per run. It would add `litellm`, a model-name switch in `agent.py`, a deploy guard (the deploy script forwards `GEMINI_MODEL`, and Cloud Run cannot reach a model on the owner's local network), and the risk that an instruction tuned locally behaves differently on Gemini. The text model stays `gemini-3-flash-preview`.

Probe for a later milestone (2026-12-06, Ollama 0.40.21, one request with three captions and the `generate_image` tool): `gemma4:31b`, `qwen3.8:27b-q8_0`, and `qwen4:latest` each issued three tool calls in one step; `qwen4:latest` added the register to the slug. `gpt-oss:120b` was ruled out as too large to keep loaded alongside other models. If revisited: lazy-import ADK's `LiteLlm` for names starting `ollama_chat/` (the container has no `campaign_foundry` package), put `litellm` in the `dev` group only, and make the deploy refuse an `ollama_chat/` model. The Brand Strategist cannot use it (`google_search` is Gemini-only).

### D20 — Local image model (deferred)
Ollama's image generation does not run on Linux/ARM (checked by the owner on the DGX GB10, 2026-12-06). A FLUX backend through ComfyUI or diffusers would be a third backend with a different API, no aspect-ratio setting, and output that says nothing about Gemini's, which is what the rubric grades. D18 covers the flow testing.

### D21 — Two verification passes
- **Development pass** (`image_backend: placeholder`, Gemini text model), repeated as often as needed:
  - the live tool test and the live agent test;
  - manual checks 2, 3, 5, 6 (both variants), 7, 9, and 10.

  It bills only text-model calls.
- **Final Gemini pass** (`image_backend: gemini`), run once after the development pass is green:
  - the live tool test (2 images), which also covers check 4 (1:1 vs. 4:5);
  - manual check 1 in `adk web` (3 images), with checks 2 and 3 repeated on that run;
  - manual check 8, the refused prompt (1–2 images).

  That is about 6–7 billed images instead of about 15–17. The live agent test may also be run on Gemini (+3) if check 1 shows a problem.
- **Record**: the live tests print the backend and the image model at the start, and assert that the stored metadata `model` matches. `tasks.md` records the backend for every check.
- **Deploy test**: with `IMAGE_BACKEND=placeholder` in the environment, no deploy command's `--set-env-vars` contains `IMAGE_BACKEND`.

### D22 — `--image-backend` flag on the `cfoundry` runners (design only; implemented in M6)
Added 2026-12-06 at the owner's request. `cfoundry agent design` (D15) and `cfoundry run --local` gain `--image-backend gemini|placeholder`. The flag sets `IMAGE_BACKEND` in the process environment before the in-process runner starts, so it wins over `config.yaml` for that one run, as a shell variable does (project D6 precedence). It has no effect on deployed runs: the deploy never passes `IMAGE_BACKEND` (D18), so Cloud Run always uses Gemini, and `cfoundry run` without `--local` rejects the flag as a usage error (exit 2). It is implemented with the other `cfoundry` runners in M6; until then `IMAGE_BACKEND=<value> <command>` does the same. **Alternatives**: a pytest option for the live tests (rejected: the shell variable already does it); implementing it now (rejected: the runners are stubs until M6).

### D23 — One product look, with the name visible
Added 2026-12-06 after the final Gemini pass. The check-1 images showed a different bottle in each image (black, white, sage), the owner's `adk web` images showed no product name, and caption 1's smartwatch screen showed small text. The cause: D7 only *allowed* the name, and each prompt described the product from scratch, sometimes "subtly". The instruction now says:
- before writing any prompt, write one product description (shape, colour, material, and the name "<product name>" printed clearly and legibly on it), and use it word for word in every image prompt that shows the product; in a revision, reuse it from the current prompts;
- rule 1 adds: screens and devices in the scene show no readable text.

The live agent test checks that every prompt contains the product name and that the prompts share a long common passage (the product description). **Alternatives**: naming the product in the request or the brief (works today, but depends on the user remembering); a product reference image sent to the image model with each prompt, which gives the most consistent product but is a new feature (Future Enhancement F2/F3 territory).

## Risks / Trade-offs

- [Three concurrent image calls hit DSQ 429s together] → The backoff absorbs it, and the worst case stays under 300 s. If the live checks show it, add a module-level `asyncio.Semaphore(2)` (one constant, one test).
- [A future `GEMINI_IMAGE_MODEL` rejects `image_config`] → A mapped 400 hint says so; dropping to hint-only is a one-line change.
- [The model issues image calls one per turn despite the instruction] → They run sequentially, the same as the starter, and the 600 s timeout still covers it. The live agent test records the timing.
- [A product name rendered garbled in an image] → The Critic flags it in M4; tighten D7 to no text at all.
- [The Critic's rubric ignores a missing image until M4] → The Director names the missing captions to the Critic now; the M4 follow-up makes it NEEDS_REVISION.
- [Live tests and manual checks bill image calls and leave manual-check objects in the bucket] → D21 runs everything on placeholder images first and limits the Gemini pass to about 6–7 images; live tests delete their objects; teardown removes the bucket at the end of the project.
- [Placeholder images hide image-specific problems: refusals, garbled text, quota, real latency] → The final Gemini pass covers exactly these (D21).
- [The owner forgets to switch `image_backend` back to `gemini`] → Deployment is unaffected (D18); the live tests print the backend, and `tasks.md` records it per check.
- [Prompt text in object metadata] → The bucket is private; the §9.3 privacy note covers it, as it does for the brief in trace spans.
- [The `__main__` flag approach depends on A2A starts going through `agent.py`'s `__main__`] → Both the Dockerfile `CMD` and the local run do; a test pins the flag assignment before `to_a2a`.

## Migration Plan

Nothing is deployed in M3. The deploy-script timeout map takes effect at the M6 deploy; until then, it is verified offline. Rollback is a revert of the change: the starter tool returned only errors, so nothing downstream depends on the old behaviour.
