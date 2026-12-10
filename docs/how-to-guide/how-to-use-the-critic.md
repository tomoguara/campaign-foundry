# How to Use the Critic

The Critic is the quality gate of the Campaign Foundry pipeline. Give it a campaign's brief, captions, and the Designer's image blocks, and it returns one verdict in a fixed format: a POSTS review, a VISUALS review, and an overall assessment that says whether the campaign is approved. It looks at the real images: its `review_image` tool sends each `gs://` URI to Gemini, which reads the image straight from Cloud Storage.

This guide explains what the agent does, every way to run it, and how to read a verdict, including the `cfoundry agent critic` command.

| | |
| --- | --- |
| **Prerequisite** | A working local setup: [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md), through Step 11, including the images bucket |
| **Cost** | Per review: a few cents of text-model calls plus one multimodal call per image (three for a campaign). No image is generated |
| **Time** | 20–30 seconds for a campaign of three images; longer when the quota is busy and calls are retried |

> **Status (2026-12-07)**: the agent works in the ADK dev UI, as a local A2A service, and through its live tests. Since M6 (2026-12-09) it also runs from the command line, `cfoundry agent critic` ([section 3.5](#35-the-cfoundry-command)), and as part of a full campaign through the Creative Director (`cfoundry run`).

* * *

## Contents

1. [What the agent does](#1-what-the-agent-does)
2. [Before you start](#2-before-you-start)
3. [Ways to run it](#3-ways-to-run-it)
4. [Writing good input](#4-writing-good-input)
5. [Checking the output](#5-checking-the-output)
6. [Troubleshooting](#6-troubleshooting)
7. [Related documents](#7-related-documents)

* * *

## 1. What the Agent Does

![Critic data flow](images/critic-data-flow.png)

*Source: [images/critic-data-flow.puml](images/critic-data-flow.puml). After editing it, re-render with `java -jar /opt/plantuml/plantuml.jar -tpng docs/how-to-guide/images/critic-data-flow.puml`.*

**Input**: one request, in one of three forms (see [section 4](#4-writing-good-input)):
*   a full review: the brief, the Key Strategic Insights, the three captions, the Designer's blocks, and a line "Captions without an image: …";
*   a re-review, labelled `RE-REVIEW (after revision round N of 2)`, with the same contents after a revision;
*   a standalone request: captions only, images only, or both.

**Output**: the verdict and nothing else:

```text
**POSTS REVIEW:**
- Score: 3/10
- Status: NEEDS_REVISION
- What Works: All captions: the product is named.
- Issues: All captions: a full review needs three captions, and only two were provided; Caption 1: no CTA line, and 2 hashtags where the contract is 5-10; Caption 2: no CTA line, and 2 hashtags where the contract is 5-10.
- Suggestions: All captions: add a third caption in a distinct register; Caption 1: open with a specific hook about afternoon focus and end with one CTA line; Caption 2: add 5-10 niche hashtags such as #hydrationtracking.

**VISUALS REVIEW:**
- Score: 2/10
- Status: NEEDS_REVISION
- What Works: None
- Issues: Caption 1: the image is a flat colour field with no product or scene.
- Suggestions: Caption 1: show the charcoal EcoFlow bottle on a bedside table with its name printed clearly.

**OVERALL ASSESSMENT:**
- All Approved: NO
- Priority Revisions: All captions: add the missing third caption and a CTA line to each caption.
- Overall Score: 2/10
```

This is `tests/fixtures/verdicts/weak.md`; `tests/fixtures/verdicts/strong.md` is an approved one.

| Field | Rule |
| --- | --- |
| `Score` | `X/10`, from 1 to 10. VISUALS may be `N/A` when no image was reviewed |
| `Status` | POSTS: `APPROVED` (7–10) or `NEEDS_REVISION` (1–6). VISUALS: the same, or `NOT_REVIEWED` |
| `Issues`, `Suggestions`, `Priority Revisions` | Points separated by `; `, each starting `Caption N:` or `All captions:`, one caption number per point; `None` if there is nothing to report |
| `All Approved` | `YES` only if POSTS is APPROVED and VISUALS is APPROVED or NOT_REVIEWED |
| `Overall Score` | The lower of the POSTS and VISUALS scores (the POSTS score when VISUALS is N/A) |

The caption numbers are what make the verdict usable: the Creative Director sends the POSTS points to the Copywriter and the VISUALS points to the Designer, and they revise only the captions named.

**The posts**: hard checks first. If a full review has other than three captions, a caption has no `**Caption N: Title (Register)**` heading, has fewer than 5 or more than 10 hashtags, has no single `CTA:` line, or includes something the brief says to avoid, POSTS is NEEDS_REVISION with a score of at most 6, and Issues names the failing check with what was counted. Then judgement sets the score: hook, distinct registers, brand voice, CTA, engagement.

**The images**: the agent calls `review_image` once per `gs://` URI, all in one step, so the reviews run at the same time. The tool:
1. checks that the URI starts with `gs://` and ends in `.png`, `.jpg`, `.jpeg`, or `.webp`;
2. sends the image (by URI, never as bytes) and a review prompt to Gemini, at temperature 0.2, with a JSON answer schema;
3. checks the image rules below; a hard-rule breach caps the score at 6 and puts "Rule breach: …" first in Issues;
4. derives the status from the score (7 or more is APPROVED) and returns `score`, `approval_status`, `what_works`, `issues`, and `suggestions`.

The agent uses those results as they are: VISUALS takes the lowest image score, and is NEEDS_REVISION if any image needs revision.

**Image rules**. Hard rules, each a breach: a visible real brand logo or wordmark (a fruit logo on a laptop, a brand name on a power bank); the product's name missing or misspelt, including look-alike characters such as "ΞcoFlow"; prominent readable text other than the product's name; a recognisable real person; a different product. Soft rules lower the score only: small incidental text such as key legends, small product-detail drift, unmarked objects that look like real products.

**Missing images and errors**: a caption whose block says `Generated: ERROR - …`, or that is listed under "Captions without an image", gets `Caption N: no image was generated` and makes VISUALS NEEDS_REVISION; the agent does not call the tool for it. A tool error gets `Caption N: review failed: <message>` and does the same. Both name the cause, so the Director can decide what to do.

**Placeholders**: an image is skipped, with no review call, only when both of these hold: the Critic's own `image_backend` is `placeholder`, and the object name starts with `ph-`, which is how the Designer names its placeholder images. The result has no score, and the verdict reports it as not reviewed ([section 5](#5-checking-the-output)). A real image is always reviewed, whatever the setting.

**In the full pipeline** (M6):
1. The Creative Director sends the Critic the brief, the Key Strategic Insights, the three captions, the Designer's full blocks, and "Captions without an image: …".
2. If All Approved is NO, it sends the POSTS points to the Copywriter and the VISUALS points to the Designer, for at most two revision rounds.
3. After each round it sends a `RE-REVIEW` with everything again: the Critic keeps no memory between requests.

| Detail | Value |
| --- | --- |
| ADK agent name | `critic` (`agents/critic/agent.py`) |
| CLI name | `critic` |
| Description (agent card) | "Creative critic for reviewing campaign materials and providing constructive feedback" |
| Tool | `review_image(gcs_uri, concept_name, campaign_context)` in `agents/critic/image_review_tool.py` |
| Text model | `gemini.model` in `config.yaml` (`GEMINI_MODEL`); 3 attempts from 5 s, 120 s timeout |
| Review model | The same model, called by the tool; 3 attempts on 429/500/503/504, doubling from 5 s, 120 s timeout |
| Image backend | `image_backend` (`IMAGE_BACKEND`): only decides whether `ph-` images are skipped |
| Local port | `port_base` + 3 (default 8084) |
| Verdict parser | `campaign_foundry.verdict.parse_verdict()`; the caption checker is `campaign_foundry.captions.check_captions()` |

* * *

## 2. Before You Start

*   Finish the [setup guide](how-to-set-up-campaign-foundry.md) through Step 11, so that `config.yaml` exists, ADC works, the images bucket exists, and `uv run adk web agents` lists the six agents.
*   Check the settings the Critic reads:

    ```bash
    uv run python -m campaign_foundry.config | grep -E 'GEMINI_MODEL|GCS_IMAGES_BUCKET|IMAGE_BACKEND'
    ```

    A variable set in your shell wins over `config.yaml` at run time.
*   Decide whether you want images reviewed. With `image_backend: placeholder`, `ph-` images are skipped at no cost; every other image is reviewed and billed as one multimodal call.
*   For a campaign review you need captions and Designer blocks. The saved samples are:

    | File | What it is |
    | --- | --- |
    | `tests/fixtures/ecoflow-captions.md` | Three good captions |
    | `tests/fixtures/ecoflow-design.md` | Three Designer blocks pointing at `gs://{bucket}/campaign-images/fixture-strong-N-….png`; replace `{bucket}` with your bucket name |
    | `tests/fixtures/weak-captions.md` | Two weak captions: no CTA, two hashtags each |
    | `tests/fixtures/images/` | The images behind the blocks: three strong ones and two that break the image rules |

    The `fixture-*` objects are uploaded by the live tests the first time they run ([section 3.3](#33-live-tests)). Run those once before using the fixture blocks by hand.

Run every command below from the repository root:

```bash
cd /path/to/campaign-foundry
```

* * *

## 3. Ways to Run It

| Way | Status | Best for |
| --- | --- | --- |
| [ADK dev UI](#31-adk-dev-ui) | Works | Trying requests and seeing each `review_image` call and result |
| [Local A2A service](#32-local-a2a-service) | Works | Checking the agent card the Creative Director will use |
| [Live tests](#33-live-tests) | Works | A one-command check of the tool, the format, and the aggregation rules |
| [Placeholder images](#34-develop-without-review-costs) | Works | Developing the flow without billed image reviews |
| [`cfoundry agent critic`](#35-the-cfoundry-command) | **Works** (M6) | Scripted reviews that branch on approval |
| Through the Creative Director (`cfoundry run`) | **Works** (M6) | A full campaign with revisions |

### 3.1 ADK Dev UI

```bash
uv run adk web agents --port 8086
```

Open http://127.0.0.1:8086 and pick **`critic`** from the agent list. To build a full-review message from the fixtures, print it in a terminal and paste it:

```bash
BUCKET=$(uv run python -m campaign_foundry.config | sed -n 's/^GCS_IMAGES_BUCKET=//p')
{ echo "Review these campaign materials."; echo; echo "CAMPAIGN BRIEF:"; echo; cat data/briefs/ecoflow.md
  echo; echo "INSTAGRAM CAPTIONS:"; echo; cat tests/fixtures/ecoflow-captions.md
  echo; echo "DESIGNER BLOCKS:"; echo; sed "s/{bucket}/$BUCKET/" tests/fixtures/ecoflow-design.md
  echo; echo "Captions without an image: none"; } > /tmp/critic-request.txt
```

This leaves out the Key Strategic Insights. For a review like the Director's, add a `KEY STRATEGIC INSIGHTS:` section after the brief, with that section of the Strategist's output (the live tests take it from `tests/fixtures/ecoflow-research.md`). Then send one of these:

| Try | Message | Expected |
| --- | --- | --- |
| Strong sample | `/tmp/critic-request.txt` | Three `review_image` calls in one step; POSTS and VISUALS 7 or more; All Approved YES |
| Weak captions | The same request with `tests/fixtures/weak-captions.md` as the captions | POSTS NEEDS_REVISION, at most 6, naming the missing CTA lines, the hashtag counts, and the missing third caption |
| Captions only | The brief and the captions, no blocks | VISUALS `N/A`, `NOT_REVIEWED`; All Approved follows POSTS |
| Missing image | The strong request with block 2's `Generated:` line set to `ERROR - quota exhausted` | `Caption 2: no image was generated`; two tool calls; VISUALS NEEDS_REVISION |
| Rule breach | The strong request with block 2's URI ending in `fixture-breach-2-apple-logo-misspelt.png` | VISUALS 6 or less; `Caption 2: Rule breach: …` and a concrete suggestion for caption 2 |

**See the tool calls**: in the left-hand trace panel, each `review_image` call shows the URI, the concept name, and the campaign context the agent built; each response shows the score and status. VISUALS must equal the lowest tool score.

Stop the dev UI with `Ctrl-C`.

### 3.2 Local A2A Service

```bash
HOST=127.0.0.1 uv run python agents/critic/agent.py
```

With no `PORT`, it listens on 8084. In a second terminal:

```bash
curl -s http://127.0.0.1:8084/.well-known/agent.json | python3 -m json.tool
```

The card shows `"name": "critic"` and the description from the table in section 1. If you changed `port_base`, pass `PORT` explicitly (`port_base` + 3). Stop the server with `Ctrl-C`.

The deployed service always reviews images: `IMAGE_BACKEND` is never passed to Cloud Run.

### 3.3 Live Tests

```bash
# The tool alone: a strong image, both rule-breach images, and a plain colour image
uv run pytest -m live tests/test_critic.py -k tool -s

# The agent: the strong sample, the weak sample, and a rule-breach image swapped into caption 2
uv run pytest -m live tests/test_critic.py -k agent -s
```

The first run uploads the fixture images to `gs://<bucket>/campaign-images/fixture-*`; later runs reuse them. The tests never delete them, and the cleanup commands in the [Designer guide](how-to-use-the-designer.md#31-adk-dev-ui) leave them alone.

| Test | Passes when |
| --- | --- |
| Tool, strong | Score 7 or more, APPROVED |
| Tool, breach (×2) | Score 6 or less, Issues start with "Rule breach:" |
| Tool, weak | Score 6 or less |
| Agent, strong | The verdict parses, VISUALS is the lowest tool score, the aggregation rules hold, and All Approved is YES. One retry is allowed, because the model's judgement varies a little between runs |
| Agent, weak | POSTS is NEEDS_REVISION at 6 or less, its flags match `check_captions()`, and caption 2 reports `no image was generated` |
| Agent, breach | VISUALS is NEEDS_REVISION and names caption 2, with a concrete suggestion |

Every agent test also checks that each point starts with `Caption N:` or `All captions:`, and never with "Caption 1 & 2:". The tool tests make 4 review calls, the agent tests about 8. The offline tests (`uv run pytest -q`) check the tool, the parser, and the instruction with faked clients, at no cost.

### 3.4 Develop Without Review Costs

With `image_backend: placeholder` in `config.yaml`, the Designer stores plain colour images named `ph-…`, and the Critic skips them:

*   all images placeholders: VISUALS is `Score: N/A`, `Status: NOT_REVIEWED`, `What Works: Placeholder images (development backend): content not reviewed.`, and All Approved follows POSTS;
*   some placeholders: each is noted as `Caption N: placeholder, not reviewed`, and the real images set the VISUALS score.

Both conditions are needed. A `ph-` image is reviewed (and scores low) when the Critic runs with `image_backend: gemini`, and a real image is reviewed whatever the setting. So the fixture images are always reviewed, and a placeholder run can never approve real images unseen.

It is good for checking the flow: the verdict format, POSTS, missing images, the Director's routing. It cannot check the image rules or visual quality.

### 3.5 The `cfoundry` Command

**Works** (M6, `m6-cli`): the command runs the agent in this process, with no server or port to manage. [`cfoundry` CLI index](cfoundry-cli.md#single-agents-cfoundry-agent-) has every runner and a chained example.

**Usage**:

```bash
uv run cfoundry agent copy -f data/briefs/ecoflow.md -r research.md > captions.md
uv run cfoundry agent design -f data/briefs/ecoflow.md -c captions.md -r research.md > design.md
uv run cfoundry agent critic -f data/briefs/ecoflow.md -c captions.md -d design.md -r research.md
```

**Options**:

| Option | Meaning |
| --- | --- |
| `--brief`, `-b TEXT` | The brief (exactly one of `--brief` / `--brief-file`) |
| `--brief-file`, `-f PATH` | Read the brief from a file; `-` reads stdin |
| `--captions`, `-c PATH` | Optional: the Copywriter's output. Contract problems found by `check_captions()` are warned about on stderr |
| `--design`, `-d PATH` | Optional: the Designer's output. URIs, concept names, and `Generated: ERROR` lines are read from it, and "Captions without an image" is computed |
| `--research`, `-r PATH` | Optional: the Strategist's output; only Key Strategic Insights is sent |
| `--verbose` | Diagnostics on stderr: model, session ID, each `review_image` call with score, status, and duration |
| `--json` | Deferred |

**Output**: the verdict on stdout and nothing else.

**Exit codes**:

| Code | Meaning |
| --- | --- |
| 0 | All Approved: YES |
| 3 | All Approved: NO |
| 1 | Runtime failure, or a reply `parse_verdict()` rejects |
| 2 | Usage or configuration error: no brief, an unreadable file, a broken `config.yaml` |

A script can then branch on approval: `if uv run cfoundry agent critic …; then publish; fi`.

* * *

## 4. Writing Good Input

| Form | What to send | What it does |
| --- | --- | --- |
| Full review | The brief, `KEY STRATEGIC INSIGHTS:`, `INSTAGRAM CAPTIONS:` with three captions, `DESIGNER BLOCKS:` with the full blocks, and `Captions without an image: none` (or the numbers) | POSTS hard checks and judgement; one `review_image` call per URI; a full verdict |
| Re-review | `RE-REVIEW (after revision round N of 2)`, then the same sections with the latest captions and blocks, revised or not | A fresh review: no memory of round 1 |
| Standalone | Captions only, images only (`gs://` URIs with a short context), or both | POSTS and/or VISUALS; NOT_REVIEWED for whatever is missing |

Tips:
*   **Send the Designer's blocks whole**, every line. The `Concept name:` ties each image to its caption number, the `Generated:` line holds the URI or the error, and the `Format:` line is checked against the real size.
*   **Use `gs://` URIs**, never the one-hour HTTPS links: the tool refuses anything else.
*   **Send the brief**, not a summary. The hard check "nothing the brief says to avoid" and the campaign context for each image come from it.
*   **List captions without an image.** Otherwise a missing block is easy to overlook.
*   **Do not ask the Critic to fix things.** It reviews only; the Copywriter and the Designer revise.

* * *

## 5. Checking the Output

Reading a verdict:

| You see | It means |
| --- | --- |
| `Caption 2: …` in VISUALS Issues | Caption 2's image needs work; the Designer regenerates only that one |
| `All captions: …` | A point about the whole set, such as a missing third caption |
| `Caption 2: Rule breach: …` | Caption 2's image broke a hard image rule; its score is 6 or less |
| `Caption 2: no image was generated` | The Designer returned `Generated: ERROR` for caption 2, or listed it as missing |
| `Caption 2: review failed: …` | The review call failed; the message names the cause ([section 6](#6-troubleshooting)) |
| VISUALS `N/A`, `NOT_REVIEWED`, "No images provided for review." | The request had no images |
| VISUALS `N/A`, `NOT_REVIEWED`, "Placeholder images …" | Every image was a skipped placeholder |
| `Caption 2: placeholder, not reviewed` | That one image was skipped; the others set the score |
| VISUALS NEEDS_REVISION with a score of 7 or more | A missing image or a failed review; the score covers only the images that were reviewed |

Use this as a quick check, or as the M4 self-check:

- [ ] The reply starts with `**POSTS REVIEW:**` and has the three sections in order, with nothing before or after.
- [ ] Every score is `X/10` (VISUALS may be `N/A`), and every status is one of the allowed values.
- [ ] Every Issues, Suggestions, and Priority Revisions point starts with `Caption N:` or `All captions:`, one caption number per point.
- [ ] Suggestions name concrete changes ("describe the laptop as an unbranded generic laptop"), not directions ("improve brand alignment").
- [ ] The trace shows one `review_image` call per URI, all in one step, and VISUALS equals the lowest tool score.
- [ ] All Approved and Overall Score follow the rules in section 1.
- [ ] No caption that is not in the request is mentioned.

To check a verdict in code:

```bash
uv run python -c "
import sys
from campaign_foundry.verdict import parse_verdict, rule_problems
v = parse_verdict(open(sys.argv[1]).read())
print(v.all_approved, v.overall_score, rule_problems(v))
" tests/fixtures/verdicts/strong.md
```

`parse_verdict()` raises `VerdictFormatError`, naming the field, on any format drift; `rule_problems()` returns `[]` when the aggregation rules hold.

* * *

## 6. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `parse_verdict()` rejects the reply, or there is text before `**POSTS REVIEW:**` | Format drift, often from an edited instruction | Check `SYSTEM_INSTRUCTION` in `agents/critic/agent.py` against the format block; run `uv run pytest -q tests/test_critic.py` |
| `Caption N: review failed: image gs://… not found` | The object was deleted (for example by a cleanup) or the URI is stale | Regenerate the image with the Designer, or rerun the live tests to upload the fixtures again |
| `review failed: no read access to gs://… for Vertex AI` (403) | The principal calling Vertex AI cannot read the bucket | Locally, check your ADC account's access to the bucket. On Cloud Run, the grant is decided in M6 |
| `review failed: unsupported image type …` or `a gs:// URI is required` | The URI is not `gs://…` or does not end in `.png`, `.jpg`, `.jpeg`, or `.webp` | Send the Designer's `gs://` URI, not an HTTPS link |
| `review failed: 429: review quota exhausted after retries` | The shared quota is busy; the tool already retried 3 times | Wait a few minutes and send it again |
| Everything is `NOT_REVIEWED` in development | `image_backend: placeholder` and the images are `ph-…` | Expected. Set `image_backend: gemini` for the Designer and the Critic to review real images |
| A `ph-` image scored 1 or 2 | The Critic runs with `image_backend: gemini`, so the coloured square was reviewed | Run the Critic with the same backend as the Designer |
| The strong sample is NEEDS_REVISION | The model's judgement varied, or a fixture image changed | Run again; the live test allows one retry. Two NO verdicts in a row is worth investigating: check the tool scores in the trace |
| A good image gets "Rule breach:" | It shows a real logo, a misspelt name, or readable text, often on a laptop, power bank, or headphones | Follow the suggestion; the Designer's prompts describe every prop as unbranded ([Designer guide](how-to-use-the-designer.md)) |
| `Caption 1 & 2:` or a caption that does not exist in the verdict | An old instruction | Check `agents/critic/agent.py`; the live agent tests catch both |
| `Address already in use` on port 8084 | Another service is on that port | Find it with `ss -ltnp 'sport = :8084'`, stop it by its PID, or set `PORT` explicitly |

* * *

## 7. Related Documents

*   [`cfoundry` CLI index](cfoundry-cli.md): every command, its status, and its guide.
*   [How to Use the Designer](how-to-use-the-designer.md): the images this agent reviews, the `ph-` placeholders, and the cleanup commands.
*   [How to Use the Copywriter](how-to-use-the-copywriter.md): the captions this agent reviews.
*   [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md).
*   Requirements: [`openspec/specs/critic/spec.md`](../../openspec/specs/critic/spec.md).
*   Design decisions (D1–D26) and the verification record: [`openspec/changes/archive/2026-12-07-m4-critic/`](../../openspec/changes/archive/2026-12-07-m4-critic/) (`design.md`, `tasks.md`).
*   Project context: `docs/design-docs/project_context.md` §3.2 (verdict format), §3.4 (image handling), §4.4 (Critic), §2.4 (hand-off contracts), §7.2 (K4, K12–K14).
