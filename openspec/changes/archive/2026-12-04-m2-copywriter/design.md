# Design: M2 (part 2) — Copywriter with the `instagram-copywriting` Skill

> Decisions D1–D13 below are numbered for this change only. They are separate from the project-level decisions D1–D6 in `docs/design-docs/project_context.md`, which are written "project D5" here. Explore record: the author's explore notes (not published).

## Context

See `proposal.md` (Why) and `specs/copywriter/spec.md` for the requirements. Current state that shapes the approach:

- **`agents/copywriter/agent.py`**:
  - TODO 1–3 are open and `tools=[]`.
  - The starter instruction says the research is in "the conversation history above".
  - The settings block (project D6) is already in place.
  - `__main__` defaults `PORT` to `"8080"`.
- **ADK 1.31.1** (verified):
  - `load_skill_from_dir(skill_dir)` returns a `Skill` with `frontmatter`, `instructions`, and `resources`.
  - `SkillToolset(skills=[...])` exposes four tools: `list_skills`, `load_skill`, `load_skill_resource`, `run_skill_script`.
  - The toolset adds its own system text, which says "if a skill seems relevant … you MUST use `load_skill` … follow [the instructions] exactly".
  - The feature is marked experimental: `[EXPERIMENTAL] feature SKILL_TOOLSET is enabled` is logged at import.
- **`SKILL.md`**:
  - It says "Create 3-5 Instagram caption variations" (K3).
  - It tells the model to "Review the Brand Strategist's output in the conversation history".
  - It loads `platform-guide.md` only "if you need", and never mentions `assets/brand-voice-examples.md`.
  - It lists five registers with no rule for choosing three.
- **Designer** (`agents/designer/agent.py`): it heads each image `**For Caption [N]: "[Caption Theme]"**`, so the caption number and title tie copy to images.
- **Critic**: its POSTS REVIEW is one block for all captions, judged on:
  - clarity and brand voice;
  - audience fit;
  - platform optimization;
  - visual-copy alignment;
  - CTA strength;
  - engagement potential.
- **Project D5** (`project_context.md` §3.3):
  - Rule 4 keeps the three titles in the same order.
  - Rule 5 already has the Critic re-review the full package, so a copy–image mismatch is flagged and fixed in a later round.
- **The Dockerfile's `COPY . .`** ships `skills/` with the agent. The container listens on 8080 (`ENV PORT=8080`; Cloud Run injects `PORT`).

## Goals / Non-Goals

**Goals:**
- The Copywriter works for all three request shapes the Director sends, with one instruction.
- The Skill is the single source of writing rules; the instruction and `SKILL.md` never contradict each other.
- Everything except model behavior is testable offline; model behavior has `live` tests and recorded manual checks.

**Non-Goals:**
- Implementing the `cfoundry agent copy` runner (contract only, D11).
- Verifying the Director's retitle handling end to end (M6), and caption numbers in the Critic's suggestions (M4). The Director's prompt text is updated here (D5).
- Changing `retry.py`, the agent `pyproject.toml`, or the Dockerfile.
- Refreshing the algorithm-signal content of `platform-guide.md`.

## Decisions

### D1 — One new capability, `copywriter`
All requirements go in one new spec, `copywriter`. This includes the Skill-content requirement, because the Skill exists only to serve this agent. No delta to `brand-strategist` or `settings-and-deploy`. **Alternative**: a separate `instagram-copywriting-skill` spec. It was rejected because it would split "Skill loaded, not hardcoded" from the output contract it serves.

### D2 — Output contract
- Exactly three captions in the Skill's format.
- Each has a hook before the ~125-char fold, 5–10 hashtags, and one call to action, on the `CTA:` line only.
- Nothing before the first title or after the third `CTA:`.
- English.
- No length target below the 2,200-char limit; the Skill's structures shape length.
- The hashtag tiers (broad, niche, branded) stay in the Skill, not the contract.

This mirrors the Strategist's no-preamble rule: the Director frames the output.

