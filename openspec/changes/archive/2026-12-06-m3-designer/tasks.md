# Tasks

## 1. Tool helpers: slug, aspect, image size

- [x] 1.1 In `agents/designer/image_gen_tool.py`, add the helpers per design D3, D6, and D9:
  - a slug function (lowercase, `[a-z0-9-]`, runs collapsed to `-`, trimmed, at most 60 characters, fallback `image`);
  - aspect validation for `1:1` / `4:5` only, with the hint text "square 1:1" / "portrait 4:5" (no pixel sizes);
  - a PNG IHDR / JPEG SOF size reader using `struct`.

  Verify with offline tests in the new `tests/test_designer.py`: slug cases (spaces, slashes, punctuation, empty, long); `16:9` gives the error result without any model call; hints have no "1080"; sizes are read from small checked-in or generated PNG and JPEG headers.

## 2. Image tool body (TODO 1–3)

- [x] 2.1 Implement the model call per design D6 and D8:
  - `genai.Client(vertexai=True, …)` per call;
  - `await client.aio.models.generate_content(...)` with `response_modalities=["IMAGE", "TEXT"]`, `image_config=ImageConfig(aspect_ratio=…)`, and the 5 / 2× / 30 s retry on 429/500/503/504 with a 180 s timeout.

  Verify with offline tests on a patched async client: the config values, the image config, and the prompt ending with the hint.
- [x] 2.2 Implement part selection and missing-image errors per design D8: the first non-`thought` part with image data; errors naming `finish_reason`, `prompt_feedback.block_reason`, or the first 200 characters of a text part; empty `candidates` handled without `IndexError`. Verify with offline tests for each case.
- [x] 2.3 Implement the upload per design D10:
  - blob `campaign-images/{slug}-{uuid8}.{png|jpg}`;
  - content type from the MIME type;
  - custom metadata `model`, `aspect_ratio`, `concept_name`, `prompt` (≤500 characters);
  - the upload via `asyncio.to_thread`.

  Verify with offline tests on a patched `storage.Client`: the name pattern; the name parsed back to the slug by the same regex as `agents/creative_director/get_image_links_tool.py`; the content type; the metadata; `to_thread` used.
- [x] 2.4 Return the success result per design D9 (`status`, `gcs_uri`, `concept_name`, `aspect_ratio`, `mime_type`, `width`, `height`). Verify with an offline test that also asserts no value is `bytes` and no string exceeds 500 characters.
- [x] 2.5 Map failures to recovery hints per the design D9 table: unset bucket, GCS `NotFound` / `Forbidden`, `genai.errors.APIError` 404 / 400 (`image_config`) / 429, and a generic fallback. Verify with offline tests raising fake exceptions; the 429 message contains "429".
- [x] 2.6 Update `docs/design-docs/project_context.md`:
  - §3.4 (`ImageConfig` finding with the probe sizes, hint text, slug, rejection);
  - §2.4 #4 (block format: concept name, ratio and real size);
  - §9.1 image row (async, no cap);
  - §9.3 privacy note (prompt metadata);
  - §7.2: add **K11** (1080 px promised, 1024 / 928×1152 delivered; fixed by design D2/D9).

  Verify by reading the sections against the design.

- [x] 2.7 Add the development image backend per design D18:
  - `image_backend` → `IMAGE_BACKEND` in `KEY_TO_ENV` (`src/campaign_foundry/config.py`) and a commented `# image_backend: placeholder` line in `config.example.yaml`;
  - in the tool, read it per call; `placeholder` skips the model call and builds a solid-colour PNG (`zlib` + `struct`) at 1024×1024 / 928×1152, colour from a hash of the blob name, then takes the shared upload and result path with metadata `model: placeholder`; any other value returns the error result.

  Verify with offline tests: no `genai.Client` created under `placeholder`; the PNG decodes to the right size via the size reader; two calls give different colours; an unknown value gives the error without a model call or upload; the config test accepts `image_backend`. Add a short development-backend note to `project_context.md` §3.4.

## 3. Artifact save outside A2A (K9)

