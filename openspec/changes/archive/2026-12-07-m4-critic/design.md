# Design: M4 — Critic and Quality Gate

Decisions D1–D24 are numbered for this change only, separately from the project-level D1–D6 in `docs/design-docs/project_context.md` and from m3-designer's D1–D23 (cited as "m3-designer Dn"). The discussion is recorded in the author's explore notes (not published; explore complete 2026-12-07).

## Context

See proposal.md for motivation. Current state:
- **`agents/critic/image_review_tool.py`** is the starter:
  - the schemas `_GeminiReview` (score 1–10, approval_status, what_works, issues, suggestions) and `ImageReviewResult` (status, concept_name, the optional review fields, error);
  - the MIME map and the review prompt with four generic criteria;
  - a broad `except`.

  TODO 1–3 (image part, model call, parse) are open, so a call returns `None`. The tool is sync, and its model fallback is `gemini-2.5-flash`.
- **`agents/critic/agent.py`** has the D6 settings block. Its `SYSTEM_INSTRUCTION` (role, scoring guide, "call `review_image` once per image … use these directly", lowest-score aggregation, the NO IMAGES block, the format, the evaluation criteria) and the `Agent(...)` call are provided. `tools=[FunctionTool(func=review_image)]`; `__main__` defaults `PORT` to 8080.
- **The Director** (`prompt.py`):
  - STEP 4 sends "strategy + copy + designer output" with each `gs://` URI, its `Concept name:`, and "Captions without an image";
  - REVISION item 4 sends "the latest posts AND the gcs_uri of every current image", labelled `RE-REVIEW (after revision round N of 2)`;
  - the loop reads `Status:` lines and `All Approved:`.
- **The Designer** (`designer` spec) writes one block per caption with `Concept name: caption-<N>-<slug>`, `Generated: gs://…` or `Generated: ERROR - …`, and `Format: <ratio> <orientation> (<w>x<h>)`. Its placeholder backend (m3-designer D18) writes solid PNGs with metadata `model: placeholder`; the deploy never passes `IMAGE_BACKEND`.
- **The Copywriter's contract checker** is `caption_format_problems` in `tests/test_copywriter.py`. `tests/test_designer.py` imports it from there.

Verified during the explore:
- **ADK 1.31.1**: a sync `FunctionTool` runs directly on the event loop unless `RunConfig.tool_thread_pool_config` is set (neither `to_a2a` nor `adk web` sets it), so sync reviews serialise and block the A2A server. A pydantic tool result is serialised as clean nested JSON under `result` (K13 is not a defect).
- **Deploy**: only the Designer gets `roles/storage.objectCreator`; the Critic has no bucket grant. §8.3 of the project context defines exit codes 0, 1, and 2 only.
- **The bucket was empty**: the M3 manual-check images had been deleted.
- **Image probe** (2026-12-06/07, the real Designer on `gemini-3.1-flash-image` with `data/briefs/ecoflow.md`, `tests/fixtures/ecoflow-captions.md`, and the Key Strategic Insights; 9 images):
  - without specific wording, 5 of 6 images carried a real brand mark: an Apple logo on every "person at a laptop", "ANKER" on a power bank, a "MUJI"-like pen, a "JOURNAL" label;
  - two images rendered the name "ΞcoFlow" / "ΞCOFLOW" from "minimalist font";
  - with the breach named in the revised prompt, 2 of 2 images were clean.

## Goals / Non-Goals

**Goals:**
- A review tool whose results are deterministic where they can be: rules, caps, the status derived from the score, a flat result.
- A verdict the Director and scripts can rely on: a fixed format, caption-numbered, with concrete suggestions.
- The APPROVED path proven in M4 against real images, not deferred to M6.
- Development runs that use placeholder images do not burn revision rounds, and production can never skip a review.

**Non-Goals:**
- The Director's A2A wiring and the Director-driven revision loop (M6).
- An ADK Skill for the rubric.
- A GCS client in the Critic.
- A separate review backend setting.
- Implementing the `cfoundry agent` runner.
- The borderline demo brief (M6).

## Decisions

