# Proposal: M3 — Designer and Multimodal Image Generation

## Why

The Designer's image tool is still the starter: TODO 1–3 in `image_gen_tool.py` are open, so every call returns "Image generation incomplete" and the system produces no images. That fails M3 and the rubric's "Multimodal Image Generation" criterion (15%). The provided instruction assumes research and captions sit in "the conversation history above", has no rule for revisions (it would regenerate approved images), and its format promises 1080 px images that the model does not produce. The explore also found three starter issues:
- **K9**: `to_a2a` keeps every saved artifact in Cloud Run memory.
- **K10**: image retries can outlast Cloud Run's 300 s request timeout.
- **K11**: the model returns 1024×1024 and 928×1152 images, not 1080 px.

Source: the author's explore notes (not published; explore complete 2026-12-05).

## What Changes

- **Image tool** (`agents/designer/image_gen_tool.py`):
  - TODO 1–3 with the async client: `client.aio.models.generate_content`, with the hinted retry (5 / 2× / 30 s, 180 s); the GCS upload in a worker thread.
  - Aspect ratio: a prompt hint ("square 1:1" / "portrait 4:5") **and** `ImageConfig(aspect_ratio=…)`; any other ratio is rejected.
  - The first non-thought image part is used; a missing image returns an error naming the finish or block reason.
  - `concept_name` is slugified; the blob name stays `campaign-images/{slug}-{uuid8}.{ext}`, with custom metadata (model, ratio, concept, prompt excerpt).
  - Result: `status`, `gcs_uri`, `concept_name`, `aspect_ratio`, `mime_type`, `width`, `height`; never bytes.
  - Failures come back as recovery hints (bucket, permission, model, `image_config`, quota).
  - K9: the artifact save is skipped when the agent is served over A2A (`SAVE_ARTIFACTS` flag).
  - A development image backend: `image_backend: placeholder` in `config.yaml` stores plain PNGs at the real sizes instead of calling the image model. It is never passed to Cloud Run (design D18).
- **Designer agent** (`agents/designer/agent.py`):
  - A rewritten `SYSTEM_INSTRUCTION` covering three request forms (brief + captions, standalone, revision).
  - A new block format: full caption title, a `Concept name:` line, `Generated: ERROR - …` on failure, and `Format:` with the real ratio and size (K11).
  - Rules: 4:5 by default; four image content rules; one prompt rewrite after a refused image.
  - Revision: regenerate only the captions the feedback names or that were retitled.
  - The `__main__` block turns the artifact save off and defaults to port 8083. The `Agent(...)` call is unchanged.
- **Deploy** (`deploy/deploy_all_specialists.py`), K10: a per-service Cloud Run timeout. The Designer gets 600 s (the Director's A2A client timeout); the others keep 300 s.
- **Creative Director prompt** (`agents/creative_director/prompt.py`):
  - STEP 3 sends the Key Strategic Insights to the Designer.
  - It continues past failed images (stopping only when none exists) and tells the Critic which captions have no image.
  - It uses each block's `Concept name:` line.
- **Verification** in two passes: everything on placeholder images first, then one short Gemini pass (design D21). A local Ollama text model (D19) and a local image model (D20) were considered and deferred.
- **`cfoundry agent design`**: contract designed only (design D15); the CLI stub is unchanged.
- **Docs**:
  - A new Designer how-to guide, with the explore diagram moved and updated.
  - The CLI index row.
  - README.
  - `project_context.md`: §2.4 #4, §2.5, §3.4, §4.3, §5.2, §7.2 (K9–K11), §9.1, §9.3, §9.5, §10.

## Capabilities

### New Capabilities

- `designer`: the image-making specialist. Covers:
  - its request forms;
  - one image per caption and the block format;
  - the concept-name join key;
  - aspect-ratio and content rules;
  - revision behavior;
  - the `generate_image` tool contract (model call, storage, result, errors);
  - the artifact save under A2A;
  - its deployed request timeout, model configuration, and local port;
  - the development image backend, which is never deployed.

### Modified Capabilities

None. `copywriter` (its captions are this agent's input) and `settings-and-deploy` (already applied to the Designer) do not change. The Designer's deploy timeout is specified in `designer`.

## Impact

- **Code**:
  - `agents/designer/image_gen_tool.py`;
  - `agents/designer/agent.py`;
  - `deploy/deploy_all_specialists.py` (timeout map);
  - `src/campaign_foundry/config.py` and `config.example.yaml` (the `image_backend` setting);
  - `agents/creative_director/prompt.py` (STEP 3 and the Critic request).
- **Tests**:
  - new `tests/test_designer.py`, offline with patched clients, plus `live` tool and agent tests that write real images and delete them;
  - `tests/test_agent_ports.py` (`design`);
  - `tests/test_deploy.py` (timeout; `IMAGE_BACKEND` never deployed);
  - `tests/test_director_prompt.py`;
  - a captions fixture `tests/fixtures/ecoflow-captions.md`.
- **Cloud resources**: live tests and manual checks write real objects to `GCS_IMAGES_BUCKET`. The development pass bills only text-model calls; the final Gemini pass makes about 6–7 billed image calls. Nothing is deployed.
- **Docs**:
  - `docs/how-to-guide/how-to-use-the-designer.md`;
  - `docs/how-to-guide/images/designer-data-flow.{puml,png}` (moved from the author's explore notes);
  - `docs/how-to-guide/cfoundry-cli.md`;
  - `README.md`;
  - `docs/design-docs/project_context.md`.
- **Dependencies**: none new; no version floor change.
- **Not in scope**:
  - the Critic and `review_image` (M4), including the follow-up that a missing image is NEEDS_REVISION;
  - the PM (M5);
  - Director A2A wiring and an end-to-end run (M6);
  - implementing the `cfoundry agent` runner;
  - any deployment.