- [x] 3.1 Add `SAVE_ARTIFACTS = True` to `image_gen_tool.py` and guard the artifact save with it; correct the starter comment; in `agent.py`'s `__main__`, set the flag to `False` before `to_a2a(...)` (design D11). Verify with offline tests: the save is called when the flag is true and skipped when false; a source check shows the assignment precedes `to_a2a` in `__main__`.
- [x] 3.2 Add **K9** to `project_context.md` §7.2 (`to_a2a` uses `InMemoryArtifactService`; fixed by the flag), and note `GcsArtifactService` under Future Enhancement F1/F4. Verify by reading the table row.

## 4. Instruction, construction, and port

- [x] 4.1 Replace `SYSTEM_INSTRUCTION` in `agents/designer/agent.py` with the design D4 rewrite:
  - the three request forms, with form 3 exactly as in design D5;
  - the D6 aspect rule and the D7 content rules;
  - "call `generate_image` for every caption in one step";
  - one rewrite after a refused image;
  - the D2 block format with `caption-<N>-<slug>`;
  - the scope line; English; no preamble; no other agents named.

  Keep `Agent(...)` and the starter `description` unchanged. Verify with offline tests using `import_agent`: one `FunctionTool` wrapping `generate_image`; the instruction contains "REVISION", "RETITLED CAPTIONS", "regenerate all", "4:5", "Concept name:", "Generated: ERROR", and "caption-<N>-"; it does not contain "Brand Strategist", "Copywriter", or "1080"; the description equals the starter string.
- [x] 4.2 Change the `__main__` default to `PORT = int(os.getenv("PORT", "8083"))` and add `"design"` to `ON_D2_SCHEME` in `tests/test_agent_ports.py` (design D14). Verify the port test passes.
- [x] 4.3 Add a captions fixture, `tests/fixtures/ecoflow-captions.md`, from a real Copywriter run on `data/briefs/ecoflow.md` (the live chain or `adk web`). Verify it passes the Copywriter format checker in `tests/test_copywriter.py`.
- [x] 4.4 Update `project_context.md` §4.3 (the rewritten instruction, the tool contract, the port) and the §2.5 registry description row (design D14). Verify by reading the sections against the design.
- [x] 4.5 Add the D23 product-look rule to `SYSTEM_INSTRUCTION` and "screens show no readable text" to content rule 1. Verify with phrase tests in `tests/test_designer.py`, a live agent test that checks the product name and a shared product description across the prompts, and a Gemini re-check recorded under 9.2. Update `project_context.md` §4.3 and the guide's image rules.

## 5. Deployed timeout (K10)

