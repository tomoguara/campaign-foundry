# Proposal: M4 — Critic and Quality Gate

## Why

The Critic's image tool is still the starter: TODO 1–3 in `image_review_tool.py` are open, so every call returns `None`, and the system has no quality gate. That fails M4 and the rubric's "Quality Gate & Revision Loop" criterion (20%). The provided instruction also misses what the pipeline needs:
- it never names captions, so a revision cannot tell which caption or image to fix;
- it has no rule for a missing image or a failed review;
- it does not check the Copywriter's contract;
- it reviews images without the Designer's image rules.

A probe during the explore showed why the image rules matter: without specific wording, the image model added a real brand mark (an Apple logo, "ANKER") in about 5 of 6 images, and misspelt the product name twice.

Source: the author's explore notes (not published; explore complete 2026-12-07).

## What Changes

- **Review tool** (`agents/critic/image_review_tool.py`):
  - TODO 1–3 with the async client: `Part.from_uri`, forced JSON (`response_schema`), temperature 0.2, retry 3 / 2× / 5 s with a 120 s timeout (K4, K12).
  - Fixed image rules in the review prompt, split into hard and soft rules.
  - A hard-rule breach is reported in an internal `rule_violations` field. It caps the score at 6.
  - The status is derived from the score (≥7 APPROVED).
  - The result is a plain dict (K13); failures come back as recovery hints; a non-`gs://` URI is rejected.
  - **Two-key placeholder rule**: the review is skipped, with "content not reviewed", only when the Critic's own `IMAGE_BACKEND` is `placeholder` **and** the blob name starts with `ph-`.
- **Critic agent** (`agents/critic/agent.py`):
  - A revised `SYSTEM_INSTRUCTION`. It covers the three request shapes (full review, re-review, standalone) and joins images to captions by number.
  - Feedback starts each point with `Caption N:`, and suggestions are concrete.
  - POSTS: hard contract checks, plus a soft score.
  - A missing image or a failed review makes VISUALS NEEDS_REVISION.
  - Placeholder images are reported as NOT_REVIEWED.
  - Overall Score is the lower of the POSTS and VISUALS scores, with an explicit All Approved rule.
  - The format block is kept verbatim. The `Agent(...)` call is unchanged.
  - The local port defaults to 8084.
- **Designer** (`agents/designer/`):
  - Placeholder images are stored as `campaign-images/ph-<concept>-<8 hex>.png`.
  - The instruction describes every device and prop as unbranded, and spells the product name out exactly in a plain sans-serif font.
- **Creative Director prompt** (`agents/creative_director/prompt.py`): the STEP 4 review and the RE-REVIEW both send the brief, the Key Strategic Insights, the three captions, the Designer's full blocks, and "Captions without an image". The re-review adds its round label.
- **Shared checks** in `src/campaign_foundry/`:
  - `verdict.py` (new): parses and validates a verdict.
  - `captions.py` (new): `check_captions()`, moved from `tests/test_copywriter.py` without changing its behaviour.
- **`cfoundry agent critic`**: the contract is designed only (exit 0 YES, 3 NO, 1, 2). The CLI stub is unchanged.
- **Fixtures**: three clean real images and two rule-breach images, committed to `tests/fixtures/images/`. The live tests prove the APPROVED path in M4, with one retry on the strong sample.
- **Docs**:
  - a Critic how-to guide, with the explore diagram moved and updated;
  - the CLI index row;
  - README;
  - `project_context.md`.

## Capabilities

### New Capabilities

- `critic`: the quality-gate specialist. Covers:
  - its request shapes;
  - the fixed verdict format and what goes in its fields;
  - caption-numbered, concrete feedback;
  - the POSTS contract checks;
  - VISUALS aggregation, missing images, review errors, and placeholder images;
  - the `review_image` tool contract (model call, image rules, score and status, result, errors, retries, concurrency);
  - the verdict parser and the caption checker that back it;
  - the `cfoundry agent critic` contract (design only);
  - its model configuration and local port.

### Modified Capabilities

- `designer`:
  - placeholder images get the `ph-` blob prefix ("Images stored in Cloud Storage, never returned as bytes", "Placeholder images for development");
  - every prop is described as unbranded ("Image content rules");
  - the product name is spelled out exactly in a plain sans-serif font ("Same product, name visible, in every image").

`copywriter` does not change: its contract is unchanged, and only the location of the test checker moves.

## Impact

- **Code**:
  - `agents/critic/image_review_tool.py`;
  - `agents/critic/agent.py`;
  - `agents/designer/image_gen_tool.py` (the placeholder blob name);
  - `agents/designer/agent.py` (instruction);
  - `agents/creative_director/prompt.py`;
  - new `src/campaign_foundry/verdict.py` and `src/campaign_foundry/captions.py`.
- **Tests**:
  - new `tests/test_critic.py` (offline, and `live` tool and agent tests);
  - `tests/test_copywriter.py` and `tests/test_designer.py` (imports from `campaign_foundry.captions`; the placeholder prefix; instruction phrases);
  - `tests/test_agent_ports.py` (`critic`);
  - `tests/test_director_prompt.py`;
  - fixtures: `tests/fixtures/images/*.png` (about 8 MB of binaries), `ecoflow-design.md`, `weak-captions.md`, and golden verdicts.
- **Cloud resources**:
  - Review calls are text-model calls with one image input. No image is generated during apply: the fixtures already exist.
  - The live tests upload missing fixtures to `campaign-images/fixture-…`.
  - Nothing is deployed.
- **Docs**:
  - `docs/how-to-guide/how-to-use-the-critic.md`;
  - `docs/how-to-guide/images/critic-data-flow.{puml,png}` (moved from the author's explore notes);
  - `docs/how-to-guide/cfoundry-cli.md`;
  - `docs/how-to-guide/how-to-use-the-designer.md` (the placeholder name);
  - `README.md`;
  - `docs/design-docs/project_context.md`.
- **Dependencies**: none new; no version floor change.
- **Not in scope**:
  - the Project Manager (M5);
  - Director A2A wiring and the Director-driven revision loop (M6);
  - the bucket-read grant for the deployed Critic (M6);
  - implementing the `cfoundry agent` runner;
  - the borderline demo brief (M6);
  - any deployment.
