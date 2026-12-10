# Tasks

## 1. Fixtures and the shared caption checker

- [x] 1.1 Copy the five probe images into `tests/fixtures/images/` under the design D20 names (`strong-1-readiness-ecosystem.png`, `strong-2-cognitive-performance.png`, `strong-3-deskscape-utility.png`, `breach-2-apple-logo-misspelt.png`, `breach-3-anker-misspelt.png`). Verify that each file is a 928×1152 PNG and, by eye, that the strong ones meet the D10 hard rules and the breach ones show the logo and the misspelling.

  **Record (2026-12-07)**: copied from the explore scratchpad; checksums match the sources; all 928×1152. By eye: strong 1–3 show "EcoFlow" crisp on the same charcoal bottle, no marks (cap styles differ slightly: soft); breach-2 shows an Apple logo and "ΞcoFlow"; breach-3 shows "ANKER" and "ΞCOFLOW". The bucket objects were deleted afterwards by the owner, so these files are the only copy.
- [x] 1.2 Move `TITLE`, `HASHTAG`, and `caption_format_problems` from `tests/test_copywriter.py` to `src/campaign_foundry/captions.py` as `check_captions()` (design D7), with the same checks and messages. Update the imports in `tests/test_copywriter.py` and `tests/test_designer.py`. Verify that the Copywriter and Designer tests pass unchanged apart from their imports, and that no test imports `test_copywriter` any more.
- [x] 1.3 Add `tests/fixtures/ecoflow-design.md` (the strong Designer blocks with `{bucket}` in the URIs, per D20) and `tests/fixtures/weak-captions.md` (two captions, no CTA, 2 hashtags, generic tone). Verify with offline tests in the new `tests/test_critic.py`: `check_captions()` finds no problem in `ecoflow-captions.md`, and finds the caption count, the CTA, and the hashtag problems in `weak-captions.md`; the design fixture has three blocks with `Concept name: caption-<N>-` and `Format: 4:5 portrait (928x1152)`.
- [x] 1.4 Add a session-scoped pytest fixture (in `tests/conftest.py` or `tests/test_critic.py`) that uploads each missing fixture image, plus the in-code solid 928×1152 PNG, to `campaign-images/fixture-<name>` in `GCS_IMAGES_BUCKET`, and returns their URIs (D20). Verify it with the first live test run in 4.3: the objects exist afterwards, and a second run uploads nothing.

## 2. Verdict parser

- [x] 2.1 Write `src/campaign_foundry/verdict.py` per design D18: `parse_verdict()`, the `Verdict` dataclass, `VerdictFormatError`, and `caption_numbers()`. Add golden verdicts `tests/fixtures/verdicts/strong.md` and `weak.md`. Verify with offline tests: the golden verdicts parse to the expected scores, statuses, points, and caption numbers; N/A is accepted in VISUALS only; the drifted variants (missing section, `NEEDS REVISION`, 11/10, N/A in POSTS, preamble text) raise `VerdictFormatError` naming the field.

## 3. Review tool

- [x] 3.1 Implement TODO 1–3 in `agents/critic/image_review_tool.py` per design D12: `async def review_image`; the `gs://` check and the MIME map, with the unsupported-extension error; `Part.from_uri`; `await client.aio.models.generate_content(...)` with `response_schema`, JSON, temperature 0.2, and the 3 / 2× / 5 s retry on 429/500/503/504 with a 120 s timeout; `model_validate_json`. Verify with offline tests on a patched async client: the call arguments and config values; `https://` rejected with no client created; MIME per extension.
- [x] 3.2 Rewrite the review prompt with the D10 hard and soft rules (the four starter criteria kept), add `rule_violations: list[str]` to `_GeminiReview`, and apply the D11 post-processing; return `ImageReviewResult(...).model_dump(exclude_none=True)`. Verify with offline tests: the prompt contains the rules with an empty context; violations at 8 → 6, NEEDS_REVISION, "Rule breach:" prefix; no violations at 8 with a NEEDS_REVISION model status → APPROVED 8; 6 → NEEDS_REVISION; the result is a plain dict with no `None` values.
- [x] 3.3 Map failures to the D12 hint table. Verify with offline tests raising fake `APIError`s (404, 403, 400, 429), a `ValidationError`, and a generic exception; the 429 message contains "429"; every error result has `status: "error"`, `concept_name`, and `error`, and no score.
- [x] 3.4 Add the D13 two-key placeholder rule. Verify with offline tests over the matrix: `IMAGE_BACKEND=placeholder` + `ph-` name → success with the "content not reviewed" text, no score, and no client created; setting only, prefix only, or neither → the model is called.
- [x] 3.5 Update `docs/design-docs/project_context.md`: §7.2 (K4 fixed, K12 fixed, K13 not a defect, K14 recorded); §9.1 (review retry); §3.4 (the two-key rule and `ph-`); §4.4 (tool contract). Verify by reading the sections against the design.