### D3 — Registers chosen per brief, shown in the title
- The model picks three different registers of the Skill's five, to fit the brief's goal and the research.
- The title line becomes `**Caption [N]: [Theme Title] ([Register])**`, so "three distinct tones" is checkable by a reader, the Critic, and the format checker.

**Alternatives**:
- Fixed inspirational, educational, and community (the problem statement's example): predictable, but ignores the research.
- A default set with an override: kept as the fallback if the live checks show erratic choices.

### D4 — Instruction
The explore doc's §3 draft, keeping the starter's role line, "creative foundation", "load the skill", "exactly 3", and "follow the output format defined in the skill". The input is "one request" in one of three forms:
1. **Brief + research**: build each caption on a specific insight; the research may be "wherever it appears in the conversation", which covers the dev UI.
2. **No research**: write from the brief silently; never invent research, statistics, or competitor claims.
3. **Revision**: see D5.

It adds one scope line ("Write captions only; do not add research, image ideas, or schedules") and names no downstream agent. Because the toolset already injects "you MUST use `load_skill`", one load line is enough.

**Alternatives for missing research**:
- A note line before the captions: breaks D2.
- Declining: breaks the copy-only path that project D4 routes to the Copywriter alone.

### D5 — Revision mode; amends project D5 rules 1 and 4
For a `REVISION (round N of 2)` request:
- Address every point of the feedback.
- **Caption numbers and order never change.**
- A caption's title, and with it its theme and register, changes **only when the feedback asks** for a different theme, angle, or tone for that caption. Every other title stays character for character.
- The three registers stay distinct.
- The reply is always all three captions in the normal format, with no change notes, so the Director replaces the whole set.

**Why the rule was reopened**: the session first kept project D5 rule 4 (titles never change). The owner then asked whether that defeats the Critic. Titles are labels, not posted text, so the Critic could already revise every posted word. What it could not do was change a caption's theme or tone, and D3 puts the register in the title. Images are matched to captions by number (the Designer's `For Caption [N]`), so a retitle is safe if numbers and order hold.

**Project-level amendment** (docs in this change; code in M6):
- **Rule 4** becomes: "Copy revisions keep the caption numbers and order; images map to captions by number. A title changes only when the Critic's feedback asks for a new theme, angle, or tone."
- **Rule 1** gains: "When a copy revision changes a caption's title, the Director re-runs the Designer for that caption in the same round, inside the same Designer call when VISUALS also needs revision."

**Amended during apply (2026-12-04)**: `agents/creative_director/prompt.py` already carried the old rule 4 ("Keep the same three caption titles, in the same order") in its Copywriter revision template, written under project D5. With only the docs changed, every revision request would have overridden the new Copywriter rule. So the prompt text is updated in this change (task 6.2):
- the revision template now keeps numbers and order and allows a requested retitle;
- the Step 2 mapping adds the same-round Designer call for a retitled caption;
- the Designer revision template gains a `RETITLED CAPTIONS:` slot.

`revision_guard.py` does not change. M6 still verifies the loop end to end.

This closes the round-2 gap: under rule 5 alone, a round-2 retitle would reach the PM with an image made for the old theme. The cost stays inside the existing revision guard (1 first call + 2 more per specialist).

**Alternatives**:
- Keep rule 4 (the Critic cannot change themes or tones).
- Retitle with the next-round fix only (cheaper, but leaves a round-2 mismatch).
- Return only the changed captions (the Director must merge, and the shape differs from a first answer).

### D6 — Rules live in the Skill
The instruction repeats only the contract essentials: "exactly 3", "different tonal registers", and "load the skill". Hook and CTA formulas, the fold, hashtag tiers, emoji and exclamation limits, and voice examples stay in the Skill's files. This is what rubric criterion 5 ("Skills & MCP Integration") checks.

### D7 — Skill loading and toolset
At import, in `agent.py`:

```python
SKILL_DIR = pathlib.Path(__file__).parent / "skills" / "instagram-copywriting"
instagram_skill = load_skill_from_dir(SKILL_DIR)
copywriting_toolset = skill_toolset.SkillToolset(skills=[instagram_skill])
```

Then `tools=[copywriting_toolset]`.
- Loading at import makes a missing or malformed skill fail at startup and in the offline tests, rather than on the first request.
- The public names let tests inspect the wiring.
- The default four tools are accepted. `run_skill_script` stays unused because the Skill has no `scripts/`, and the default `code_executor=None` would refuse a call anyway.

**Alternatives**: lazy loading, and filtering the tool list. Both add code for no observable gain.

### D8 — `SKILL.md` alignment
Five edits; the revision rules stay in the instruction (D5) because they are a pipeline rule, not a copywriting rule:
1. **K3**: "Create exactly 3 Instagram caption variations".
2. **Research**: "Use the market research in the request, if any, as your creative foundation. Without research, write from the brief; never invent findings."
3. **References**: load `references/platform-guide.md` always, not "if you need". The fold and the hashtag count are contract rules.
4. **Brand voice**: a new step to load `assets/brand-voice-examples.md`, which nothing references today.
5. **Registers**: "choose three different registers that fit the research and the goal; one per caption", and the title format `**Caption [N]: [Theme Title] ([Register])**`.

The files come from the starter (Apache 2.0) and carry no license header, so the edits are recorded here.

**Amended during apply (2026-12-04)**: two lines were added after the manual checks (`tasks.md` §8):
- a "Facts are real" quality-bar line: numbers, statistics, and product claims only from the brief or the research, with a matching instruction line;
- an output-format note: the `.` line appears exactly once, directly before the hashtags; paragraphs are separated by blank lines.

### D9 — `platform-guide.md` heading
"Algorithm signals (as of 2024-2025)" becomes "Algorithm signals"; the content is unchanged. The Copywriter cannot search the web, so a refresh could not be verified. **Alternatives**: leave the dates, or rewrite the content (adds unverifiable claims).

### D10 — Agent construction and port
- **Description**: keep the starter string "Expert social media copywriter for creating engaging captions and copy"; update the §2.5 registry row (today "Instagram captions and copy") to match. This follows the Strategist precedent of not changing provided strings.
- **Model**: `GEMINI_MODEL` with the `gemini-2.5-flash` fallback, `retry.py` as is, no temperature or token limit.
- **Port**: the `__main__` default becomes `"8082"` (project D2).
- **Port test**: a new parametrized test reads each agent's source `PORT` default and compares it with the D2 registry, for the agents already on the scheme (Strategist 8081, Copywriter 8082). It grows in M3–M5.

The test reads the source, because `__main__` does not run on import. The Dockerfile stays at 8080 (Cloud Run injects `PORT`).

### D11 — `cfoundry agent copy` contract (design only)

| Aspect | Contract |
| --- | --- |
| Invocation | In-process ADK `Runner` around `root_agent`, as for `strategist` (archived m2-brand-strategist D13) |
| Input | `--brief/-b TEXT` or `--brief-file/-f PATH` (`-` = stdin), exactly one; optional `--research/-r PATH` holding the Strategist's plain-text stdout |
| Request | The brief, then the research under a clear heading, as one message (D4 form 1 or 2) |
| Output | The three captions on stdout, unadorned |
| Diagnostics | With `--verbose`, on stderr: model, session ID, skill tool calls |
| Warnings | On stderr, never a failure: caption count ≠ 3, missing `CTA:`, hashtags outside 5–10, repeated register |
| Exit codes | 0 success · 1 runtime failure · 2 usage error (no brief, unreadable file, `ConfigError`) |
| Deferred | `--json`; revision input (a Director concern, M6) |

The current stub (`--input/-i FILE`, "JSON output of the upstream agent") is replaced when the runner is implemented, not in this change. **Alternatives**:
- A JSON `--input`: needs a `strategist --json`, which was deferred.
- One plain `--input` holding brief and research: loses the label between them.