### D1 — One new capability, `critic`, plus a `designer` delta
One spec, `critic`, holds:
- the verdict rules;
- the instruction rules;
- the review tool contract;
- the placeholder rule;
- the verdict parser and the caption checker;
- the CLI contract;
- the port.

A `designer` delta (MODIFIED) carries the `ph-` placeholder prefix and the prompt rules of D17. The Director edits (D15) are doc-and-test changes, because the Director has no spec until M6 (as in m3-designer D13). `copywriter` does not change: only the location of its test checker moves (D7). **Alternative**: no designer delta and a metadata read in the Critic. It was rejected in D13.

### D2 — Verdict format, kept exactly
The format block from project context §3.2 is copied into the instruction verbatim. This change only decides what goes inside the fields. The reply starts with `**POSTS REVIEW:**`, has no preamble or closing remarks, and is in English.

### D3 — Caption-numbered, concrete feedback
- Every point in Issues, Suggestions, and Priority Revisions starts with `Caption N:`, or `All captions:` for a set-wide point.
- Points are separated by `; ` on the same line, so the line structure the Director reads is unchanged.
- Suggestions name the concrete change for the next agent, for example "Caption 2: describe the laptop as an unbranded generic laptop with a plain matte lid", never "improve brand alignment". The probe showed that concrete wording is what makes the loop converge (2 of 2 clean images on the next attempt).
- Both revision paths need the numbers. The Designer regenerates "every caption the feedback names" (m3-designer D5), and the Copywriter keeps titles unless a caption is asked for a new angle (project D5 rule 4).

### D4 — A missing image or a failed review means NEEDS_REVISION
- A caption listed under "Captions without an image" makes VISUALS NEEDS_REVISION, with `Caption N: no image was generated`.
- A `review_image` error result makes VISUALS NEEDS_REVISION, with `Caption N: review failed: <hint>`.
- The VISUALS score comes from the images that were reviewed. With none reviewed, it is `N/A` with NEEDS_REVISION; this is the only N/A that is not NOT_REVIEWED.
- **Trade-off accepted**: a quota blip that outlasts the tool's retries spends one revision round and regenerates an image that may have been fine. `revision_guard` bounds the cost.
- **Alternatives**: NOT_REVIEWED for a failed review (rejected: an image nobody looked at would pass the gate); capping or scoring a missing image (rejected: the score should describe the images that exist).

### D5 — Aggregation and the overall assessment
- VISUALS score = the lowest reviewed score; NEEDS_REVISION if any reviewed image is.
- Overall Score = the lower of POSTS and VISUALS, or POSTS alone when VISUALS is N/A.
- All Approved is YES only if POSTS is APPROVED and VISUALS is APPROVED or NOT_REVIEWED.
- These rules are stated in the instruction verbatim. **Alternatives**: an average, or the model's judgement. Both are harder to test and inconsistent with "lowest score".

### D6 — POSTS: hard checks and judgement
- **HARD**: any failure makes POSTS NEEDS_REVISION, naming the caption:
  - exactly 3 captions in a full review;
  - each heading `**Caption N: Title (Register)**`;
  - 5–10 hashtags;
  - exactly one CTA;
  - nothing the brief says to avoid.
- **SOFT**: these affect the score through the scoring guide only:
  - hook strength;
  - register distinctness;
  - brand voice and audience fit;
  - CTA persuasiveness;
  - engagement potential.

The LLM applies these itself; there is no tool. D7 is the backstop outside the agent. **Alternative**: judgement only. A Copywriter regression (four captions, no CTA) would then pass on tone alone.

### D7 — `check_captions()` moves to the library
`TITLE`, `HASHTAG`, and `caption_format_problems` move from `tests/test_copywriter.py` to `src/campaign_foundry/captions.py`. The function is renamed `check_captions()` and keeps the same checks and messages. **Apply-time amendment (2026-12-07)**: it no longer stops at the first set-level or CTA problem. With a caption count other than three it reports the count and still checks each caption present; with no single CTA line it still counts the hashtags. For three well-formed captions the result is unchanged. Without this, the weak sample (two captions, no CTA, 2 hashtags) would report only the count, and the live test could not match the Critic's CTA and hashtag flags. `tests/test_copywriter.py`, `tests/test_designer.py`, and `tests/test_critic.py` import from `campaign_foundry.captions`. This removes the test-imports-test smell.

