# Tasks

## 1. Skill content alignment

- [x] 1.1 Edit `agents/copywriter/skills/instagram-copywriting/SKILL.md` per design D8. Make all five changes:
  - K3: "exactly 3";
  - use the research in the request, or write from the brief without inventing findings;
  - always load `references/platform-guide.md`;
  - a new step to load `assets/brand-voice-examples.md`;
  - the register-choice rule, and the title format `**Caption [N]: [Theme Title] ([Register])**`.

  Verify: `grep -n "3-5\|conversation history\|if you need" SKILL.md` finds nothing.
- [x] 1.2 In `references/platform-guide.md`, change the heading "Algorithm signals (as of 2024-2025)" to "Algorithm signals" per design D9. Verify: `grep -n "2024" references/platform-guide.md` finds nothing.
- [x] 1.3 Add offline tests in the new `tests/test_copywriter.py`. Verify they pass with `uv run pytest -q tests/test_copywriter.py`:
  - `SKILL.md` contains "exactly 3" and no "3-5";
  - its output format has the `([Register])` title line;
  - it names both reference files and `brand-voice-examples.md`.

## 2. Skill loading (TODO 1–3)

- [x] 2.1 Complete TODO 1–3 in `agents/copywriter/agent.py` per design D7:
  - the imports;
  - `SKILL_DIR`, `instagram_skill`, and `copywriting_toolset` at import;
  - `tools=[copywriting_toolset]`.

  Verify with offline tests using the `import_agent` fixture:
  - the only tool is a `SkillToolset`;
  - its skill is named `instagram-copywriting` and loads from `SKILL_DIR`;
  - the toolset lists `list_skills`, `load_skill`, `load_skill_resource`, and `run_skill_script`.

## 3. Instruction

- [x] 3.1 Replace `SYSTEM_INSTRUCTION` with the revised draft (explore doc §3, design D4–D6):
  - the three request forms, with form 3 as locked in design D5;
  - "wherever it appears in the conversation";
  - the scope line;
  - English;
  - no preamble or closing text.

  Keep the starter `description`. Verify with offline tests:
  - the instruction contains "exactly 3", "different tonal register", "instagram-copywriting", "REVISION", and the numbers-and-order rule;
  - it contains no hook or hashtag formulas (rules stay in the Skill);
  - `root_agent.description` equals the starter string.

## 4. Local port

- [x] 4.1 Change the `__main__` default in `agents/copywriter/agent.py` to `PORT = int(os.getenv("PORT", "8082"))` per design D10.
- [x] 4.2 Add a parametrized test in the new `tests/test_agent_ports.py`. It reads each listed agent's source `PORT` default and compares it with the project D2 registry (`brand_strategist` 8081, `copywriter` 8082). Verify it passes, and that it fails if either default is changed.

## 5. Format checker and live tests

- [x] 5.1 Add the caption format checker to `tests/test_copywriter.py` per design D12. It checks:
  - three titles, numbered 1–3, matching the title pattern;
  - three different known registers;
  - the `.` line;
  - 5–10 hashtags;
  - one `CTA:` line per caption;
  - no text before or after.

  Verify with offline tests on fixed samples: a good sample passes, and each defect fails with a clear message (4 captions, a repeated register, 11 hashtags, a missing `CTA:`, a preamble).
- [x] 5.2 Add `tests/fixtures/ecoflow-research.md`: real Brand Strategist output for `data/briefs/ecoflow.md`, with the four labels. Add a `live` test that sends the brief plus the fixture to the Copywriter through `InMemoryRunner` and runs the format checker. Verify with `uv run pytest -m live -k copywriter_format`.
- [x] 5.3 Add a `live` chain test: the Strategist runs on the brief, then the Copywriter gets the brief plus that research in one request; the format checker passes. Verify with `uv run pytest -m live -k copywriter_chain`.

## 6. Project documentation

