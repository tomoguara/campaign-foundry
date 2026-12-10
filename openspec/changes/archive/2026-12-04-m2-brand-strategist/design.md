# Design: M2 (part 1) — Brand Strategist and the D6 settings migration

> Decisions D1–D15 below are numbered for this change only. They are separate from the project-level decisions D1–D6 in `docs/design-docs/project_context.md`, which are written "project D6" here. Explore record: the author's explore notes (not published).

## Context

See `proposal.md` (Why) and the two specs for the requirements. Current state that shapes the approach:

- `agents/brand_strategist/agent.py` is the starter stub: `SYSTEM_INSTRUCTION` is empty, `root_agent` lacks `instruction`, `description`, and `tools`, and `load_dotenv()` runs at import (line 13). All six agents call `load_dotenv()` at import; `copywriter` and `critic` call it again in `__main__`.
- `src/campaign_foundry/config.py` (M1) provides `load_settings(start)`. It searches `.env` and `config.yaml` upwards from `start` (default: cwd), writes `os.environ` directly, never overrides, and raises `ConfigError` on malformed files or unknown keys. `--export` prints every `config.yaml` value unconditionally. Nothing under `src/` calls the loader yet.
- Specialist containers install only the agent's own `pyproject.toml`; `campaign_foundry` is not available there.
- `tests/` has no `conftest.py`; `test_cli.py` runs `CliRunner` from the repo root.
- `deploy_orchestrator.py` reads settings at module level (lines 54–75) and may call `gcloud` at import. The deploy scripts write URLs and engine IDs into `.env`, which under project D6 holds only secrets.
- `teardown_gcp.sh` sources `.env`, reads legacy names only (K1), and hardcodes the image bucket name in its deletion loop and in its "will be deleted" summary.

## Goals / Non-Goals

**Goals:**
- One loading path per entry point, all with the precedence shell > `.env` > `config.yaml`.
- `config.yaml` comments survive every automated write.
- Everything new is testable offline; nothing here needs a deploy.

**Non-Goals:**
- Implementing the `cfoundry agent strategist` runner (contract only, D13).
- Changing `retry.py`, the agent `pyproject.toml` files, or any Dockerfile.
- Changing the model fallback strings in code (project D6 drift note: env always wins).

## Decisions

### D1 — One change, two capabilities
The change covers the Strategist plus all D6 work assigned to M2. Requirements are split into `brand-strategist` (agent behavior) and `settings-and-deploy` (how entry points get settings). The settings work is shared by every agent, so its own spec keeps it out of the agent spec and lets the M3–M5 changes reference it. **Alternative**: a separate `m2-settings-migration` change, which was rejected because the owner put D6-M2 in scope here. Project context §8.1 lists the deploy scripts under M6; that label is updated for the D6 parts (D15).

### D2 — Output contract
Four bold labels in fixed order; 2–3 competitors, 3–5 trends; target 3–6 bullets per section and about 300–500 words overall; no citations or sources section. The labels live in a module constant `SECTION_LABELS` used to build the instruction's format block, so the offline test and the instruction share one source. **Alternatives**: per-section source lines or a fifth "Sources" section, rejected because they break the locked hand-off contract, URLs go stale, and grounding metadata is already in the event trace. Revisit as a future enhancement.

### D3 — Refusal
Only a request that directly asks the Strategist to write a caption, copy, a slogan, hashtags, or a design gets the decline: one line naming the Creative Director, then the four sections if a product or category is named, otherwise the line alone. A campaign brief ("Create a complete Instagram campaign for: ...") is research input and gets no decline. Otherwise the reply starts with the first label. (Amended during apply, 2026-12-04: the first live run declined on the EcoFlow brief, which would have put the line into the Copywriter's input and the final campaign. The same run grouped two brands in one bullet, so the instruction now says "one bullet per brand".) **Alternatives**: decline only (less useful), or silently returning research (hides the scope boundary that the M2 self-check tests).

### D4 — Instruction
An f-string built from a module constant `TODAY = datetime.date.today()`, rendering `{TODAY:%B %d, %Y}` and `{TODAY.year}`. This avoids the starter hint's nested quotes, which need Python 3.12, while the agent allows 3.11. Content follows the explore doc §3 draft. Light query recipe: at least three searches (audience, competitors, trends), each with the current year. Claims are grounded, and gaps are stated plainly. The agent works with whatever fields the request has. English output. Downstream agents other than the Creative Director are not named. **K6**: the date is computed at import and accepted (Cloud Run `--min-instances=0`); a comment names ADK's callable `instruction` as the alternative.

### D5 — Agent construction
`description="Market research and competitive insights"` (the registry string in project context §5.1), `tools=[google_search]` only, model and `GENERATE_CONTENT_CONFIG` unchanged, no temperature or token limit, logger and `__main__` unchanged. Keeping the built-in grounding tool alone also avoids ADK's restrictions on mixing built-in and function tools.

### D6 — Agent settings loader (all six agents)
```python
try:
    from campaign_foundry.config import load_settings
except ImportError:  # deployed container: campaign_foundry is not installed
    load_dotenv()    # no-op without a .env; the deploy injects the env vars
else:
    load_settings(pathlib.Path(__file__).resolve().parent)
```
Only the import is guarded, so `ConfigError` propagates. `start` is the agent's directory, so the repo-root files are found whatever the working directory is. The block is inlined in each `agent.py` (five lines; each agent's build context stays self-contained). The copywriter and critic `__main__` blocks lose their second `load_dotenv()`. **Alternatives**: a plain `load_settings()` (depends on cwd), or a shared helper file copied into every agent like `retry.py` (more files for five lines).