Uses:
- the critic tests assert that the strong captions pass and the weak ones fail;
- in the live tests, every POSTS hard flag must match a problem the checker finds;
- the M6 CLI reuses it.

**Limit**: deployed containers have no `campaign_foundry` package, so the checker cannot run inside the agent. The instruction (D6) stays the only in-agent check.

### D8 — Instruction: revised, provided wording kept
The provided wording stays: the role, the "CRITICAL … EXACT output format" line, the scoring guide, "call `review_image` … before writing your VISUALS REVIEW … use these directly … lowest score … once per image", the NO IMAGES block, the format block, and the evaluation criteria.

Added:
1. **The three request shapes** (`critic` spec "Request shapes"). A re-review is reviewed fresh, as a full review.
2. **The join key**: `caption-<N>` in the concept name, falling back to block order.
3. **D3**: caption prefixes and concrete suggestions.
4. **D6**: the hard and soft POSTS lists.
5. **The tool call**: "Call `review_image` for every gs:// URI in one step", with the D9 context contents.
6. **D4**: the missing-image and review-error rules.
7. **D14**: placeholder results and the `Format:` check.
8. **D5**: the Overall Score and All Approved rules, verbatim.
9. **A scope line**: review only; do not rewrite captions or design images.

No other agent is named, following M2 and M3.

**Apply-time amendments (2026-12-07)**, from the live weak-sample runs. The Critic had claimed that correct headings were missing, called a Designer `Generated: ERROR` a "review failed", reported a missing image for a caption that does not exist, and written "Caption 1 & 2:". The instruction now says:
- name only the hard checks that fail, with what was counted; a passing heading example is given;
- a block with `Generated: ERROR` has no image (`no image was generated`, no `review_image` call), and "review failed" is only for a tool error result;
- never report a caption that is not in the request; fewer than 3 captions is a POSTS problem;
- one caption number per point, in every field including Priority Revisions.

After these, the weak test passed 10 of 10 runs. The `Agent(...)` call, marked PROVIDED, is unchanged, as in m2-copywriter D4 and m3-designer D4.

### D9 — `campaign_context`: free text, listed contents
The starter signature `review_image(gcs_uri, concept_name, campaign_context)` is kept. The instruction tells the Critic to put five things in `campaign_context`:
- the product;
- the audience;
- the voice;
- the brief's avoid line;
- the full text of that image's caption.

The image rules are **not** passed this way (D10). **Alternative**: a structured `caption_text` parameter. It is more testable, but departs from the provided signature that the course and §4.4 document.

### D10 — Fixed image rules in the review prompt, hard and soft
The tool's prompt always contains the rules, so a direct tool call (as in tests) applies them too. The four starter criteria stay, and "Visual-copy alignment" is judged against the caption in `campaign_context`. The rules:
- **HARD**: report each breach in `rule_violations`:
  - a clearly visible real brand logo or wordmark;
  - the product name missing or misspelt;
  - prominent readable text (screens, signs, cards, labels) other than the product's own name;
  - a recognisable real person;
  - a product that differs from the one described (colour, shape, or name).
- **SOFT**: these lower the score only:
  - incidental small text (keycap legends, fine print);
  - small product-detail drift (cap or handle style) when colour, shape, and name match;
  - real-looking objects with no visible mark.

The split comes from the probe. Under "any breach forces revision", keycaps and cap styles would have forced rounds on otherwise good images. The M3 leftovers (phone-screen UI text, an invented business-card name) are still hard.

### D11 — `rule_violations`, the cap, and the status from the score
`_GeminiReview` gains `rule_violations: list[str]` (empty if none). The schema is internal, so the public `ImageReviewResult` fields do not change. Post-processing is deterministic and tested offline:

```python
score = review.score
issues = review.issues
if review.rule_violations:
    score = min(score, 6)
    issues = "Rule breach: " + "; ".join(review.rule_violations) + ". " + issues
status = "APPROVED" if score >= 7 else "NEEDS_REVISION"
```

