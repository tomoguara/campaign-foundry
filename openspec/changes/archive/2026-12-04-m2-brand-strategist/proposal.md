# Proposal: M2 (part 1) — Brand Strategist and the D6 settings migration

## Why

The Brand Strategist is still the starter stub (TODO 1–2 open), and it is the first specialist in the pipeline: its research is the Copywriter's input, so its output contract must be fixed before `m2-copywriter` starts. M2 also owns the rest of project decision D6 (settings in `config.yaml`, secrets in `.env`): until the agents, `cfoundry`, and the deploy and teardown scripts read settings through the loader, every `adk web` session needs a manual `eval`. Without that `eval`, a forgotten export can bill the wrong account. Teardown (K1) also cannot find the project with the canonical settings.

Source: the author's explore notes (not published; explore complete 2026-12-04).

## What Changes

- **Brand Strategist agent** (`agents/brand_strategist/agent.py`): a research-only system instruction (TODO 1) and the agent wiring (TODO 2): `description`, `instruction`, and `tools=[google_search]`. The output is exactly four labelled sections. Every search includes the current year. It declines to write copy or visuals.
- **Settings loading in all six agents**: `load_dotenv()` is replaced by an import-guarded `load_settings(<agent dir>)`, which falls back to `load_dotenv()` in deployed containers. The second `load_dotenv()` in the copywriter and critic `__main__` blocks is removed.
- **Settings loading in `cfoundry`**: a root callback calls `load_settings()` once. A malformed `config.yaml` exits 2.
- **Test isolation**: a new `tests/conftest.py` keeps the developer's `config.yaml` and `.env` out of the test process.
- **Deploy write-back**: the five `*_AGENT_URL` values and the Agent Engine ID and resource name are written to `config.yaml`, not `.env`, with comments preserved (targeted line replacement). The deploy scripts read settings through the loader. `env_utils.save_urls_to_env_file()` is removed.
- **Export bridge**: a new `python -m campaign_foundry.config --export --keep-set` skips variables already set. Plain `--export` is unchanged.
- **Teardown (K1)**: reads settings through the bridge and resolves the canonical names first, keeping the legacy names as fallbacks. It deletes `$GCS_IMAGES_BUCKET` and adds `--dry-run`. **BREAKING** (for anyone relying on it): teardown now aborts when `config.yaml` cannot be read, instead of prompting.
- **`cfoundry agent strategist`**: contract designed only (design D13). The CLI stub stays unchanged in this change.
- **Docs**: `project_context.md` (§7.2 K1, §8.1, §9.4, §10) and the how-to guide (the `eval` line becomes optional).

## Capabilities

### New Capabilities

- `brand-strategist`: the research-only specialist: its input forms, the four-section output contract, current-year search, scope discipline and refusal, tools, and model configuration.
- `settings-and-deploy`: how every entry point gets its settings: agents, `cfoundry`, deploy scripts, the export bridge, and teardown. Also how deploy results are written back to `config.yaml`.

### Modified Capabilities

None (no specs exist yet; this is the project's first change).

## Impact

- **Code**: `agents/*/agent.py` (all six), `src/campaign_foundry/config.py`, `src/campaign_foundry/cli/__init__.py`, `src/campaign_foundry/cli/_common.py` (docstring), `deploy/env_utils.py`, `deploy/deploy_all_specialists.py`, `deploy/deploy_orchestrator.py`, `deploy/teardown_gcp.sh`.
- **Tests**: new `tests/conftest.py`; new offline tests for the loaders, write-back, `--keep-set`, and teardown `--dry-run`; one `live` test for the four labels.
- **Docs**: `docs/design-docs/project_context.md`, `docs/how-to-guide/how-to-set-up-campaign-foundry.md`.
- **Dependencies**: none new.
- **Not in scope**: the Copywriter and K3 (`m2-copywriter`); implementing the `cfoundry agent` runner; any deployment (M6); Director wiring (M6).