### D7 — CLI settings loader
A `@app.callback()` on the root Typer app in `cli/__init__.py` calls `load_settings()` (start = cwd, which is where users run `cfoundry`). It catches `ConfigError`, prints `error: <message>` to stderr, and exits 2. Click runs the group callback before a subcommand's eager `--help`, so a broken `config.yaml` also blocks `cfoundry <cmd> --help`; this was accepted as a loud, clear failure. Bare `cfoundry` still shows help (`no_args_is_help`). **Alternative**: load per command in `_common.py`, rejected because every command would need the call and it could be missed.

### D8 — Test isolation
New `tests/conftest.py` with an autouse fixture that:
1. snapshots `os.environ` and restores it afterwards (`load_settings` writes `os.environ` directly, outside `monkeypatch`);
2. writes an empty-mapping `config.yaml` (`{}`) into `tmp_path`, sets `CFOUNDRY_CONFIG` to it, and `chdir`s to `tmp_path`, so neither the callback nor `find_config_file` reaches the developer's files.

`test_config.py` keeps working because its tests set `CFOUNDRY_CONFIG`, cwd, or `start` themselves. Agent-loader tests patch `campaign_foundry.config.load_settings` before importing the agent module, because the agent's `start` points into the repo and would find the real `.env`. They load modules by file path via `importlib`, like the existing `env_utils` test. **Alternatives**: an env switch such as `CFOUNDRY_NO_SETTINGS=1` (adds a runtime knob to production code), or accepting the leak (machine-dependent results, secrets in the test process).

### D9 — `config.yaml` write-back
New `update_config_file(values: dict[str, str], path: Path | None = None)` in `config.py`, keyed by env var name and mapped back through `KEY_TO_ENV`. It works line by line. For each dotted key, it finds the parent block line (`agent_urls:` at indent 0) and then the child line (`  strategist: …`) inside that block, or a top-level line for undotted keys. It replaces only the value token with a double-quoted YAML scalar and keeps the indentation, the spacing, and the trailing `# comment`. It writes to a temp file and renames it into place. The result is re-read with `read_config` before the rename; on failure the original stays. An unknown env var name raises `ConfigError`. A key with no matching single-line scalar raises `ConfigError` listing every unwritten `NAME=value`, and the deploy prints them for manual entry. A missing `config.yaml` fails with a pointer to `config.example.yaml` and the setup guide (`docs/how-to-guide/how-to-set-up-campaign-foundry.md`; the M1 guide is archived). No new dependency. **Alternatives**: a `ruamel.yaml` round trip (a new dependency for seven values), or regenerating the file from `config.example.yaml` (loses the user's edits).

### D10 — Deploy scripts
- `env_utils.load_env_file()` calls `load_settings(project_root)` in place of `load_dotenv(.env)` and keeps its return shape, including legacy-name fallbacks after the canonical names.
- `env_utils.update_env_file_with_urls()` is replaced by a call to `update_config_file()` (via `format_env_vars_for_orchestrator()` for the name mapping); `deploy_all_specialists.py` line 515 calls it.
- `save_urls_to_env_file()` (no callers) is deleted.
- `deploy_orchestrator.py`: line 50 `load_dotenv()` becomes `load_settings(project_root)` in place, still before the module-level reads. The engine ID write-back (~lines 237–260) uses `update_config_file()`, and the manual-fallback message says `config.yaml`. The "remove from your .env" hints (~lines 391–392, 460) say `config.yaml`.
- The `cli/_common.py` `resolve_agent_url` docstring says URLs are written into `config.yaml`.
- Model fallback strings: no change.

### D11 — Export bridge `--keep-set`
`_main` gains `--keep-set` (only meaningful with `--export`): variables already present and non-empty in `os.environ` are skipped. Plain `--export` is unchanged, so re-running `eval` after editing `config.yaml` still refreshes the shell. On a missing or invalid file it keeps today's behavior: message on stderr, exit 1, empty stdout. Only teardown uses `--keep-set`. **Alternatives**: changing `--export` itself to skip set variables (breaks the documented re-run after edits), or keeping override behavior in teardown (a deliberate shell override would be lost).

### D12 — Teardown and K1
```bash
# after sourcing .env (secrets)
if ! CFG_EXPORTS="$(uv run python -m campaign_foundry.config --export --keep-set)"; then
    echo "error: cannot read config.yaml" >&2; exit 1
fi
eval "$CFG_EXPORTS"
PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-${GCP_PROJECT_ID:-${PROJECT_ID:-}}}"
REGION="${CLOUD_RUN_REGION:-${GCP_REGION:-${LOCATION:-us-central1}}}"
IMAGES_BUCKET="${GCS_IMAGES_BUCKET:-${PROJECT_ID}-campaign-images}"
IMAGES_BUCKET="${IMAGES_BUCKET#gs://}"
```
- The embedded Python resolves project and region in the same order. It receives the shell's resolved values as `TEARDOWN_PROJECT` and `TEARDOWN_REGION`, and runs with `uv run python` from the repo root, so `vertexai` is available (added during apply at the owner's request).
- The deletion loop and the "will be deleted" summary both use `gs://${IMAGES_BUCKET}`.
- The interactive project prompt remains only for a still-empty project.
- New `--dry-run` (parsed before the bridge): after resolution, it prints the same summary and exits 0 before the confirmation and any `gcloud` call.
- The offline test runs `bash deploy/teardown_gcp.sh --dry-run` with a temporary `config.yaml` (via `CFOUNDRY_CONFIG`) and a `PATH` without `gcloud`, so no cloud call is possible. It asserts the resolved values and the custom bucket. The `gcloud` presence check moves after the dry-run exit.
- K1 lands in M2, not M6, because the bridge and the name fix touch the same lines.