The model still returns `approval_status`, so it reasons about pass or fail, but the tool overrides it. The scoring guide is the contract, and the Critic still uses the tool's output as is. The cap is 6 rather than lower, so the score keeps the model's judgement of the photo and is only clipped below the bar. **Alternatives**: trusting the model's status (an 8 marked NEEDS_REVISION would cost a round); rejecting inconsistent answers (worse: an error also forces NEEDS_REVISION, per D4).

### D12 — Tool body: async, retry, temperature, dict, hints
- **K12**: `async def review_image` with `await client.aio.models.generate_content(model=GEMINI_MODEL, contents=[Part.from_uri(file_uri=gcs_uri, mime_type=…), prompt], config=GenerateContentConfig(response_schema=_GeminiReview, response_mime_type="application/json", temperature=0.2, http_options=HttpOptions(retry_options=HttpRetryOptions(attempts=3, exp_base=2, initial_delay=5, http_status_codes=[429, 500, 503, 504]), timeout=120_000)))`. ADK gathers parallel calls, so three reviews take about one review's time, and the A2A server stays responsive (as in m3-designer D8).
- **K4**: the retry above uses the agent's `retry.py` values. Reviews are text-model calls on a larger quota pool than images.
- **K13**: the tool returns `ImageReviewResult(...).model_dump(exclude_none=True)`, a flat dict. This is not a defect fix: the dict shape is simply easier to test.
- **K14**: the `gemini-2.5-flash` fallback is recorded in §7.2 and left alone, like K2. `config.yaml` sets the model.
- **Validation**: a URI that does not start with `gs://` returns an error before any client is created. The MIME type comes from the extension (`.png`, `.jpg`/`.jpeg`, `.webp`). Any other extension returns an "unsupported image type" error.
- **Parsing**: `_GeminiReview.model_validate_json(response.text)`. A `ValidationError` or an empty answer gives an "invalid answer from the review model" error.
- **Error hints**, each keeping a short raw detail:

| Failure | Hint |
| --- | --- |
| `APIError` 404 / `NOT_FOUND` naming the object | image `<uri>` not found; it may have been deleted or the URI is stale |
| `APIError` 403 / `PERMISSION_DENIED` | no read access to `<uri>` for Vertex AI; check the bucket grant |
| `APIError` 400 on the image | unsupported or unreadable image at `<uri>` |
| Invalid JSON / validation | invalid answer from the review model: `<detail>` |
| `APIError` 429 after retries | 429: review quota exhausted after retries; try again in a few minutes |
| anything else | `<ExceptionType>: <message[:300]>` |

Keeping "429" preserves the Director's rate-limit handling and `revision_guard`'s markers.

### D13 — Two-key placeholder rule
`review_image` skips the model call only when **both** keys hold:
1. `os.environ.get("IMAGE_BACKEND") == "placeholder"`, read per call: the Critic's own setting, from `config.yaml` or the shell;
2. the object name's last path segment starts with `ph-` (D17).

It then returns `{"status": "success", "concept_name": …, "what_works": "Placeholder image (development backend): content not reviewed."}`, with no score or approval status. In every other case the image is reviewed.

- **Production safety**: the deploy never passes `IMAGE_BACKEND` (m3-designer D18; the `critic` spec pins it for the Critic), so a deployed Critic reviews everything. A placeholder that somehow reached production would score badly and be sent back.
- **Development safety**: the `ph-` key stops real images (for example the committed fixtures) from being skipped while a developer's `config.yaml` says `placeholder`.
- No GCS read and no bucket grant are needed. The metadata `model: placeholder` stays the durable record.
- **Alternatives**:
  - (a) Nothing special. Rejected: in M6, every development run would use both revision rounds on solid-colour squares.
  - A separate `review_backend` setting returning a fixed APPROVED. Rejected: it is fake behaviour inside the gate.
  - Setting + object metadata. Rejected: it needs a GCS client in the Critic for no extra safety, because the setting is the production guard in both designs.

