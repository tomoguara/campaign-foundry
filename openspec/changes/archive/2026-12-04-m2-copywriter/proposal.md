# Proposal: M2 (part 2) — Copywriter with the `instagram-copywriting` Skill

## Why

The Copywriter is still the starter stub: TODO 1–3 are open, so `tools=[]` and the agent cannot load the `instagram-copywriting` Skill that M2 and the rubric require ("Skill loaded, not hardcoded"). Its starter instruction assumes the research sits in "the conversation history above". Over A2A, though, the Director sends one request. That request carries brief and research, a bare "write 3 captions" request, or a revision. `SKILL.md` still says "3-5" captions (K3), which breaks the one-image-per-caption mapping. Finishing the Copywriter completes M2.

Source: the author's explore notes (not published; explore complete 2026-12-04).

## What Changes

- **Copywriter agent** (`agents/copywriter/agent.py`):
  - TODO 1–3: load the Skill from `skills/instagram-copywriting/` at import and pass a `SkillToolset` as the agent's only tool.
  - A revised `SYSTEM_INSTRUCTION` that handles three request shapes: brief + research, no research, and revision.
  - Local port default 8082 (project D2).
- **Output contract**:
  - Exactly three captions in three different registers, chosen per brief from the Skill's five.
  - Each caption shows its register in the title: `**Caption [N]: [Theme Title] ([Register])**`.
  - Each caption has a hook before the fold, 5–10 hashtags, and one `CTA:` line.
  - No preamble or closing text; English.
- **Revision mode**: caption numbers and order never change. A caption's title (theme, register) changes only when the Critic's feedback asks for it. The reply is always all three captions.
- **`SKILL.md`**:
  - K3: "exactly 3".
  - The research comes from the request; with no research, write from the brief.
  - Always load both reference files and the brand-voice examples.
  - A register-choice rule, and `([Register])` in the title format.
- **`references/platform-guide.md`**: the "Algorithm signals" heading drops "(as of 2024-2025)"; the content is unchanged.
- **Project D5 amended** (`project_context.md` §3.3, docs only):
  - Rule 4: copy revisions keep caption numbers and order, and a title changes only on request.
  - Rule 1: the Director re-runs the Designer for a retitled caption in the same round. The prompt text changes here; the end-to-end check is in M6.
- **Creative Director prompt** (`agents/creative_director/prompt.py`), added during apply: the revision wording follows the amended rules. The prompt keeps caption numbers and order and allows a requested retitle; a retitled caption gets a Designer call in the same round, through a `RETITLED CAPTIONS:` slot.
- **`cfoundry agent copy`**: contract designed only (design D11). The CLI stub is unchanged.
- **Docs**:
  - A new how-to guide with a PlantUML data-flow diagram.
  - The CLI index row.
  - README.
  - `project_context.md` §2.5 description, §4.2 (four toolset tools), K3 row, §10.

## Capabilities

### New Capabilities

- `copywriter`: the caption-writing specialist. Covers:
  - its request shapes;
  - the three-caption output contract;
  - the choice of registers;
  - use of the research;
  - revision behavior;
  - Skill-based rules, plus the Skill content it depends on;
  - tools, model configuration, and local port.

### Modified Capabilities

None. `brand-strategist` (its research is this agent's input) and `settings-and-deploy` (already applied to the Copywriter) do not change.

## Impact

- **Code**:
  - `agents/copywriter/agent.py`;
  - `agents/creative_director/prompt.py` (revision wording only);
  - `agents/copywriter/skills/instagram-copywriting/SKILL.md`;
  - `agents/copywriter/skills/instagram-copywriting/references/platform-guide.md`.
- **Tests**:
  - new `tests/test_copywriter.py`, with offline wiring, K3, instruction, and format-checker tests, plus `live` format and Strategist → Copywriter chain tests;
  - a parametrized port-default test;
  - a research fixture under `tests/fixtures/`.
- **Docs**:
  - `docs/how-to-guide/how-to-use-the-copywriter.md`;
  - `docs/how-to-guide/images/copywriter-data-flow.{puml,png}`;
  - `docs/how-to-guide/cfoundry-cli.md`;
  - `README.md`;
  - `docs/design-docs/project_context.md`.
- **Dependencies**: none new.
- **Not in scope**:
  - end-to-end verification of the Director's retitle handling (M6);
  - caption numbers in the Critic's suggestions (M4);
  - implementing the `cfoundry agent` runner;
  - any deployment;
  - the Designer, Critic, and PM.