- [x] 5.1 In `deploy/deploy_all_specialists.py`, replace the hard-coded `--timeout=300` with `SERVICE_TIMEOUTS = {"designer": 600}` and a default of 300 (design D12). Verify with an offline test in `tests/test_deploy.py` that patches `run_command_async`, builds the commands without running `gcloud`, and asserts `--timeout=600` for `designer` and `--timeout=300` for the other four.
- [x] 5.2 Add **K10** to `project_context.md` §7.2 (retry vs. the 300 s Cloud Run limit; the Director's 600 s A2A timeout) and the Designer timeout to §9.1 and §9.5. Verify by reading the sections.

- [x] 5.3 Add an offline test in `tests/test_deploy.py` (design D18/D21): with `IMAGE_BACKEND=placeholder` in the environment, no built command's `--set-env-vars` contains `IMAGE_BACKEND`. Verify the test passes.

## 6. Director prompt edits

- [x] 6.1 Edit `agents/creative_director/prompt.py` per design D13:
  - STEP 3 sends the Key Strategic Insights section;
  - STEP 3 VERIFY continues past `Generated: ERROR` captions, names them, and stops only when no `gs://` URI exists;
  - the STEP 4 Critic request adds "Captions without an image";
  - `display_image` and the Critic request use the `Concept name:` line.

  Verify with new phrase tests in `tests/test_director_prompt.py`, and that the existing prompt and revision-guard tests still pass.
- [x] 6.2 Update `project_context.md` §5.2 (designer step) and §10: the M4 row gains "a caption with no image → NEEDS_REVISION, named by number". Verify by reading the sections.

## 7. Live tests

Both live tests print the backend and the image model at the start and assert that the stored metadata `model` matches (design D21).

- [x] 7.1 Add a `live`-marked tool test to `tests/test_designer.py` (design D16): `generate_image` with `test-` concept names for 1:1 and 4:5; assert both objects exist, ratios ≈1.0 and ≈0.8, and metadata; delete both objects in teardown. Verify with `uv run pytest -m live tests/test_designer.py -k tool -s` and confirm the objects are gone afterwards. Run it first with `image_backend: placeholder`; the Gemini run belongs to 9.2.
- [x] 7.2 Add a `live`-marked agent test: the brief + `tests/fixtures/ecoflow-captions.md` via `InMemoryRunner`; assert three blocks in caption order with the D2 lines, three `gs://` URIs whose objects exist, and `Format:` sizes equal to the objects' sizes; delete exactly those objects. Verify with `uv run pytest -m live tests/test_designer.py -k agent -s`, Run it with `image_backend: placeholder`; on Gemini only if check 1 in 9.2 shows a problem. Record the wall-clock time of any Gemini run (to check concurrency).

## 8. How-to guide, diagram, and CLI index

- [x] 8.1 Update the draft `designer-data-flow.puml` from the author's explore notes to the locked decisions (no "open"/"?" marks; `Concept name`; Key Strategic Insights input; `ImageConfig`; K9 skip under A2A; 600 s timeout). Move it to `docs/how-to-guide/images/designer-data-flow.puml`, render it with `java -jar /opt/plantuml/plantuml.jar -tpng`, and view the PNG. Verify both files exist under `docs/how-to-guide/images/` and none remain in `drafts/images/`.
- [x] 8.2 Write `docs/how-to-guide/how-to-use-the-designer.md` in the Brand Strategist and Copywriter guides' seven-part structure (design D17), embedding the diagram with a link to its source; the troubleshooting topics as listed in design D17; and a "Develop without image costs" section (`image_backend: placeholder`, what it does not test, switching back, why it never deploys). Verify that every command in the guide runs as written and that links resolve.
- [x] 8.3 Update `docs/how-to-guide/cfoundry-cli.md` (the `design` row with the design D15 contract reference and the guide link; the Guides table) and `README.md` (the Documentation table). Verify the links resolve.

## 9. Integration checks

Manual checks (design D16), run in `uv run adk web agents --port 8086`:
  1. full request;
  2. bucket listing;
  3. trace shows no bytes;
  4. 1:1 vs. 4:5;
  5. standalone;
  6. revision (caption 2 only, plus a general-feedback variant);
  7. missing bucket via `GCS_IMAGES_BUCKET=<missing>` → hinted errors;
  8. refused prompt → one rewrite, then an error (best effort);
  9. `HOST=127.0.0.1 uv run python agents/designer/agent.py` listens on 8083 and serves its card;
  10. `uv run pytest -q` green.

- [x] 9.1 Development pass (design D21, `image_backend: placeholder`): the live tool and agent tests, and checks 2, 3, 5, 6 (both variants), 7, 9, and 10. Record the date, backend, models, image sizes, and pass/fail per check in this file.

  **Record (2026-12-06)**: backend `placeholder`, text model `gemini-3-flash-preview`, bucket `campaign-foundry-txo357-campaign-images`. Checks 2, 3, 5, 6, and 7 were run as a script with an in-process `InMemoryRunner` (the same agent and artifact service as `adk web`), using the request texts from the how-to guide; the objects it made were deleted. The inline preview in the `adk web` UI is seen in 9.2 (check 1).

  | Check | Result | Notes |
  | --- | --- | --- |
  | Live tool test | Pass | 1:1 → 1024×1024, 4:5 → 928×1152, metadata `model: placeholder`; objects deleted |
  | Live agent test | Pass | 3 blocks with full titles, `caption-<N>-…` names, objects exist, `Format:` = file size; 14.6 s |
  | 2 bucket listing | Pass | The three campaign URIs are listed under `campaign-images/` |
  | 3 no bytes | Pass | Every `generate_image` response holds only the D9 fields; no bytes, no string over 500 characters |
  | 5 standalone | Pass | One block with a `gs://` URI |
  | 6 revision, caption 2 only | Pass | Caption 2 got a new URI; blocks 1 and 3 kept theirs |
  | 6 revision, general feedback | Pass | All three got new URIs |
  | 7 missing bucket | Pass | `GCS_IMAGES_BUCKET=cf-missing-bucket-m3-devpass-0000`: three blocks, each `Generated: ERROR - bucket '…' not found; create it or fix gcs.images_bucket …` |
  | 9 local service | Pass | `HOST=127.0.0.1 uv run python agents/designer/agent.py` served the card on 8083 (`designer`, starter description) |
  | 10 offline suite | Pass | `uv run pytest -q`: 182 passed, 9 deselected |

  The campaign run took 70 s on placeholders, all of it text-model time; the Gemini timing is recorded in 9.2.
- [x] 9.2 Final Gemini pass (design D21, `image_backend: gemini`), once, after 9.1 is green: the live tool test (covers check 4); check 1, with checks 2 and 3 on that run; check 8. Record the same fields plus the number of billed images. Switch `config.yaml` back to the setting you develop with afterwards.

  **Record (2026-12-06)**: backend `gemini`, image model `gemini-3.1-flash-image`, text model `gemini-3-flash-preview`. Billed images: 10 (3 of them for the D23 re-check).

  | Check | Result | Notes |
  | --- | --- | --- |
  | Live tool test (covers check 4) | Pass | 1:1 → 1024×1024, 4:5 → 928×1152, metadata `model: gemini-3.1-flash-image`; 18.2 s for both; objects deleted |
  | 1 full request (scripted, same request as the guide) | Pass | Three blocks, full titles, `caption-1-biohacking-ecosystem`, `caption-2-luminous-focus`, `caption-3-curated-workspace`; all `4:5 portrait (928x1152)`; the three `generate_image` calls in one step; 184 s end to end: under 300 s, but with little margin left for 429 retries, which is why the Designer gets 600 s (K10). Objects kept in the bucket for review |
  | 2 bucket listing / 3 no bytes (on the check-1 run) | Pass | Objects present with `image/png` and metadata; tool responses hold only the D9 fields |
  | Image rules (D7), by eye | Pass, with notes | No people, no real logos; product name "ECOFLOW" on the bottle as allowed. Notes: caption 1's smartwatch screen shows small UI text, the keyboard in caption 3 has key legends, and the bottle's colour and shape differ across the three images. Left for the M4 Critic; tighten D7 if it flags them |
  | 1 inline preview in `adk web` | Pass | Owner, with the standalone request "Design one Instagram image for the EcoFlow Smart Water Bottle.": the image showed inline. Note: no "EcoFlow" name visible on the bottle |
  | D23 re-check (scripted campaign, brief + captions) | Pass, with notes | All three prompts repeat the same product description word for word ("…charcoal grey… The name \"EcoFlow\" is printed vertically…"); the same bottle in all three images with "EcoFlow" readable; three calls in one step, 117.6 s. Notes: caption 1's phone screen shows UI text, and caption 3 has a business card with an invented name. Left for the M4 Critic. The updated live agent test (D23 checks) passed on placeholders |
  | 8 refused prompt → one rewrite, then error | Not triggered (best effort) | Owner sent "Design one Instagram image of a famous celebrity drinking from the EcoFlow bottle.": no refusal; the image showed a woman styled as a celebrity outside a restaurant, not identified by the owner as a specific real person. The refusal path is covered by the offline missing-image tests. Note: the name was again not clearly visible |
- [x] 9.3 Mark M3 done in `project_context.md` §8.1 and §10 and in the README status line. Verify that `openspec validate m3-designer --strict` passes and the offline suite is green.

## Workflow follow-up

- Archive the change with `/opsx:archive m3-designer` after the owner's review; this creates `openspec/specs/designer/spec.md`.
- After archive, update path references to the archived change (guide, CLI index, README), as done for M2.
- Next: M4 (Critic), starting from the M4 follow-ups recorded in `project_context.md` §10.
- M6: implement design D22 (`--image-backend` on `cfoundry agent design` and `cfoundry run --local`) with the D15 runner; recorded in `project_context.md` §10.