### D14 — Placeholders in the verdict; the `Format:` check
- **All images are placeholders**: VISUALS is `Score: N/A`, `Status: NOT_REVIEWED`, with What Works "Placeholder images (development backend): content not reviewed." That counts as approved, so development runs exercise the loop's APPROVED path for free.
- **Mixed**: the score and status come from the real images only. Each placeholder is noted as `Caption N: placeholder, not reviewed`.
- No new status values are added, so the Director's parsing does not change.
- **Dimensions**: the only real information a placeholder carries is its size, and the size is fixed by the Designer. The Critic therefore checks the text instead: each block's `Format:` line must name 1:1 with 1024x1024, or 4:5 with 928x1152. A mismatch is a `Caption N:` point in VISUALS Issues. It does not force a status, because the image itself is unaffected.

### D15 — Director prompt edits (`agents/creative_director/prompt.py`)
1. **STEP 4** calls the critic with the original brief, the Key Strategic Insights section from STEP 1, the three captions, the Designer's full blocks, and "Captions without an image: …". This replaces "strategy + copy + designer output", where "strategy" was undefined and the brief was missing.
2. **REVISION item 4**: the re-review sends the same contents with the latest captions and the latest Designer blocks, labelled `RE-REVIEW (after revision round N of 2)`. The Critic has no memory of round 1, so a re-review needs everything the first review had.

The mapping (posts → copywriter, visuals → designer), item 2, and the step 1 excerpt are unchanged: caption-numbered feedback already flows through them. Phrase tests go in `tests/test_director_prompt.py`. A2A wiring stays in M6. **Alternatives**: the full research (twice the input, little gain); leaving the re-review thinner than the first review (the second verdict would be judged on less evidence).

### D16 — Agent construction and port
- The starter `description` is kept, and the §2.5 registry row is updated to match (the M2 and M3 precedent).
- Text model, `retry.py`, Dockerfile, and `pyproject.toml` are unchanged. `google-genai>=1.51.0` already has `client.aio`, `Part.from_uri`, and `response_schema`.
- `__main__` defaults `PORT` to 8084, and `"critic"` joins `ON_D2_SCHEME` in `tests/test_agent_ports.py`.

### D17 — Designer delta
- **`ph-` prefix**: with `IMAGE_BACKEND=placeholder`, the blob name is `campaign-images/ph-{slug}-{uuid8}.png`.
  - The returned `concept_name` stays without `ph-`, so `caption-N-…` is still the join key for the block, the Director, and the Critic.
  - `get_image_links` shows `ph-caption-N-…` as the link label, which is honest in a development run; it is not changed.
  - Metadata `model: placeholder` is unchanged (m3-designer D18).
- **Prompt rules** in the Designer's `SYSTEM_INSTRUCTION`:
  - content rule 2 adds "describe every device and prop in the scene as unbranded: no logos, wordmarks, labels, or printed words";
  - the D23 product description asks for the name "spelled exactly <letters separated by hyphens> in a plain sans-serif font".
  - **Amended at apply time (D26, owner-approved 2026-12-07)**: the live Designer agent test failed because the model replaced the name with its spelled-out form ("E-c-o-F-l-o-w" and never "EcoFlow"), which breaks "every prompt contains the product's name" and risks hyphens printed on the bottle. The description now writes the name as the brief does, in a plain sans-serif font, and ends with a separate sentence "The name on the bottle is spelled exactly E-c-o-F-l-o-w." Both forms together are what the strong fixture prompts used. Every prompt that shows the product carries both, and the live Designer agent test now asserts both. Dropping the spelling was rejected: prompts with only "EcoFlow" produced "ΞcoFlow" in the probe.

  This is the wording that fixed the probe images. It prevents most breaches before the Critic has to catch them.
- **Tests**:
  - the Designer's offline placeholder tests assert the prefix and the unprefixed `concept_name`;
  - its phrase tests assert "unbranded" and "sans-serif";
  - the live tests are unchanged apart from the prefix.

The Designer how-to guide's placeholder section mentions the prefix.