### D13 — `cfoundry agent strategist` contract (design only)
When implemented (later, with D3 execution in M6):
- an in-process ADK `Runner` around the imported `root_agent`;
- `--query/-q TEXT`, plus `--brief-file PATH` / `-` for stdin, matching `cfoundry run`;
- the final response text to stdout, unadorned;
- `--verbose` diagnostics (model, query, session ID, search queries) to stderr;
- a stderr warning if a label from `SECTION_LABELS` is missing;
- exits 0 on success, 1 on runtime failure after retries, 2 on usage or config errors;
- `--json` deferred.

The stub in `cli/agent.py` is unchanged in this change. The output format the Copywriter's `--input` expects is settled in `m2-copywriter`. **Alternative**: starting the A2A service and calling it, which is slower; the A2A path is covered by `cfoundry card` and the Director in M6.

### D14 — Verification
Manual checks 1–8 from the explore doc §9 (dev UI: full brief, current year in queries, bare request, refusal, no-`eval` start; optional local service and card; offline suite; settings print). One `live`-marked test sends the sample brief and asserts the four labels in order. The refusal stays manual, because an automated check would be flaky. Results (date, model, pass/fail per check) are recorded in `tasks.md`.

### D15 — Documentation
- `project_context.md`: §7.2 K1 row marked done in M2; §8.1 deploy row notes that the D6 parts landed in M2; §9.4 "Remaining (M2)" marked done and the shell bridge entry describes `--keep-set`; §10 M2 row lists D6-M2 and K1.
- How-to guide (lines 78, 311): the `eval` line stays and gains a note that agents and `cfoundry` load `config.yaml` themselves since M2, so the `eval` only matters for other shell tools.
- The archived M1 guide is not changed.

## Risks / Trade-offs

- [The line-replacement write-back misses a hand-reformatted key (flow style, multi-line)] → it fails with a clear error and the values to set by hand; the file is never half-written (temp file plus validation before the rename).
- [The CLI callback blocks `--help` when `config.yaml` is broken] → a one-line error names the file and key; accepted as loud and fixable.
- [A stale `eval` from an earlier shell session wins inside teardown, because `--keep-set` skips set variables] → teardown prints the resolved project, region, and buckets before `yes`, and `--dry-run` shows them without risk.
- [Agent tests import modules with side effects (logging, `Agent` construction)] → import by file path with the loader patched; no network at import.
- [The model ignores the length target or the label order] → the `live` test catches label order; length is a soft target only.

## Migration Plan

No deployment in M2. For a developer:
1. Pull the change; `uv sync`.
2. Run `uv run pytest -q`.
3. Start `adk web` without the `eval`.

Existing `.env` files that still hold old `*_AGENT_URL` or `AGENT_ENGINE_*` lines keep working, because `.env` outranks `config.yaml`. The owner can delete those lines once `config.yaml` holds the values. Rollback is a git revert, and the M1 `eval` workflow still works because plain `--export` is unchanged.
