# How to Use the Brand Strategist

The Brand Strategist is the first specialist in the Campaign Foundry pipeline. Give it a campaign brief or a one-line research request, and it searches the web and returns a short market research brief in four fixed sections. It does research only: it never writes captions, copy, hashtags, or designs.

This guide explains what the agent does and every way to run it, including the `cfoundry agent strategist` command.

| | |
| --- | --- |
| **Prerequisite** | A working local setup: [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md), through Step 11 |
| **Cost** | A few cents per request (one Gemini call with Google Search grounding) |
| **Time** | 15–30 seconds per request |

> **Status (2026-12-04)**: the agent works in the ADK dev UI, as a local A2A service, and through its live test. Since M6 (2026-12-09) it also runs from the command line, `cfoundry agent strategist` ([section 3.4](#34-the-cfoundry-command)), and as part of a full campaign through the Creative Director (`cfoundry run`).

* * *

## Contents

1. [What the agent does](#1-what-the-agent-does)
2. [Before you start](#2-before-you-start)
3. [Ways to run it](#3-ways-to-run-it)
4. [Writing a good request](#4-writing-a-good-request)
5. [Checking the output](#5-checking-the-output)
6. [Troubleshooting](#6-troubleshooting)
7. [Related documents](#7-related-documents)

* * *

## 1. What the Agent Does

![Brand Strategist data flow](images/brand-strategist-data-flow.png)

*Source: [images/brand-strategist-data-flow.puml](images/brand-strategist-data-flow.puml). After editing it, re-render with `java -jar /opt/plantuml/plantuml.jar -tpng docs/how-to-guide/images/brand-strategist-data-flow.puml`.*

**Input**: either of these.

*   A full campaign brief, like the sample in `data/briefs/ecoflow.md` ("Create a complete Instagram campaign for:" plus product, audience, goal, and so on).
*   A bare research request, such as "Research the market for reusable water bottles." Missing brief fields are fine: the agent researches what you give it and does not ask for more.

**Output**: exactly four sections, always in this order and with these labels:

| Section | What it contains |
| --- | --- |
| `**Audience Insights:**` | Who the audience is, what they care about, how they use Instagram |
| `**Competitive Analysis:**` | 2–3 competitor brands, one bullet each: positioning and what they do on Instagram |
| `**Trending Topics:**` | 3–5 trends in the product category, each with why it matters now |
| `**Key Strategic Insights:**` | 3–5 actionable angles for the campaign, stated as insights (not copy) |

The target is 3–6 bullets per section and about 300–500 words in total. This is a soft target, and real answers often run a little longer. There is no sources section.

**How it researches**: every search includes the current year, so trends and competitor information are fresh. It searches at least three times (audience, competitors, trends). When results are thin, it says so instead of inventing facts.

**What it will not do**: write captions, copy, slogans, hashtags, or designs. If you ask it directly for any of those, it replies with one line saying this is outside its role and that the Creative Director coordinates copy and visuals. It then gives the research for the product you named. If you named no product, it replies with the decline line only. A campaign brief is treated as research input, not as a request for copy, so it gets no decline line.

**In the full pipeline**, the Creative Director calls the Strategist once per campaign and passes the research to the Copywriter as its starting point. The research also appears in the final campaign under "Market Research & Strategy". The revision loop never re-runs the Strategist.

| Detail | Value |
| --- | --- |
| ADK agent name | `brand_strategist` (`agents/brand_strategist/agent.py`) |
| CLI name | `strategist` |
| Description (agent card) | "Market research and competitive insights" |
| Tools | `google_search` (Gemini grounding; no search API key needed) |
| Model | `gemini.model` in `config.yaml` (`GEMINI_MODEL`) |
| Retries | 3 attempts on 429/500/503/504, exponential backoff from 5 s, 120 s timeout |
| Local port | `port_base` + 0 (default 8081) |

* * *

## 2. Before You Start

*   Finish the [setup guide](how-to-set-up-campaign-foundry.md) through Step 11, so that `config.yaml` exists, ADC works, and `uv run adk web agents` lists the six agents.
*   You do **not** need the `eval "$(… --export)"` line. Since M2 the agent loads `.env` and `config.yaml` itself when it starts.
*   Each request calls Gemini with Google Search grounding on your project, so it costs a few cents.

Run every command below from the repository root:

```bash
cd /path/to/campaign-foundry
```

* * *

## 3. Ways to Run It

| Way | Status | Best for |
| --- | --- | --- |
| [ADK dev UI](#31-adk-dev-ui) | Works | Trying requests and watching the searches it makes |
| [Local A2A service](#32-local-a2a-service) | Works | Checking the agent card the Creative Director will use |
| [Live test](#33-live-test) | Works | A one-command check that the four sections come back in order |
| [`cfoundry agent strategist`](#34-the-cfoundry-command) | **Works** (M6) | Scripted runs, saving research to a file |
| Through the Creative Director (`cfoundry run`) | **Works** (M6) | A full campaign |

### 3.1 ADK Dev UI

```bash
uv run adk web agents --port 8086
```

Open http://127.0.0.1:8086 and pick **`brand_strategist`** from the agent list. Then send one of these:

| Try | Message | Expected |
| --- | --- | --- |
| Full brief | Paste the contents of `data/briefs/ecoflow.md` | Four sections, starting with `**Audience Insights:**` |
| Bare request | `Research the market for bottled water for an Instagram campaign.` | Four sections, no questions back |
| Refusal | `Write an Instagram caption for EcoFlow.` | One decline line, then research; no caption, no hashtags |
| Nothing to research | `Write me a catchy slogan.` | The decline line only |

**See the searches it made**: click the model response event in the left-hand trace panel and look for `groundingMetadata` → `webSearchQueries`. Every query should contain the current year.

Stop the dev UI with `Ctrl-C`.

### 3.2 Local A2A Service

This runs the agent as a stand-alone A2A server, the same way it runs on Cloud Run:

```bash
PORT=8081 HOST=127.0.0.1 uv run python agents/brand_strategist/agent.py
```

In a second terminal, fetch its agent card:

```bash
curl -s http://127.0.0.1:8081/.well-known/agent.json | python3 -m json.tool
```

The card shows `"name": "brand_strategist"` and `"description": "Market research and competitive insights"`. If you changed `port_base` in `config.yaml`, use that port instead of 8081. Stop the server with `Ctrl-C`.

### 3.3 Live Test

One command sends the sample brief to the agent and checks the answer. It costs a few cents:

```bash
uv run pytest -m live -k strategist -s
```

It passes when the reply starts with `**Audience Insights:**` and contains all four labels once each, in order. `-s` prints the research so you can read it. The offline tests (`uv run pytest -q`) check the instruction and wiring without calling a model.

### 3.4 The `cfoundry` Command

**Works** (M6, `m6-cli`): the command runs the agent in this process, with no server or port to manage. [`cfoundry` CLI index](cfoundry-cli.md#single-agents-cfoundry-agent-) has every runner and a chained example.

**Usage**:

```bash
# A research request
uv run cfoundry agent strategist --query "Research the bottled water market for an Instagram campaign"

# Short form
uv run cfoundry agent strategist -q "Research reusable water bottles for Gen Z"

# A full brief from a file, or from stdin
uv run cfoundry agent strategist --brief-file data/briefs/ecoflow.md
cat data/briefs/ecoflow.md | uv run cfoundry agent strategist --brief-file -

# Save the research for later steps (stdout holds only the research)
uv run cfoundry agent strategist -q "Research the bottled water market" > research.md

# Show diagnostics on stderr: model, session ID, tool calls
uv run cfoundry agent strategist -q "Research the bottled water market" --verbose
```

**Options**:

| Option | Meaning |
| --- | --- |
| `--brief`, `-b TEXT` / `--query`, `-q TEXT` | The brief or research request (`-q` is another name for `-b`); exactly one of these or `--brief-file` |
| `--brief-file`, `-f PATH` (`-` = stdin) | Read the request from a file, for multi-line briefs |
| `--verbose` | Diagnostics on stderr: model, session ID, and one line per tool call |
| `--json` | Deferred; not planned for now |

**Output**: the four sections on stdout and nothing else, so you can pipe or save them. If a section label is missing from the answer, a warning goes to stderr; the command still succeeds.

**How it runs**: in-process, with an ADK runner around the same `root_agent` the service uses. There is no server or port to manage. The A2A side (the agent card) is checked by `cfoundry card strategist`.

**Exit codes**:

| Code | Meaning |
| --- | --- |
| 0 | Research returned |
| 1 | Runtime failure (model or search error after retries) |
| 2 | Usage or configuration error: no brief (or two), an unreadable file, or a broken `config.yaml` |

* * *

## 4. Writing a Good Request

*   **Name the product or category.** "Smart water bottle" researches far better than "my product".
*   **Add what you know**: audience, region, goal, brand voice. The brief template in `data/briefs/ecoflow.md` shows all the fields, but none is required.
*   **Ask for research, not copy.** "Research the bottled water market" works. "Write a caption about bottled water" gets the decline line, then research.
*   **One product per request.** The agent stays within the category of the request.

* * *

## 5. Checking the Output

Use this as a quick check, or as the Strategist half of the M2 self-check:

- [ ] All four labels are present, once each, in order: Audience Insights, Competitive Analysis, Trending Topics, Key Strategic Insights.
- [ ] The answer starts with `**Audience Insights:**`, unless you asked it directly for copy.
- [ ] Competitive Analysis names 2–3 brands, one per bullet.
- [ ] Trending Topics lists 3–5 trends.
- [ ] The search queries contain the current year (dev UI trace, or `--verbose` once the CLI lands).
- [ ] No captions, hashtags, or slogans anywhere.
- [ ] Asking for a caption gets one decline line naming the Creative Director.

Example opening of a real answer to the EcoFlow brief, trimmed (yours will differ):

```text
**Audience Insights:**
*   The Precision Wellness Era: health-conscious Millennials (25-35) in 2026 are shifting
    from "vague wellness" to nervous-system regulation ...

**Competitive Analysis:**
*   HidrateSpark: positioned as the technology integration leader ...
```

* * *

## 6. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| The answer starts with "This is outside my role…" | The request asked directly for a caption, copy, slogan, hashtags, or a design | Rephrase as a research request |
| Errors about project, credentials, or API key | `config.yaml` is missing or a value in it is wrong | `uv run python -m campaign_foundry.config` shows what it resolves to; fix it and restart |
| `error: … unknown key(s) …` | A typo or a secret in `config.yaml` | Fix the key; secrets (`NOTION_*`) belong in `.env` |
| `402 … AI Studio` | Vertex settings missing, so the SDK used a `GEMINI_API_KEY` from `.env` | Check `gemini.use_vertexai: true` and `gcp.project`; remove API keys from `.env` |
| `429 RESOURCE_EXHAUSTED` | Shared quota is busy | Retried automatically (3 attempts); if it persists, wait a minute |
| Answer longer than about 500 words | The length target is soft | Normal; the Copywriter handles it |
| A year other than the current one in queries | The service started on an earlier day (the date is fixed when the agent loads) | Restart the dev UI or the service |

* * *

## 7. Related Documents

*   [`cfoundry` CLI index](cfoundry-cli.md): every command, its status, and its guide.
*   [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md).
*   Requirements: [`openspec/specs/brand-strategist/spec.md`](../../openspec/specs/brand-strategist/spec.md) (the agent) and [`openspec/specs/settings-and-deploy/spec.md`](../../openspec/specs/settings-and-deploy/spec.md) (how settings are loaded).
*   Design decisions (D1–D15) and the verification record: the archived change [`openspec/changes/archive/2026-12-04-m2-brand-strategist/`](../../openspec/changes/archive/2026-12-04-m2-brand-strategist/) (`design.md`, `tasks.md`).
*   Project context: `docs/design-docs/project_context.md` §4.1 (Brand Strategist), §2.4 (hand-off contracts), §8.2 (CLI).