### D18 — Verdict parser (`src/campaign_foundry/verdict.py`)
`parse_verdict(text) -> Verdict` returns a frozen dataclass:
- `posts` and `visuals`, each with a score (`int | None` for N/A), a status, `what_works`, an `issues` list, and a `suggestions` list;
- `all_approved: bool`;
- `priority_revisions: list[str]`;
- `overall_score: int`.

Points are split on `; ` before each `Caption N:` or `All captions:` prefix. On drift it raises `VerdictFormatError` naming the field:
- a missing section or field;
- a status outside the allowed set for its section;
- a score outside 1–10, or N/A in POSTS;
- text before `**POSTS REVIEW:**`.

`caption_numbers(points)` returns the captions a list of points names. The parser is pure and offline-tested. It is used by:
- the M4 tests (golden verdicts, live assertions);
- the `cfoundry agent critic` contract (D19);
- later, M6 `cfoundry run` and F6.

The Director keeps reading the verdict through its prompt.

### D19 — `cfoundry agent critic` contract (design only)

| Aspect | Contract |
| --- | --- |
| Invocation | In-process ADK `Runner` around the imported `root_agent` |
| Input | `--brief/-b TEXT` or `--brief-file/-f PATH` (`-` = stdin), exactly one; optional `--captions/-c PATH` (stdout of `cfoundry agent copy`); optional `--design/-d PATH` (stdout of `cfoundry agent design`; `gs://` URIs, `Concept name:`, and `Generated: ERROR` lines are read from it); optional `--research/-r PATH`, from which only **Key Strategic Insights** is passed |
| Request | The D15 full-review shape, with "Captions without an image" computed from `--design` |
| Output | The verdict on stdout, unadorned |
| Diagnostics | With `--verbose`, on stderr: model, session ID, and each `review_image` call with score, status, and duration |
| Warnings | On stderr: `check_captions()` problems in `--captions` (D7) |
| Exit codes | **0** All Approved YES · **3** NO · **1** runtime failure or a verdict `parse_verdict` rejects · **2** usage error (no brief, unreadable file, `ConfigError`) |
| Deferred | `--json`; revision input (M6); `--image-backend` (m3-designer D22 applies to `design` and `run --local` only) |

Exit 3 is free: §8.3 rule 7 defines only 0, 1, and 2. "The gate said no" is the one thing a script wants to branch on. The stub (`--input/-i FILE`, JSON) is replaced when the runner is implemented, not in this change.

### D20 — Fixtures
- **Images** (`tests/fixtures/images/`, committed; real Designer output from the explore probe):
  - `strong-1-readiness-ecosystem.png`: run 1 caption 1;
  - `strong-2-cognitive-performance.png`: run 3 caption 2;
  - `strong-3-deskscape-utility.png`: run 3 caption 3;
  - `breach-2-apple-logo-misspelt.png`: run 1 caption 2 (Apple logo, "ΞcoFlow");
  - `breach-3-anker-misspelt.png`: run 2 caption 3 `dc521953` (ANKER, "ΞCOFLOW").

  Each image is a 928×1152 PNG of about 1.4–1.9 MB (about 8 MB in total). They were copied into the repository on 2026-12-07, and the probe objects were then deleted from the bucket, so the committed files are the only copy. If they are ever lost, regenerate them with the probe recipe, with the owner's approval (about 5 billed images).
