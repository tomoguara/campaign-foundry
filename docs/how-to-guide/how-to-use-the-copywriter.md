# How to Use the Copywriter

The Copywriter is the second specialist in the Campaign Foundry pipeline. Give it a campaign brief, ideally with the Brand Strategist's research, and it returns exactly three Instagram captions in three different tones. Each caption has a hook, 5–10 hashtags, and one call to action. Its writing rules come from an ADK Skill, `instagram-copywriting`, which it loads on demand.

This guide explains what the agent does and every way to run it, including the `cfoundry agent copy` command.

| | |
| --- | --- |
| **Prerequisite** | A working local setup: [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md), through Step 11 |
| **Cost** | A few cents per request (a few Gemini calls: loading the Skill, then writing) |
| **Time** | 15–30 seconds per request |

> **Status (2026-12-04)**: the agent works in the ADK dev UI, as a local A2A service, and through its live tests. Since M6 (2026-12-09) it also runs from the command line, `cfoundry agent copy` ([section 3.4](#34-the-cfoundry-command)), and as part of a full campaign through the Creative Director (`cfoundry run`).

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

![Copywriter data flow](images/copywriter-data-flow.png)

*Source: [images/copywriter-data-flow.puml](images/copywriter-data-flow.puml). After editing it, re-render with `java -jar /opt/plantuml/plantuml.jar -tpng docs/how-to-guide/images/copywriter-data-flow.puml`.*

**Input**: one request, in one of three shapes (see [section 4](#4-writing-good-input)):
*   a brief plus market research;
*   a brief or a one-line request with no research;
*   a revision request with the current captions and the Critic's feedback.

**Output**: exactly three captions, and nothing before or after them. Each one has this shape:

```text
**Caption 1: The Bottle That Thinks (Inspirational)**
Imagine ending the day with your focus still sharp at 4 p.m.
Your bottle kept count, so you didn't have to.
.
#hydration #wellnesstech #smartbottle #healthyhabits #ecoflow #mindfulliving
CTA: Save this for the morning you start your reset.
```

| Part | Rule |
| --- | --- |
| Title line | `**Caption [N]: [Theme Title] ([Register])**`, numbered 1–3 |
| Register | One of Inspirational, Educational, Community, Urgency, Story. The three captions use three different ones, chosen to fit the brief and the research |
| Caption text | A hook in the first line, complete before Instagram's "more" fold (about 125 characters); at most 2,200 characters; no generic openers such as "Introducing…" |
| `.` line | Separates the text from the hashtags (an Instagram convention) |
| Hashtags | 5–10, mixing broad, niche, and branded tags |
| `CTA:` line | One specific call to action, matched to the register |

**Where the rules come from**: the agent's instruction is short. It states the contract (exactly three captions, three different registers, load the Skill first). Everything else is in the Skill folder `agents/copywriter/skills/instagram-copywriting/`, which the agent reads through its skill tools:

| File | What it holds |
| --- | --- |
| `SKILL.md` | The mission, the five registers, the output format, the quality bar |
| `references/caption-formulas.md` | Hook formulas, CTA patterns per register, full caption structures |
| `references/platform-guide.md` | Character limits, the fold, hashtag strategy, algorithm signals, tone calibration |
| `assets/brand-voice-examples.md` | Four annotated example captions |

To change how captions are written, edit these files. You do not need to edit the agent code.

**In the full pipeline**:
1. The Creative Director sends the Copywriter the brief plus the Strategist's research.
2. It passes the three captions to the Designer, which makes one image per caption, matched by caption number.
3. It sends captions and images to the Critic.
4. If the Critic marks the posts NEEDS_REVISION, the Director sends a revision request back, for at most two rounds per campaign.

In a revision, caption numbers and order never change. A caption's title (its theme and register) changes only when the Critic asks for a different angle or tone. That caption then gets a new image in the same round.

| Detail | Value |
| --- | --- |
| ADK agent name | `copywriter` (`agents/copywriter/agent.py`) |
| CLI name | `copy` |
| Description (agent card) | "Expert social media copywriter for creating engaging captions and copy" |
| Tools | One `SkillToolset` holding `instagram-copywriting`: `list_skills`, `load_skill`, `load_skill_resource`, `run_skill_script` (unused; the Skill has no scripts) |
| Model | `gemini.model` in `config.yaml` (`GEMINI_MODEL`) |
| Retries | 3 attempts on 429/500/503/504, exponential backoff from 5 s, 120 s timeout |
| Local port | `port_base` + 1 (default 8082) |

* * *

## 2. Before You Start

*   Finish the [setup guide](how-to-set-up-campaign-foundry.md) through Step 11, so that `config.yaml` exists, ADC works, and `uv run adk web agents` lists the six agents.
*   You do **not** need the `eval "$(… --export)"` line. The agent loads `.env` and `config.yaml` itself when it starts.
*   For captions that build on research, have some Strategist output at hand. See [How to Use the Brand Strategist](how-to-use-the-brand-strategist.md), or use the sample in `tests/fixtures/ecoflow-research.md`.
*   ADK logs `[EXPERIMENTAL] feature FeatureName.SKILL_TOOLSET is enabled` when the agent loads. This is expected: ADK 1.31.1 marks skill toolsets as experimental.

Run every command below from the repository root:

```bash
cd /path/to/campaign-foundry
```

* * *

## 3. Ways to Run It

| Way | Status | Best for |
| --- | --- | --- |
| [ADK dev UI](#31-adk-dev-ui) | Works | Trying requests and watching the Skill being loaded |
| [Local A2A service](#32-local-a2a-service) | Works | Checking the agent card the Creative Director will use |
| [Live tests](#33-live-tests) | Works | A one-command format check, alone or after the Strategist |
| [`cfoundry agent copy`](#34-the-cfoundry-command) | **Works** (M6) | Scripted runs, piping research in from `cfoundry agent strategist` |
| Through the Creative Director (`cfoundry run`) | **Works** (M6) | A full campaign, with Critic reviews and revisions |

### 3.1 ADK Dev UI

```bash
uv run adk web agents --port 8086
```

Open http://127.0.0.1:8086 and pick **`copywriter`** from the agent list. Then send one of these:

| Try | Message | Expected |
| --- | --- | --- |
| Brief + research | The contents of `data/briefs/ecoflow.md`, a blank line, `MARKET RESEARCH:`, then the contents of `tests/fixtures/ecoflow-research.md` | Three captions in three registers, each using a point from the research |
| Copy only | `Write 3 Instagram captions for the EcoFlow Smart Water Bottle.` | Three captions; no invented statistics or competitor claims |
| Revision | `REVISION (round 1 of 2): …` with the brief, the captions from the first try, and some feedback (see [section 4](#4-writing-good-input)) | The same three titles in the same order, unless the feedback asked for a new angle |

**See the Skill being used**: in the left-hand trace panel, look for the function calls `load_skill` (with `instagram-copywriting`) and `load_skill_resource` (with the reference and asset files). They appear before the final answer.

Stop the dev UI with `Ctrl-C`.

### 3.2 Local A2A Service

This runs the agent as a stand-alone A2A server, the same way it runs on Cloud Run:

```bash
HOST=127.0.0.1 uv run python agents/copywriter/agent.py
```

With no `PORT`, it listens on 8082. In a second terminal, fetch its agent card:

```bash
curl -s http://127.0.0.1:8082/.well-known/agent.json | python3 -m json.tool
```

The card shows `"name": "copywriter"` and the description from the table in section 1. If you changed `port_base` in `config.yaml`, pass `PORT` explicitly (`port_base` + 1). Stop the server with `Ctrl-C`.

### 3.3 Live Tests

Two tests call the model and check the reply's format. They cost a few cents each:

```bash
# The brief + the saved research fixture -> three captions in the right format
uv run pytest -m live -k copywriter_format -s

# The Strategist researches the brief, then the Copywriter writes from that research
uv run pytest -m live -k copywriter_chain -s
```

A test passes when the reply has:
- exactly three titles, numbered 1–3, with three different registers;
- a `.` line, 5–10 hashtags, and one `CTA:` line per caption;
- no text before or after.

`-s` prints the captions. The offline tests (`uv run pytest -q`) check the Skill files, the toolset wiring, the instruction, and the format checker itself, with no model calls.

### 3.4 The `cfoundry` Command

**Works** (M6, `m6-cli`): the command runs the agent in this process, with no server or port to manage. [`cfoundry` CLI index](cfoundry-cli.md#single-agents-cfoundry-agent-) has every runner and a chained example.

**Usage**:

```bash
# Copy only, from a one-line brief
uv run cfoundry agent copy --brief "Write 3 Instagram captions for the EcoFlow Smart Water Bottle"

# A full brief from a file, plus research saved from the Strategist
uv run cfoundry agent strategist --brief-file data/briefs/ecoflow.md > research.md
uv run cfoundry agent copy --brief-file data/briefs/ecoflow.md --research research.md

# Brief from stdin; save the captions
cat data/briefs/ecoflow.md | uv run cfoundry agent copy -f - -r research.md > captions.md

# Diagnostics on stderr: model, session ID, skill tool calls
uv run cfoundry agent copy -f data/briefs/ecoflow.md -r research.md --verbose
```

**Options**:

| Option | Meaning |
| --- | --- |
| `--brief`, `-b TEXT` | The brief or caption request (exactly one of `--brief` / `--brief-file`) |
| `--brief-file`, `-f PATH` | Read the brief from a file; `-` reads stdin |
| `--research`, `-r PATH` | Optional: the Strategist's plain-text output, added to the request under a heading |
| `--verbose` | Diagnostics on stderr |
| `--json` | Deferred; not planned for now |

**Output**: the three captions on stdout and nothing else. On stderr, it warns if the reply breaks the format: a caption count other than three, a missing `CTA:` line, hashtags outside 5–10, or a repeated register. The command still succeeds; judging the copy is the Critic's job.

**How it runs**: in-process, with an ADK runner around the same `root_agent` the service uses. There is no server or port to manage. Revision requests are not part of the CLI; the Creative Director sends those.

**Exit codes**:

| Code | Meaning |
| --- | --- |
| 0 | Captions returned (with or without format warnings) |
| 1 | Runtime failure (model error after retries) |
| 2 | Usage or configuration error: no brief, an unreadable file, or a broken `config.yaml` |

* * *

## 4. Writing Good Input

The agent recognizes three request shapes:

| Shape | What to send | What it does |
| --- | --- | --- |
| Brief + research | The brief, then the research (for example under a `MARKET RESEARCH:` heading) | Builds each caption on a specific audience insight, trend, competitor gap, or strategic angle from the research |
| Brief only | A brief, or a one-line request such as "Write 3 Instagram captions for …" | Writes from the brief alone; it does not invent research, statistics, or competitor claims, and it does not comment on the missing research |
| Revision | `REVISION (round N of 2)`, the original brief, the current captions, and the Critic's feedback | Addresses every point of the feedback. Keeps caption numbers and order. Changes a title only if the feedback asks for a different theme, angle, or tone for that caption. Returns all three captions |

Tips:
*   **Give it research when you can.** Captions built on the Strategist's audience insights and competitor gaps are far more specific than captions from a bare brief.
*   **Fill in the brief's brand voice and goal.** They steer which three registers it picks: a launch or a sale may get Urgency, a "science-backed" voice may get Educational.
*   **Ask for captions, not research or images.** The agent writes captions only.
*   **In a revision, say which caption needs a new angle** ("caption 2 needs a different angle: …"). Otherwise the titles stay as they are.

* * *

## 5. Checking the Output

Use this as a quick check, or as the Copywriter half of the M2 self-check:

- [ ] Exactly three captions, titled `**Caption 1:` to `**Caption 3:`, with nothing before the first or after the last.
- [ ] Three different registers in the titles' parentheses.
- [ ] Each caption opens with a hook in its first line, with no generic opener.
- [ ] Each has a `.` line, 5–10 hashtags, and one `CTA:` line with a specific action.
- [ ] With research: each caption uses a point you can find in the research.
- [ ] The dev UI trace shows `load_skill` and `load_skill_resource` calls.
- [ ] In a revision: the same caption numbers and order; titles unchanged unless the feedback asked for a new angle.

* * *

## 6. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| Four or five captions | An old `SKILL.md` (before the K3 fix said "3-5"), or the Skill was not loaded | Check that `SKILL.md` says "exactly 3"; check the trace for `load_skill` |
| No `load_skill` call in the trace | The model wrote from general knowledge | Send the request again; if it persists, check that the agent's only tool is the skill toolset (`uv run pytest -q tests/test_copywriter.py`) |
| Generic openers ("Are you ready?", "Introducing…") | The quality bar in `SKILL.md` was not applied | Send a revision request naming the caption; check the trace for the `caption-formulas.md` load |
| A title changed in a revision that did not ask for it | The feedback was read as asking for a new angle | Name the caption and say what to keep ("keep the theme, fix the CTA") |
| Statistics, percentages, or product claims not in your brief or research | The model invented them (the Skill's "specific number" hooks invite it) | Report it as a defect: the instruction and `SKILL.md` allow figures and product claims only from the brief or research. Add the real figures to the brief |
| Several `.` lines inside one caption | The model used dots as paragraph spacers | `SKILL.md` allows one `.` line, right before the hashtags. Send it again; the live tests catch this |
| `[EXPERIMENTAL] feature … SKILL_TOOLSET` warning | ADK marks skill toolsets as experimental | Expected; no action |
| `Address already in use` on port 8082 | Another service is on that port | Stop it, or set `PORT` explicitly |
| `429 RESOURCE_EXHAUSTED` | Shared quota is busy | Retried automatically (3 attempts); if it persists, wait a minute |

* * *

## 7. Related Documents

*   [`cfoundry` CLI index](cfoundry-cli.md): every command, its status, and its guide.
*   [How to Use the Brand Strategist](how-to-use-the-brand-strategist.md): the research this agent builds on.
*   [How to Set Up Campaign Foundry](how-to-set-up-campaign-foundry.md).
*   Requirements: [`openspec/specs/copywriter/spec.md`](../../openspec/specs/copywriter/spec.md).
*   Design decisions (D1–D13) and the verification record: [`openspec/changes/archive/2026-12-04-m2-copywriter/`](../../openspec/changes/archive/2026-12-04-m2-copywriter/) (`design.md`, `tasks.md`).
*   Project context: `docs/design-docs/project_context.md` §4.2 (Copywriter), §2.4 (hand-off contracts), §3.3 (revision loop), §8.2 (CLI).