## 4. Critic instruction, construction, and port

- [x] 4.1 Revise `SYSTEM_INSTRUCTION` in `agents/critic/agent.py` per design D8 (with D3–D6, D9, D14), keeping the provided wording and the format block verbatim; leave `Agent(...)` and the description unchanged. Verify with offline tests using `import_agent`: one `FunctionTool` wrapping `review_image`; the instruction contains the format block exactly as in project context §3.2, "once per image", "lowest", "NOT_REVIEWED", "Caption N:", "All captions:", "no image was generated", "review failed", the hard POSTS checks ("5-10 hashtags", "exactly one CTA"), "placeholder, not reviewed", "1024x1024", "928x1152", the All Approved rule, and "RE-REVIEW"; it does not name another specialist (Brand Strategist, Copywriter, Project Manager; the provided wording's "from the Designer" and the role line stay, per D8); the description equals the starter string.
- [x] 4.2 Change the `__main__` default to `PORT = int(os.getenv("PORT", "8084"))` and add `"critic"` to `ON_D2_SCHEME` in `tests/test_agent_ports.py` (design D16). Verify that the port test passes.
- [x] 4.3 Add the `live`-marked tool tests (design D21): strong-1 → success, APPROVED, no "Rule breach"; both breach fixtures → NEEDS_REVISION with "Rule breach:"; the weak solid image → NEEDS_REVISION. Print the model and each score. Verify with `uv run pytest -m live tests/test_critic.py -k tool -s`, and record the scores under 8.1.
- [x] 4.4 Add the `live`-marked agent tests (design D21) through `InMemoryRunner`: the strong sample, strict with one retry, with the always-asserted checks (parses, 3 calls, VISUALS = lowest tool score, no breach point); the weak captions (POSTS NEEDS_REVISION, every POSTS hard flag matching a `check_captions()` problem); the breach swap for caption 2 (VISUALS NEEDS_REVISION naming `Caption 2:`, Priority Revisions starting with `Caption`). Verify with `uv run pytest -m live tests/test_critic.py -k agent -s`, and record the verdict scores, the tool scores, and whether the retry was used under 8.1.
- [x] 4.5 Extend the deploy test in `tests/test_deploy.py`: with `IMAGE_BACKEND=placeholder` in the environment, the Critic's command (as well as every other) has no `IMAGE_BACKEND` in `--set-env-vars`. Verify that the test passes.
- [x] 4.6 Update `project_context.md` §2.4 #5, §2.5 (registry description row), §3.2 (caption numbers, missing image, review error, placeholders, Overall Score, All Approved), and §4.4 (instruction, port). Verify by reading the sections against the design.

## 5. Designer delta

- [x] 5.1 In `agents/designer/image_gen_tool.py`, name placeholder blobs `campaign-images/ph-{slug}-{uuid8}.png`, keeping the returned `concept_name` unprefixed and metadata `model: placeholder` (design D17). Verify with the Designer's offline placeholder tests updated: the name starts with `campaign-images/ph-`; `concept_name` has no `ph-`; `get_image_links`' regex returns `ph-caption-…`; the `gemini` path is unprefixed.
- [x] 5.2 Add the D17 prompt rules to the Designer's `SYSTEM_INSTRUCTION` (unbranded devices and props; the name spelled out letter by letter in a plain sans-serif font). Verify with phrase tests in `tests/test_designer.py` ("unbranded", "sans-serif") and that the existing Designer tests still pass.
- [x] 5.3 Update `docs/how-to-guide/how-to-use-the-designer.md` (the `ph-` prefix in the placeholder section; the unbranded-props rule in the image rules) and `project_context.md` §4.3. Verify by reading the sections and checking that the links resolve.

## 6. Director prompt edits

- [x] 6.1 Edit `agents/creative_director/prompt.py` per design D15: STEP 4 sends the brief, the Key Strategic Insights, the three captions, the Designer's full blocks, and "Captions without an image"; REVISION item 4 sends the same contents with the latest captions and blocks, labelled `RE-REVIEW (after revision round N of 2)`. Verify with new phrase tests in `tests/test_director_prompt.py`, and that the existing prompt and revision-guard tests still pass.
- [x] 6.2 Update `project_context.md` §5.2 (critic step and re-review). Verify by reading the section.

## 7. How-to guide, diagram, and CLI index

- [x] 7.1 Move the draft `critic-data-flow.puml` from the author's explore notes (already updated to the locked decisions) to `docs/how-to-guide/images/critic-data-flow.puml`, adjust it to anything changed during apply, render it with `java -jar /opt/plantuml/plantuml.jar -tpng`, and view the PNG. Verify that both files exist under `docs/how-to-guide/images/` and none remain in `drafts/images/`.
- [x] 7.2 Write `docs/how-to-guide/how-to-use-the-critic.md` in the seven-part structure (design D23), embedding the diagram with a link to its source, with the three request shapes, the strong and weak samples, the verdict reading guide, and the D23 troubleshooting topics. Verify that every command in the guide runs as written and that the links resolve.
- [x] 7.3 Update `docs/how-to-guide/cfoundry-cli.md` (the `critic` row with the design D19 contract reference and the guide link; the Guides table) and `README.md` (the Documentation table). Verify that the links resolve, and that `uv run cfoundry agent critic` still prints the stub message and exits 1.

## 8. Integration checks

Manual checks (design D21), run in `uv run adk web agents --port 8086`:
  1. strong sample;
  2. weak sample;
  3. no images;
  4. lowest score (strong + one breach image);
  5. scores as is (trace);
  6. missing image;
  7. image rules (both breach fixtures);
  8. fail → pass re-review;
  9. review error (deleted object);
  10. placeholders (all `ph-`; mixed; fixtures still reviewed) under `IMAGE_BACKEND=placeholder`;
  11. `HOST=127.0.0.1 uv run python agents/critic/agent.py` listens on 8084 and serves its card;
  12. `uv run pytest -q` green.

**Live test record (2026-12-07)**: text model `gemini-3-flash-preview`, `IMAGE_BACKEND=placeholder` in `config.yaml` (the `fixture-*` objects were still reviewed for real, as the two-key rule requires). The first run uploaded the 6 fixture objects; later runs uploaded nothing.

| Test | Result | Scores |
| --- | --- | --- |
| Tool, strong-1 | Pass | 10 APPROVED, no breach (7.6–9.0 s) |
| Tool, breach-2 | Pass | 3 NEEDS_REVISION; "Rule breach: … Apple logo; … misspelt name" |
| Tool, breach-3 | Pass | 3 NEEDS_REVISION; ANKER, "ΞCOFLOW", and a headphone wordmark |
| Tool, weak solid | Pass | 1 NEEDS_REVISION |
| Agent, strong (strict + 1 retry) | Pass, retry not used in 3 runs | tool 10/9/10 → POSTS 10, VISUALS 9, YES; 10/10/10 → 10, 10, YES; 10/10/10 → POSTS 9, VISUALS 10, Overall 9, YES |
| Agent, weak | Pass (10/10 after the D8 amendments; 2 failures before them) | POSTS 1–2, VISUALS 1, `Caption 2: no image was generated`, CTA and hashtag flags matching `check_captions()` |
| Agent, breach swap (caption 2) | Pass | tool 10/4/10 or 10/3/10 → VISUALS 3–4 NEEDS_REVISION; `Caption 2: Rule breach…`; suggestion "describe the laptop as an unbranded generic laptop with a plain matte lid…" |

Each agent run took 20–30 s, with the three reviews in one step.

**Integration check record (2026-12-07)**: text model `gemini-3-flash-preview`. Checks 3 and 8–10 were scripted with `InMemoryRunner` (the M3 pattern), not clicked through `adk web`. `IMAGE_BACKEND` was set per check. No image was generated: the check-9 object and the check-10 `ph-` objects were solid PNGs uploaded by hand and deleted afterwards.

| # | Check | Result | Evidence |
| --- | --- | --- | --- |
| 1 | Strong sample | Pass | Live agent test (above): YES in 3 of 3 runs |
| 2 | Weak sample | Pass | Live agent test: POSTS 1–2, `Caption 2: no image was generated` |
| 3 | No images | Pass | 0 calls; POSTS 9 APPROVED, VISUALS N/A NOT_REVIEWED "No images provided for review.", YES, Overall 9 |
| 4 | Lowest score | Pass | Live breach test and check 8a: tool 10/3/10 → VISUALS 3 |
| 5 | Scores as is | Pass | Every run: VISUALS equals the lowest tool score (asserted by the live tests) |
| 6 | Missing image | Pass | Live weak test: no call for caption 2, `Caption 2: no image was generated` |
| 7 | Image rules | Pass | Live tool tests: both breach fixtures 3, "Rule breach: …" |
| 8 | Fail → pass re-review | Pass | 8a: tool 10/3/10 → VISUALS 3, NO, `Caption 2: Rule breach: laptop: clearly visible fruit logo on the lid`, misspelt "ΞcoFlow". 8b (`RE-REVIEW (after revision round 1 of 2)`, strong caption 2): 10/9/10 → VISUALS 9, YES |
| 9 | Review error (deleted object) | Pass | Tool error for caption 2; VISUALS 10 NEEDS_REVISION (the lowest reviewed score), NO, `Caption 2: review failed: image gs://…/check9-deleted-….png not found; it may have been deleted or the URI is stale. Detail: 404 NOT_FOUND.` |
| 10 | Placeholders | Pass, one drift | 10a all `ph-` under `placeholder`: 3 calls, no model call, N/A NOT_REVIEWED, the placeholder What Works, YES. **Drift**: Issues also listed `Caption N: placeholder, not reviewed` for each caption, which the instruction asks for only in the mixed case; harmless (All Approved is YES). 10b mixed: caption 2 skipped, `Caption 2: placeholder, not reviewed`, fixtures reviewed 10/10 → VISUALS 10 APPROVED, YES. 10c the same `ph-` objects under `gemini`: reviewed, caption 2 scored 1 → NO |
| 11 | Service on 8084 | Pass | `HOST=127.0.0.1 uv run python agents/critic/agent.py`: card `critic`, starter description, skills `model`, `review_image`; stopped by PID |
| 12 | Offline suite | Pass | `uv run pytest -q`: 242 passed, 16 deselected |

**D26 re-check (2026-12-07)**: the owner's run of `tests/test_designer.py::test_live_agent_one_block_per_caption` failed: the prompts had "E-c-o-F-l-o-w" but never "EcoFlow". After the D26 instruction change, 3 placeholder runs passed, but one of them left out the spelling sentence. After the instruction was firmed up (both the name and the sentence in every prompt) and the test also asserted the spelling, 4 of 4 placeholder runs passed (text model `gemini-3-flash-preview`; no billed images).

- [x] 8.1 Run the live tests and checks 1–12. Record the date, the text model, every tool score and verdict score, whether the strong test used its retry, and pass/fail per check in this file. No image generation is billed: placeholder objects for check 10 come from the Designer on `placeholder` or are uploaded by hand.
- [x] 8.2 Mark M4 done in `project_context.md` §8.1 and §10 (with the D24 items recorded for M6) and in the README status line. Verify that `openspec validate m4-critic --strict` passes and the offline suite is green.

## Workflow follow-up

- Archive the change with `/opsx:archive m4-critic` after the owner's review; this creates `openspec/specs/critic/spec.md` and applies the `designer` delta.
- After archive, update the path references to the archived change (guide, CLI index, README), as for M2 and M3.
- Next: M5 (Project Manager). M6 picks up the D24 items: the bucket-read grant, the Director-driven loop, and the placeholder cost of full-loop runs.