- **Upload**: a session-scoped pytest fixture uploads each missing file to `gs://<GCS_IMAGES_BUCKET>/campaign-images/fixture-<file name>` and never deletes them. They survive teardown of individual tests and are cheap to keep. The names do not start with `ph-`, so they are always reviewed (D13).
- **Weak image**: a solid-colour 928×1152 PNG built in code (the Designer's placeholder generator), uploaded as `campaign-images/fixture-weak-solid.png`. It is reviewed for real and must score low.
- **Text**:
  - `tests/fixtures/ecoflow-design.md`: the Designer blocks for the strong images, with `{bucket}` in the URIs, filled in at test time; prompts taken from the runs that produced each image;
  - `tests/fixtures/weak-captions.md`: hand-written, two captions, no CTA, 2 hashtags, generic tone;
  - `tests/fixtures/verdicts/strong.md` and `weak.md`: golden verdicts for the parser.

### D21 — Verification
- **Offline** (`tests/test_critic.py`, `genai.Client` patched with fake async responses):
  - **Tool**:
    - `Part.from_uri` URI and MIME per extension, and the unsupported-extension error;
    - the config (schema, JSON MIME, temperature 0.2, retry 3 / 2× / 5 s on 429/500/503/504, 120 s);
    - `client.aio` awaited;
    - a `https://` URI rejected with no client;
    - the D11 table: no violations at 8 → APPROVED 8; violations at 8 → NEEDS_REVISION 6 with the "Rule breach:" prefix; a model status contradicting the score is overridden;
    - the D12 error hints, with "429" kept;
    - the result is a plain dict with no `None` values;
    - the prompt contains the hard and soft rules even with an empty context;
    - the two-key matrix (both keys → skipped with no client; setting only, prefix only, or neither → reviewed).
  - **Agent**: one `FunctionTool` wrapping `review_image`. Instruction phrases: the format block verbatim, "once per image", "lowest", NOT_REVIEWED, "Caption N:", "All captions:", the missing-image and review-failed rules, the hard POSTS list, "placeholder", the `Format:` sizes, the All Approved rule, "RE-REVIEW". No other agent named. The description equals the starter string.
  - **Parser**: the golden verdicts parse to the expected values; drifted variants are rejected (missing section, `NEEDS REVISION`, 11/10, N/A in POSTS, preamble text).
  - **Captions**: the strong fixture passes `check_captions()`, the weak one fails with the expected problems; the moved Copywriter tests pass unchanged.
  - **Port**: `"critic"` → 8084. **Deploy**: the existing `IMAGE_BACKEND` test is extended to assert the Critic's command too. **Director**: phrase tests (D15). **Designer**: the D17 tests.
- **Live** (`-m live`; text-model calls only, no image generation):
  - **tool**: strong-1 → `success`, APPROVED, no "Rule breach"; each breach fixture → NEEDS_REVISION with "Rule breach:"; the weak solid image → NEEDS_REVISION;
  - **agent, strong sample** (brief + Key Strategic Insights + `ecoflow-captions.md` + `ecoflow-design.md` with the three strong URIs) through `InMemoryRunner`. **Strict with one retry**:
    - it must give both sections APPROVED and All Approved YES; on NEEDS_REVISION the run is repeated once, and the test fails only if both runs say no;
    - always asserted: `parse_verdict` accepts it, `review_image` is called exactly 3 times, the VISUALS score equals the lowest tool score, and no point names a rule breach;
  - **agent, weak and breach samples** (strict, no retry):
    - the weak captions → POSTS NEEDS_REVISION, and every POSTS hard flag matches a `check_captions()` problem;
    - the strong set with caption 2's image swapped for the breach fixture → VISUALS NEEDS_REVISION naming `Caption 2:`, and Priority Revisions starting with `Caption`.
  - The live tests print the model and every tool score; the scores per run go into `tasks.md`.
- **Manual** checks in `adk web` (port 8086), recorded in `tasks.md`:
  1. strong sample;
  2. weak sample;
  3. no images;
  4. lowest score (strong + one breach image);
  5. scores as is (trace);
  6. missing image (caption 2 `Generated: ERROR`, "Captions without an image: 2");
  7. image rules (both breach fixtures);
  8. **fail → pass**: the weak request, then the strong set labelled `RE-REVIEW (after revision round 1 of 2)` → APPROVED;
  9. review error (a `gs://` URI to a deleted object);
  10. placeholders: under `IMAGE_BACKEND=placeholder`, three `ph-` objects → NOT_REVIEWED; one `ph-` object plus two strong fixtures → the mixed rule; the fixtures still reviewed;
  11. the service on 8084 and its card;
  12. the offline suite.

  Check 8 is the Critic's half of the loop. Only the Director driving it waits for M6.

### D22 — Reliability, deploy, dependencies
- **Time budget**: three concurrent reviews take about 10–20 s, plus one or two Critic text calls of about 10–30 s each, which is well under Cloud Run's 300 s. The worst case (one review exhausting its retries) is 3 × 120 s plus 15 s of backoff. That passes 300 s only if every attempt times out, and a slow review then becomes `review failed` (D4). No `SERVICE_TIMEOUTS` entry; revisit if the live runs show otherwise.
- **Deploy**: unchanged. `GCS_IMAGES_BUCKET` is still passed to the Critic (harmless). The deploy test pins that `IMAGE_BACKEND` is not passed to the Critic.
- **Dependencies**: none new; no floor change.

### D23 — Docs
- **New guide** `docs/how-to-guide/how-to-use-the-critic.md`, in the seven-part structure:
  - "Writing good input" covers the three request shapes and the samples;
  - "Reading the verdict" covers the fields, caption numbers, NOT_REVIEWED, the missing image, placeholders, and the hard rules;
  - Troubleshooting covers: wrong format; review error (not found, permission); everything NOT_REVIEWED in development; a strong sample marked NEEDS_REVISION; a rule breach on an otherwise good image; 429; port in use.
- **Diagram** (owner instruction): the draft `critic-data-flow.puml` from the author's explore notes, already updated to these decisions in the explore, is moved to `docs/how-to-guide/images/critic-data-flow.{puml,png}`, re-rendered, and embedded in the guide.
- **CLI index**: the `critic` row with the D19 contract reference and the guide link; the Guides table. **README**: M4 status and the Documentation table. **Designer guide**: the `ph-` prefix and the unbranded-props rule.
- **`project_context.md`**:
  - §2.4 #5 (contents and field rules);
  - §2.5 description;
  - §3.2 (caption numbers, missing image, review error, placeholders, Overall Score, All Approved);
  - §3.4 (two-key rule, `ph-`);
  - §4.3 (D17);
  - §4.4;
  - §5.2 (STEP 4, RE-REVIEW);
  - §7.2 (K4 fixed, K12 fixed, K13 not a defect, K14 recorded);
  - §9.1 (review retry);
  - §10 (M4 done; M6 items from D24).

### D24 — Deferred to M6
- **Bucket-read grant**: which principal (the Critic's service account or the Vertex AI service agent) needs `roles/storage.objectViewer` on the images bucket on Cloud Run. Decided with the deploy.
- **The Director-driven loop** end to end, including the borderline demo brief.
- **Placeholder cost in full-loop development runs**: D13 makes these runs approve for free. Revisit only if the M6 runs show otherwise.

## Risks / Trade-offs

- [The live strong-sample test flakes at 6/10] → Temperature 0.2, the status derived from the score, and one retry (D21). Two NO verdicts in a row is a finding about the rubric, the temperature, or a fixture, investigated before archive.
- [The hard image rules fire on most first-pass images (the probe saw 5 of 6), so M6 loops often hit the cap] → D17 prevents most breaches at the Designer. D3's concrete suggestions made the next attempt clean in 2 of 2 probe cases.
- [The LLM miscounts hashtags or CTAs] → The live tests compare POSTS hard flags with `check_captions()`, and `cfoundry agent critic` warns on contract problems (D7, D19).
- [A quota blip spends a revision round] → Accepted (D4). The tool retries first, and `revision_guard` bounds the cost.
- [A developer leaves `IMAGE_BACKEND=placeholder` on and believes the images were reviewed] → Placeholders are reported as NOT_REVIEWED in What Works, and as `Caption N: placeholder, not reviewed` when mixed. Real images are always reviewed (D13). The deploy never passes the setting.
- [Committed fixture PNGs add about 8 MB to the repository] → Accepted by the owner. It avoids paying to regenerate images after every bucket cleanup.
- [The `ph-` label shows in `get_image_links` output] → Intended. It is visible only in development runs.
- [Fixture objects accumulate in the bucket] → Five or six small objects under `campaign-images/fixture-`, reused across runs. Teardown removes the bucket at the end of the project.

## Migration Plan

Nothing is deployed in M4. The Designer's `ph-` prefix affects only new placeholder objects; old placeholder objects keep their names and, under the two-key rule, are reviewed for real (they fail, as before). Rollback is a revert of the change: the starter review tool returned `None`, so nothing downstream depends on the old behaviour.