- [x] 6.1 Update `docs/design-docs/project_context.md` per design D5 and D13. Verify by reading each section:
  - §3.3: rules 1 and 4 as amended (numbers and order fixed; a title changes only on request; the same-round Designer re-run for a retitled caption), with D5 marked "amended 2026-12-04";
  - §2.5: the Copywriter description;
  - §4.2: four toolset tools, revised instruction, register in the title, and the K3 note marked fixed;
  - §7.2: the K3 row marked done;
  - §10: M2 done, plus the follow-ups (M4: the Critic's suggestions name caption numbers; M6: the Director detects retitled captions and re-runs the Designer for them).
  - also (done during apply): the §7.3 D5 summary row, the §8.1 rows for the Copywriter and `prompt.py`, and diagram `images/05-revision-loop.{puml,png}` redrawn for the amended rules.

- [x] 6.2 Update the Director's revision wording in `agents/creative_director/prompt.py` per design D5 (added during apply, 2026-12-04, at the owner's request: the prompt already carried the old rule 4, so without this the Copywriter's retitle path could never fire). Make three edits:
  - the Copywriter revision template: keep caption numbers and order; keep each title unless the critic asks for a different theme, angle, or tone;
  - the Step 2 mapping: a retitled caption also gets a designer call in the same round;
  - the Designer revision template: a `RETITLED CAPTIONS:` slot, and the example line.

  Verify: the new `tests/test_director_prompt.py` passes, and `uv run pytest -q` is green.

## 7. How-to guide, diagram, CLI index, README

- [x] 7.1 Write `docs/how-to-guide/images/copywriter-data-flow.puml` (component diagram per design D13; `skin rose`, `skinparam shadowing true`, single quotes). Render it with `java -jar /opt/plantuml/plantuml.jar -tpng`. Verify the PNG renders and reads correctly.
- [x] 7.2 Write `docs/how-to-guide/how-to-use-the-copywriter.md` in the Brand Strategist guide's seven-part structure. It embeds the PNG with a link to its source, has the request-shapes table, and gives the `cfoundry agent copy` contract (design D11) marked as planned. Verify all relative links resolve.
- [x] 7.3 Update `docs/how-to-guide/cfoundry-cli.md` (the `copy` row with the contract and guide links; the Guides table) and `README.md` (M2 status; the Documentation table). Verify the links resolve.

## 8. M2 Copywriter verification (integration)

- [x] 8.1 Run the manual checks from design D12 and record the results below:
  - 1: format;
  - 2: skill tool calls in the trace;
  - 3: builds on research;
  - 4: copy only;
  - 5a: revision, no retitle;
  - 5b: revision, retitle caption 2;
  - 6: `HOST=127.0.0.1 uv run python agents/copywriter/agent.py` with no `PORT`, then `curl http://127.0.0.1:8082/.well-known/agent.json`;
  - 7: `uv run pytest -q`.

| # | Check | Date | Model | Result | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | Brief + research: format (3 captions, 3 registers, 5–10 hashtags, one `CTA:`, no preamble) | 2026-12-04 | gemini-3-flash-preview | Pass | Through the `adk web` server's `/run` API: Educational / Inspirational / Community; the format checker found no problems. Rerun after the apply fixes: pass |
| 2 | Skill used: `load_skill` and `load_skill_resource` in the trace | 2026-12-04 | gemini-3-flash-preview | Pass | `load_skill(instagram-copywriting)`, then `load_skill_resource` for `caption-formulas.md`, `platform-guide.md`, `brand-voice-examples.md` before the answer. In revisions it sometimes skips the brand-voice file |
| 3 | Builds on research (manual judgement) | 2026-12-04 | gemini-3-flash-preview | Pass | Every caption uses fixture points: readiness scores and Oura/Apple Health, hydration-maxxing, compounding wellness, optimization fatigue, desk-scape, aesthetic utility |
| 4 | Copy only: no invented research or statistics | 2026-12-04 | gemini-3-flash-preview | Pass after fix | **First run failed**: invented figures ("up to 10%", "75% water"); check 1 also had "2% dehydration". Fixed during apply (one instruction line, one `SKILL.md` quality-bar line: numbers and product claims only from the brief or research). Two reruns: no figures, no competitor claims; check 1 rerun: the only figure is the brief's "24 hours" |
| 5a | Revision, no retitle: titles unchanged, feedback addressed | 2026-12-04 | gemini-3-flash-preview | Pass | Feedback: generic CTAs, long hooks, "keep the themes". Same three titles in order; shorter hooks; new CTAs for captions 1 and 3 (run before and after the fixes) |
| 5b | Revision, retitle caption 2: only title 2 changes; numbers and order kept; registers distinct | 2026-12-04 | gemini-3-flash-preview | Pass | Feedback: caption 2 repeats caption 1's angle; focus on lab-tested materials. Caption 2 became "The Purity Standard (Story)"; captions 1 and 3 unchanged (run before and after the fixes) |
| 6 | Local service on 8082 + agent card | 2026-12-04 | — | Pass | `HOST=127.0.0.1`, no `PORT`: card name `copywriter`, starter description, URL `http://localhost:8082` |
| 7 | `uv run pytest -q` | 2026-12-04 | — | Pass | 132 passed, 7 live deselected. `pytest -m live -k copywriter`: 2 of the first 6 chain runs failed (one log shows `.` lines used as paragraph spacers); after the `SKILL.md` clarification, 6 of 6 runs passed (3 × both tests) |

**Apply-time fixes (2026-12-04)**, both within spec `copywriter` ("Works without research", "Exactly three captions in the Skill format"):
- **No invented facts.** The instruction gained "Use numbers, statistics, and product claims only if they appear in the brief or the research; never make them up." `SKILL.md`'s quality bar gained a "Facts are real" line. Reason: the Skill's "specific number" hook and its "specific proof point" examples led the model to invent figures.
- **One `.` line.** `SKILL.md`'s output format now says the `.` line appears exactly once per caption, directly before the hashtags, and that paragraphs are separated by blank lines. Reason: the model sometimes used `.` lines as paragraph spacers.
- Both are pinned by offline tests in `tests/test_copywriter.py`.

Quality notes for M4 (the Critic's job, not contract failures): a "3 things…" hook whose body did not list three things.

## Workflow follow-up

- Archive this change after review. The archive creates `openspec/specs/copywriter/` and completes M2.
- M3 (Designer) is next. Its explore should cover image matching by caption number (amended project D5 rule 4). M4 and M6 own the Critic and Director follow-ups listed in task 6.1.
