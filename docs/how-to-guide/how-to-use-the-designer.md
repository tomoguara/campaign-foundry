# How to Use the Designer

The Designer is the third specialist in the Campaign Foundry pipeline. Give it a campaign brief and the Copywriter's three captions, and it returns one visual concept per caption. It also generates a real image for each one with Gemini's native image model, stores it in Cloud Storage, and returns its `gs://` URI, never the image bytes.

This guide explains what the agent does and every way to run it, including the `cfoundry agent design` command and a placeholder mode for development without image costs.

| | |
| --- | --- |
| **Prerequisite** | A working local setup: [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md), through Step 11, including the images bucket |
| **Cost** | Per request: a few cents of text-model calls plus one billed image call per image (three for a campaign). With `image_backend: placeholder`, only the text calls are billed ([section 3.4](#34-develop-without-image-costs)) |
| **Time** | 15–30 seconds per request; longer when the image quota is busy and calls are retried |

> **Status (2026-12-06)**: the agent works in the ADK dev UI, as a local A2A service, and through its live tests. Since M6 (2026-12-09) it also runs from the command line, `cfoundry agent design` ([section 3.5](#35-the-cfoundry-command)), and as part of a full campaign through the Creative Director (`cfoundry run`).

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

![Designer data flow](images/designer-data-flow.png)

*Source: [images/designer-data-flow.puml](images/designer-data-flow.puml). After editing it, re-render with `java -jar /opt/plantuml/plantuml.jar -tpng docs/how-to-guide/images/designer-data-flow.puml`.*

**Input**: one request, in one of three forms (see [section 4](#4-writing-good-input)):
*   a brief plus captions, sometimes with research;
*   a standalone request such as "Design one Instagram image for …";
*   a revision request with the captions, the current concepts and their URIs, and the Critic's feedback.

**Output**: one block per caption, in caption order, and nothing before or after them:

```text
**For Caption 2: "Compounding Cognitive Focus (Inspirational)"**

Concept: The Cognitive Flow State
- Concept name: caption-2-cognitive-flow-focus
- Prompt: A close-up shot of a minimalist matte smart water bottle on a clean, modern white desk …
- Generated: gs://<bucket>/campaign-images/caption-2-cognitive-flow-focus-cffa9e3c.png
- Style: Premium lifestyle
- Colors: Fresh leaf greens (#81C784), bright whites (#FFFFFF), and soft grays (#F5F5F5)
- Mood: Focused, aspirational, and clear.
- Format: 4:5 portrait (928x1152)
```

| Line | Rule |
| --- | --- |
| Heading | `**For Caption [N]: "[Title]"**`, the caption's full title, register included |
| `Concept:` | A short name for the visual theme |
| `Concept name:` | `caption-<N>-<slug>`: the caption number, then lowercase words joined by hyphens. The number is what links an image to its caption; the Creative Director and the Critic use this name |
| `Prompt:` | The full prompt sent to the image model |
| `Generated:` | The image's `gs://` URI, or `ERROR - <message>` if no image could be made |
| `Style:`, `Colors:`, `Mood:` | The visual direction |
| `Format:` | The ratio, the orientation, and the real size of the stored file: `4:5 portrait (928x1152)` or `1:1 square (1024x1024)` |

**The images**: the agent calls its `generate_image` tool once per caption, all in one step, so the images are generated at the same time. The tool:
1. sends the prompt to the image model with the aspect ratio twice: as a hint at the end of the prompt ("Generate this as a portrait 4:5 image.") and as the model's `aspect_ratio` setting;
2. takes the first image the model returns;
3. uploads it to `gs://<gcs.images_bucket>/campaign-images/<concept name>-<8 hex characters>.png`, with object metadata naming the model, the ratio, the concept name, and the first 500 characters of the prompt;
4. returns the URI, the concept name, the ratio, the MIME type, and the width and height, never the bytes.

The sizes are what the model produces: 1024×1024 for square and 928×1152 for portrait. They are not Instagram's 1080 px display sizes; Instagram rescales on upload.

**Image rules**: portrait 4:5 unless the brief asks for 1:1. Before writing prompts, the agent writes one description of the product, with its name printed clearly on it in a plain sans-serif font, written as the brief writes it ("EcoFlow"), followed by a sentence that spells the name letter by letter ("The name on the bottle is spelled exactly E-c-o-F-l-o-w."), and uses it word for word in every prompt, so the product looks the same in every image and its name is readable. No other words, captions, or hashtags in the image, and no readable text on screens. No real brand logos or competitor products: every prompt describes each device and prop as unbranded ("an unbranded generic laptop with a plain matte lid"), because the image model otherwise adds real logos to laptops, power banks, and headphones. No recognisable real people, and nothing the brief says to avoid. The Critic checks the result (M4).

**If an image fails**: the block says `Generated: ERROR - <message>` and the agent carries on with the other captions. If the model refused an image, the agent rewrites that prompt once and tries again first.

**In the full pipeline**:
1. The Creative Director sends the Designer the brief, the three captions, and the Strategist's Key Strategic Insights.
2. It shows each image in the dev UI and sends the URIs, with their concept names, to the Critic. It also tells the Critic which captions have no image.
3. If the Critic marks the visuals NEEDS_REVISION, the Director sends a revision request back, for at most two rounds per campaign. Only the images the feedback names (or whose caption was retitled) are regenerated; the others keep their URIs.
4. The Director turns the current URIs into one-hour HTTPS links for the Project Manager and the final presentation.

| Detail | Value |
| --- | --- |
| ADK agent name | `designer` (`agents/designer/agent.py`) |
| CLI name | `design` |
| Description (agent card) | "Creative visual designer for generating social media image concepts" |
| Tool | `generate_image(concept_name, image_prompt, aspect_ratio)` in `agents/designer/image_gen_tool.py` |
| Text model | `gemini.model` in `config.yaml` (`GEMINI_MODEL`); 3 attempts from 5 s, 120 s timeout |
| Image model | `gemini.image_model` (`GEMINI_IMAGE_MODEL`, default `gemini-3.1-flash-image`) on `gcp.location` (`global`); 5 attempts on 429/500/503/504, backoff from 30 s, 180 s timeout |
| Images bucket | `gcs.images_bucket` (`GCS_IMAGES_BUCKET`) |
| Image backend | `image_backend` (`IMAGE_BACKEND`): `gemini` (default) or `placeholder` |
| Local port | `port_base` + 2 (default 8083) |
| Cloud Run request timeout | 600 s (the other specialists have 300 s) |

* * *

## 2. Before You Start

*   Finish the [setup guide](how-to-set-up-campaign-foundry.md) through Step 11, so that `config.yaml` exists, ADC works, the images bucket exists, and `uv run adk web agents` lists the six agents.
*   Check the three image settings:

    ```bash
    uv run python -m campaign_foundry.config | grep -E 'GCS_IMAGES_BUCKET|GEMINI_IMAGE_MODEL|IMAGE_BACKEND'
    ```

    This shows what `config.yaml` sets; a variable set in your shell wins over it at run time. `GCS_IMAGES_BUCKET` must be a bucket name with no `gs://` prefix.
*   Decide on the image backend. While you develop, use `image_backend: placeholder` ([section 3.4](#34-develop-without-image-costs)); use `gemini` when you want real images.
*   For a campaign request you need captions. Use the Copywriter (see [How to Use the Copywriter](how-to-use-the-copywriter.md)), or the saved sample in `tests/fixtures/ecoflow-captions.md`.

Run every command below from the repository root:

```bash
cd /path/to/campaign-foundry
```

* * *

## 3. Ways to Run It

| Way | Status | Best for |
| --- | --- | --- |
| [ADK dev UI](#31-adk-dev-ui) | Works | Trying requests and seeing the images inline |
| [Local A2A service](#32-local-a2a-service) | Works | Checking the agent card the Creative Director will use |
| [Live tests](#33-live-tests) | Works | A one-command check of the tool and of the block format |
| [Placeholder mode](#34-develop-without-image-costs) | Works | Developing without billed image calls |
| [`cfoundry agent design`](#35-the-cfoundry-command) | **Works** (M6) | Scripted runs, piping captions in from `cfoundry agent copy` |
| Through the Creative Director (`cfoundry run`) | **Works** (M6) | A full campaign, with Critic reviews and revisions |

### 3.1 ADK Dev UI

```bash
uv run adk web agents --port 8086
```

Open http://127.0.0.1:8086 and pick **`designer`** from the agent list. Then send one of these:

| Try | Message | Expected |
| --- | --- | --- |
| Brief + captions | The contents of `data/briefs/ecoflow.md`, a blank line, `INSTAGRAM CAPTIONS:`, then the contents of `tests/fixtures/ecoflow-captions.md` | Three blocks, three images shown inline, three objects in the bucket |
| Standalone | `Design one Instagram image for the EcoFlow Smart Water Bottle.` | One block with a `gs://` URI |
| Square | The brief + captions with an extra brief line `- Image format: 1:1` | Every `Format:` line reads `1:1 square (1024x1024)` |
| Revision | `REVISION (round 1 of 2): …` with the captions, the blocks from the first try, and feedback about caption 2 only (see [section 4](#4-writing-good-input)) | Only caption 2 gets a new URI; blocks 1 and 3 come back unchanged |

**See the tool calls**: in the left-hand trace panel, the three `generate_image` calls appear together in one step, and each response holds a `gs://` URI and the image size, with no image data. The images are shown inline because the dev UI keeps them as artifacts.

**See the images in the bucket**:

```bash
gcloud storage ls -l "gs://$(uv run python -m campaign_foundry.config | sed -n 's/^GCS_IMAGES_BUCKET=//p')/campaign-images/"
```

**Delete images you no longer need**. Every request stores new objects, and nothing removes them except teardown. This is quicker than deleting them one by one in the Cloud Console:

```bash
BUCKET=$(uv run python -m campaign_foundry.config | sed -n 's/^GCS_IMAGES_BUCKET=//p')
gcloud storage rm "gs://$BUCKET/campaign-images/caption-*"   # generated images (gemini)
gcloud storage rm "gs://$BUCKET/campaign-images/ph-*"        # placeholder images (section 3.4)
```

With the bucket name written out, the first command is, for example, `gcloud storage rm 'gs://campaign-foundry-txo357-campaign-images/campaign-images/caption-*'`. Quote the pattern so your shell does not expand it. A pattern that matches nothing makes `gcloud` report "matched no objects" and exit non-zero; nothing is deleted. The commands delete objects only, never the bucket, which the Designer and the tests still need. They leave the Critic's test fixtures (`campaign-images/fixture-*`) alone; the Critic's live tests upload those again if they are missing.

Stop the dev UI with `Ctrl-C`.

### 3.2 Local A2A Service

This runs the agent as a stand-alone A2A server, the same way it runs on Cloud Run:

```bash
HOST=127.0.0.1 uv run python agents/designer/agent.py
```

With no `PORT`, it listens on 8083. In a second terminal, fetch its agent card:

```bash
curl -s http://127.0.0.1:8083/.well-known/agent.json | python3 -m json.tool
```

The card shows `"name": "designer"` and the description from the table in section 1. If you changed `port_base` in `config.yaml`, pass `PORT` explicitly (`port_base` + 2). As a service, the agent keeps no artifact copies of the images; the bucket holds them. Stop the server with `Ctrl-C`.

### 3.3 Live Tests

Two tests write real objects to the images bucket and delete them afterwards. They use the image backend set in `config.yaml`:

```bash
# The tool alone: one square and one portrait image, checked for shape and metadata
uv run pytest -m live tests/test_designer.py -k tool -s

# The agent: the brief + tests/fixtures/ecoflow-captions.md -> three blocks in the right format
uv run pytest -m live tests/test_designer.py -k agent -s
```

Each test prints the backend and the models it used. The tool test passes when both objects exist with ratios of about 1.0 and 0.8 and the right metadata. The agent test passes when the reply has three blocks in caption order, with the full caption titles, a `caption-<N>-…` concept name, a `gs://` URI whose object exists, and a `Format:` size equal to the stored file's.

With `image_backend: gemini`, the tool test bills two images and the agent test three. The offline tests (`uv run pytest -q`) check the tool, the instruction, and the wiring with faked clients, at no cost.

### 3.4 Develop Without Image Costs

Set this in `config.yaml`:

```yaml
image_backend: placeholder
```

The tool then skips the image model and stores a plain, single-colour PNG at the real sizes (1024×1024 or 928×1152). Each image gets a different colour, so a regenerated image visibly changes. Everything else is the same as with Gemini: the upload, the metadata (with `model: placeholder`), the tool result, and the agent's blocks. The only difference is the object name, which starts with `ph-` (`campaign-images/ph-caption-2-…-3fa9c1d2.png`); the concept name in the result and the block has no prefix. The Critic uses the prefix to recognise a placeholder: with its own `image_backend: placeholder`, it reports a `ph-` image as "content not reviewed" instead of scoring a coloured square ([How to Use the Critic](how-to-use-the-critic.md)). The Director's image links show the `ph-` label. You pay only for the text model.

It is good for checking the flow: block format, concept names, which captions a revision regenerates, error handling, the Director's link and display tools. It cannot check the images themselves: content and the image rules, refused prompts, the image quota, or real timing.

When you want real images, set `image_backend: gemini` (or remove the line) and run the live tests or the dev UI again. To switch for one command without editing the file, set the variable in the shell, which always wins over `config.yaml`:

```bash
IMAGE_BACKEND=gemini uv run adk web agents --port 8086
IMAGE_BACKEND=placeholder uv run pytest -m live tests/test_designer.py -s
```

`cfoundry agent design --image-backend` makes the same choice for one run ([section 3.5](#35-the-cfoundry-command)), and `cfoundry dev up --image-backend` for the local services a `cfoundry run --local` campaign calls. `IMAGE_BACKEND` is never passed to Cloud Run, so deployed services always generate real images, whatever your `config.yaml` says.

### 3.5 The `cfoundry` Command

**Works** (M6, `m6-cli`): the command runs the agent in this process, with no server or port to manage. [`cfoundry` CLI index](cfoundry-cli.md#single-agents-cfoundry-agent-) has every runner and a chained example.

**Usage**:

```bash
# One image from a one-line request
uv run cfoundry agent design --brief "Design one Instagram image for the EcoFlow Smart Water Bottle"

# A campaign: captions saved from the Copywriter, plus the Strategist's research
uv run cfoundry agent copy -f data/briefs/ecoflow.md -r research.md > captions.md
uv run cfoundry agent design -f data/briefs/ecoflow.md --captions captions.md --research research.md

# Also save the images locally
uv run cfoundry agent design -f data/briefs/ecoflow.md -c captions.md --download images/
```

**Options**:

| Option | Meaning |
| --- | --- |
| `--brief`, `-b TEXT` | The brief or image request (exactly one of `--brief` / `--brief-file`) |
| `--brief-file`, `-f PATH` | Read the brief from a file; `-` reads stdin |
| `--captions`, `-c PATH` | Optional: the Copywriter's plain-text output |
| `--research`, `-r PATH` | Optional: the Strategist's output; only its Key Strategic Insights section is sent, as the Director does |
| `--download DIR` | Also save each image as `DIR/<concept name>.<ext>` |
| `--image-backend gemini\|placeholder` | Override `image_backend` for this run only (design D22) |
| `--verbose` | Diagnostics on stderr: models, session ID, each `generate_image` call |
| `--json` | Deferred |

**Output**: the blocks on stdout and nothing else. On stderr, it warns if a block count differs from the caption count, a block shows `Generated: ERROR`, a `Concept name:` line is missing, or a `Format:` size differs from the tool's.

**How it runs**: in-process, with an ADK runner around the same `root_agent` the service uses, so the image artifacts are kept for `--download`. Revision requests are not part of the CLI; the Creative Director sends those.

**Exit codes**:

| Code | Meaning |
| --- | --- |
| 0 | At least one image was made |
| 1 | No image was made, or a runtime failure |
| 2 | Usage or configuration error: no brief, an unreadable file, a broken `config.yaml`, or no images bucket |

* * *

## 4. Writing Good Input

The agent recognizes three request forms:

| Form | What to send | What it does |
| --- | --- | --- |
| Brief + captions | The brief, then the captions in the Copywriter's format (`**Caption [N]: [Title] ([Register])**`), optionally followed by research or Key Strategic Insights | One concept and one image per caption, in caption order |
| Standalone | A request with no captions, such as "Design two Instagram images for …" | One concept and image per image asked for, or one if no number is given |
| Revision | `REVISION (round N of 2)`, the captions, the current blocks with their URIs, the Critic's feedback, and optionally a `RETITLED CAPTIONS` list | Regenerates the captions the feedback names and every retitled caption; feedback that names no caption regenerates all. Every other block comes back unchanged, URI included |

Brief lines the Designer reads:

| Line | Effect |
| --- | --- |
| `- Image format: 1:1` | Square images. Without it, every image is 4:5 portrait. No other ratio is possible |
| `- Avoid: …` | Things the images must not show (colours, settings, competitor names) |
| `- Brand Voice: …` | Steers style, colours, and mood |

Tips:
*   **Send the captions in the Copywriter's format.** The caption numbers become the concept names, which is how images stay linked to their captions through revisions.
*   **Name captions in revision feedback** ("caption 2 feels too dark"). Feedback that names no caption makes the agent regenerate every image, which costs three image calls.
*   **Ask for images, not copy.** The agent designs visuals only; it does not rewrite captions.

* * *

## 5. Checking the Output

Use this as a quick check, or as the M3 self-check:

- [ ] One block per caption, headed `**For Caption 1:` onwards, with nothing before the first or after the last.
- [ ] Each heading repeats the caption's full title, register included.
- [ ] Each `Concept name:` is `caption-<N>-…` with the right number, and appears in the `Generated:` URI.
- [ ] Each `Generated:` line is a `gs://` URI, and the object is in the bucket (`gcloud storage ls`).
- [ ] The dev UI trace shows URIs in the tool responses, never image data.
- [ ] `Format:` shows the real size: `4:5 portrait (928x1152)` by default, `1:1 square (1024x1024)` with `- Image format: 1:1`.
- [ ] The product looks the same in every image, with its name readable on it.
- [ ] The images contain no other words or screen text, and no logos, competitor products, or real people.
- [ ] In a revision: only the named or retitled captions have new URIs.

* * *

## 6. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `Generated: ERROR - Gemini returned no image (finish reason SAFETY …)` or `prompt was blocked` | The model refused the prompt; the agent already tried one rewrite | Remove anything that sounds like a real person, brand, or sensitive subject from the brief or the feedback, and send it again |
| `ERROR - bucket '<name>' not found …` | `gcs.images_bucket` is wrong, has a `gs://` prefix, or the bucket was deleted | Fix the name in `config.yaml`, or create the bucket (setup guide) |
| `ERROR - no write access to bucket …` (403) | Your account, or the Cloud Run service account, cannot create objects | Grant `roles/storage.objectCreator` on the bucket (the deploy does this for the service) |
| `ERROR - image model '<m>' not found at location …` | The image model is not available at `gcp.location` | Use `gcp.location: global` and check `gemini.image_model` |
| `ERROR - the image model … rejected image_config` | A different `gemini.image_model` does not accept the aspect-ratio setting | Switch back to `gemini-3.1-flash-image`, or report it: the tool would need a hint-only mode for that model |
| `ERROR - 429: image quota exhausted after retries`, or a slow reply | The shared image quota is busy; each call already retried 5 times, backing off from 30 s | Wait a few minutes and send it again. Deployed, the service allows 600 s per request |
| All images are plain single-colour squares or rectangles | `image_backend: placeholder` is set | Set `image_backend: gemini` for real images ([section 3.4](#34-develop-without-image-costs)) |
| No inline image in the dev UI | Placeholder images are plain on purpose; or you are calling the A2A service, which keeps no artifacts | Check `image_backend`; use the dev UI for previews, or list the bucket |
| The product name is missing or the product looks different between images | An old instruction, or a prompt that dropped the product description | Check that every `Prompt:` line repeats the same product description with the name; for a stronger result, add a brief line such as `- Visual notes: EcoFlow name clearly visible on the bottle` |
| Wrong shape | The brief has no `Image format` line (portrait is the default), or asks for a ratio other than 1:1 or 4:5 | Add `- Image format: 1:1` for square; other ratios are not supported |
| `Format:` says 928x1152, not 1080x1350 | That is the file's real size | Expected: the model returns 1024 px squares and 928×1152 portraits; Instagram rescales |
| `Address already in use` on port 8083 | Another service is on that port | Stop it, or set `PORT` explicitly |

* * *

## 7. Related Documents

*   [`cfoundry` CLI index](cfoundry-cli.md): every command, its status, and its guide.
*   [How to Use the Copywriter](how-to-use-the-copywriter.md): the captions this agent designs for.
*   [How to Use the Brand Strategist](how-to-use-the-brand-strategist.md): the research behind the Key Strategic Insights.
*   [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md).
*   Requirements: [`openspec/specs/designer/spec.md`](../../openspec/specs/designer/spec.md).
*   Design decisions (D1–D23) and the verification record: [`openspec/changes/archive/2026-12-06-m3-designer/`](../../openspec/changes/archive/2026-12-06-m3-designer/) (`design.md`, `tasks.md`).
*   Project context: `docs/design-docs/project_context.md` §4.3 (Designer), §3.4 (image handling), §2.4 (hand-off contracts), §7.2 (K9–K11).