### D12 — Verification

**Format checker.** A small test helper that parses a reply into captions and checks:
- the count;
- the title pattern;
- three different known registers;
- the `.` line;
- 5–10 hashtags;
- one `CTA:` line;
- no text before or after.

The future `cfoundry agent copy` warnings reuse its logic.

**Offline tests** (`tests/test_copywriter.py`, using the existing `import_agent` fixture):
- the agent's only tool is a `SkillToolset` holding `instagram-copywriting`, and the toolset lists the four tools;
- the skill loads from `SKILL_DIR`;
- `SKILL.md` says "exactly 3", not "3-5", and has the new title format;
- the instruction contains the contract phrases and the three request forms;
- the port test (D10);
- the format checker on fixed good and bad samples.

**Live tests** (`-m live`, via `InMemoryRunner`):
1. Brief + a checked-in research fixture (`tests/fixtures/ecoflow-research.md`, real Strategist output) → the format checker passes.
2. Strategist → Copywriter chain, in process, with the research passed in the request → the format checker passes.

**Manual checks** (results recorded in `tasks.md`):
- 1: format;
- 2: skill tool calls in the trace;
- 3: builds on research;
- 4: copy only;
- 5a: revision, no retitle;
- 5b: revision, retitle caption 2;
- 6: service on 8082 and its card;
- 7: offline suite.

"Builds on research" and revision stay manual: an automated judgement would be flaky, and real Critic feedback does not exist until M4.

### D13 — Docs
- **New guide**: `docs/how-to-guide/how-to-use-the-copywriter.md`, in the Brand Strategist guide's seven-part structure. "Writing good input" holds a table of the three request shapes. Troubleshooting covers:
  - four or five captions;
  - no skill load in the trace;
  - generic openers;
  - titles changing in a revision that did not ask for it;
  - port in use;
  - 429.
- **Diagram**: one component diagram, `docs/how-to-guide/images/copywriter-data-flow.{puml,png}`: brief and research in; the Copywriter with its skill toolset and the skill files; Vertex AI; three captions to the Director, then the Designer (by caption number) and the Critic; the revision request as a dashed arrow.
- **CLI index**: the `copy` row (contract link, guide link) and the Guides table.
- **README**: M2 status and the Documentation table.
- **`project_context.md`**:
  - §2.5 description;
  - §3.3 D5 rules 1 and 4 (amended 2026-12-04);
  - §4.2 (four toolset tools, revised instruction, register in the title);
  - §7.2 K3 row (fixed);
  - §10 (M2 done; M4 Critic suggestions name caption numbers; M6 Director retitle re-run).

## Risks / Trade-offs

- **[Risk] The model skips `load_skill` or the reference files** and writes from general knowledge. → The toolset's injected "MUST use `load_skill`" text, one load line in the instruction, and `SKILL.md`'s "Load" steps. Check 2 and the live tests make a skipped load visible.
- **[Risk] Register choice is erratic** (for example, two captions with the same register). → The format checker asserts three different registers. If live runs show drift, fall back to the default set from D3's alternative.
- **[Risk] A retitle in revision is over-applied**: the model renames captions the feedback did not mention. → The instruction says "every other title stays"; check 5a tests it. The M4 Critic change (caption numbers in suggestions) makes the request unambiguous.
- **[Risk] The Director's retitle re-run does not exist until M6.** Until then, rule 5 still catches the mismatch a round later. → Recorded as an M6 follow-up in §10.
- **[Risk] `SkillToolset` is experimental in ADK 1.31.1**; its API or injected text may change on upgrade. → `google-adk` is pinned. The offline wiring test fails on an API change.
- **[Trade-off] The register in the title adds a few characters to a label** the Designer quotes. Accepted: it makes "distinct tones" checkable, and images match by number.

## Migration Plan

No deployment. Rollback is a revert of the agent, the Skill files, and the docs. The `project_context.md` D5 amendment is documentation for M6. The guard code (`revision_guard.py`) is unaffected.
