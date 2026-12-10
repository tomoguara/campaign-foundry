# Tasks

## 1. Test isolation

- [x] 1.1 Add `tests/conftest.py` with the autouse fixture from design D8 (snapshot and restore `os.environ`; empty-mapping `config.yaml` in `tmp_path`, `CFOUNDRY_CONFIG` pointing at it, `chdir` to `tmp_path`); verify `uv run pytest -q` is green and a temporary assertion in one CLI test shows no developer `config.yaml` value (e.g. `GOOGLE_CLOUD_PROJECT`) in `os.environ`

## 2. Export bridge `--keep-set`

- [x] 2.1 Add `--keep-set` to `python -m campaign_foundry.config` per design D11; verify new tests in `tests/test_config.py`: plain `--export` still prints a shell-set variable, `--keep-set` omits it, empty shell values are not treated as set, and a missing or invalid file exits 1 with empty stdout
- [x] 2.2 Update `project_context.md` §9.4 "Shell bridge" to describe `--keep-set` (teardown only; plain `--export` unchanged); verify the documented commands match `--help`

## 3. `config.yaml` write-back helper

- [x] 3.1 Implement `update_config_file()` in `src/campaign_foundry/config.py` per design D9; verify new offline tests: values updated for `agent_urls.*` and `agent_engine.*`, every comment and unrelated line unchanged (compare with the original apart from the target lines), the result passes `read_config`, an unknown env var raises `ConfigError`, a flow-style or missing key raises `ConfigError` listing the unwritten values and leaves the file untouched, and a missing file raises with a pointer to the setup guide

## 4. Agent settings loader (all six agents)

- [x] 4.1 Replace `load_dotenv()` with the design D6 block in all six `agents/*/agent.py`, and remove the second `load_dotenv()` from the copywriter and critic `__main__` blocks; verify `grep -n "load_dotenv()" agents/*/agent.py` shows only the `ImportError` fallbacks
- [x] 4.2 Add offline tests (import by file path, loader patched per design D8): the loader is called with the agent's directory; with `campaign_foundry` hidden, import falls back without error; a `ConfigError` from the loader propagates; verify `uv run pytest -q` is green
- [x] 4.3 Add the note to the how-to guide's `eval` lines (78, 311): agents and `cfoundry` load `config.yaml` themselves since M2, so the `eval` is optional (design D15); verify by reading the rendered section

## 5. CLI settings loader

- [x] 5.1 Add the root `@app.callback()` in `src/campaign_foundry/cli/__init__.py` per design D7; verify new tests: `config.yaml` with `port_base: 9101` (via `CFOUNDRY_CONFIG`) moves the ports a command resolves; an unknown key makes `cfoundry run --help` print one `error:` line and exit 2; bare `cfoundry` still shows help; the existing CLI tests stay green

## 6. Deploy scripts

- [x] 6.1 Migrate `deploy/env_utils.py` per design D10 (`load_settings` in `load_env_file`, write-back via `update_config_file`, delete `save_urls_to_env_file`) and update the call in `deploy_all_specialists.py`; verify `test_url_env_matches_deploy_mapping` still passes and a new test with a temporary `config.yaml` shows `load_env_file()` returning the canonical project and region with no legacy variables set
- [x] 6.2 Migrate `deploy/deploy_orchestrator.py` per design D10 (loader in place of line 50, engine ID write-back to `config.yaml`, messages say `config.yaml`); verify `uv run python -c "import ast,sys; ast.parse(open('deploy/deploy_orchestrator.py').read())"` and `grep -n "\.env" deploy/deploy_orchestrator.py` shows no write-back to `.env`
- [x] 6.3 Update the `resolve_agent_url` docstring in `src/campaign_foundry/cli/_common.py` to say `config.yaml`; update `project_context.md` §8.1 deploy row to note that the D6 parts landed in M2; verify by reading both

## 7. Teardown and K1

- [x] 7.1 Update `deploy/teardown_gcp.sh` per design D12 (bridge with `--keep-set` and exit check, canonical names first in the shell and the embedded Python, `IMAGES_BUCKET` with the `gs://` prefix stripped in the summary and the deletion loop, `--dry-run` before the confirmation and the `gcloud` check); verify `bash -n deploy/teardown_gcp.sh`
- [x] 7.2 Add an offline test that runs `bash deploy/teardown_gcp.sh --dry-run` with a temporary `config.yaml` (custom bucket `gs://my-own-bucket`) and a `PATH` without `gcloud`; verify it exits 0, prints the project, region, and `gs://my-own-bucket`, and does not prompt; a second case with an invalid `config.yaml` exits non-zero before any deletion
- [x] 7.3 Mark K1 done in M2 in `project_context.md` §7.2 (and in the §9.5 troubleshooting row), and mark D6 "Remaining (M2)" in §9.4 done; verify by reading the sections
- [x] 7.4 Run the embedded Agent Engine delete with `uv run python` from the repo root instead of the system `python3` (which may lack `vertexai`, so the delete was skipped silently); verify `bash -n deploy/teardown_gcp.sh` and the teardown tests pass (added at the owner's request, 2026-12-04)

## 8. Brand Strategist agent

- [x] 8.1 Write TODO 1 in `agents/brand_strategist/agent.py`: `TODAY`, `SECTION_LABELS`, and the f-string `SYSTEM_INSTRUCTION` per design D2–D4 (draft in the explore doc §3, with the length target); verify an offline test that `SECTION_LABELS` equals the four labels in order and each appears in `SYSTEM_INSTRUCTION` along with `TODAY.year`
- [x] 8.2 Complete TODO 2 per design D5 (`description`, `instruction`, `tools=[google_search]`); verify an offline test that `root_agent.description == "Market research and competitive insights"` and the only tool is `google_search`
- [x] 8.3 Add a `live`-marked test that sends `data/briefs/ecoflow.md` to the agent through an in-process ADK runner and asserts the four labels appear once each in order; verify with `uv run pytest -m live -k strategist`
- [x] 8.4 Update `project_context.md` §10 M2 row to list D6-M2 and K1 next to K3; verify by reading the row

## 9. M2 Strategist verification (integration)

- [x] 9.1 Run the explore doc §9 checks 1–8 (`uv run adk web agents --port 8086` with no `eval`: full brief, current year in every query, bare request, refusal, Vertex routing; optional local service and card; `uv run pytest -q`; `uv run python -m campaign_foundry.config`) and record the results below

| # | Check | Date | Model | Result | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | Full brief (four sections, 2–3 competitors, 3–5 trends) | 2026-12-04 | gemini-3-flash-preview | Pass | Via the `adk web` server's `/run` API (no browser): starts with `**Audience Insights:**`, order OK, 3 competitors, 4 trends, 616 words. Also 3/3 in-process runs and the `live` test |
| 2 | Current year in every search query | 2026-12-04 | gemini-3-flash-preview | Pass | All grounding queries contained 2026 (3–6 queries per run) |
| 3 | Bare research request | 2026-12-04 | gemini-3-flash-preview | Pass | In-process runner: four sections, no request for missing fields (736 words, above the soft target) |
| 4 | Refusal (caption request) | 2026-12-04 | gemini-3-flash-preview | Pass | `adk web` `/run`: one-line decline naming the Creative Director, then research; no caption, no hashtags. "Write me a catchy slogan." → decline line only |
| 5 | No `eval` needed; Vertex routing | 2026-12-04 | gemini-3-flash-preview | Pass | `adk web` started with every `config.yaml` variable and `GEMINI_API_KEY`/`GOOGLE_API_KEY` removed from its environment; the agent loaded `config.yaml` itself and answered via Vertex |
| 6 | Local service + agent card (optional) | 2026-12-04 | — | Pass | `PORT=8081 HOST=127.0.0.1`: card name `brand_strategist`, description "Market research and competitive insights", URL `http://localhost:8081` |
| 7 | `uv run pytest -q` | 2026-12-04 | — | Pass | 109 passed, 5 live deselected; `pytest -m live -k strategist` passed |
| 8 | `uv run python -m campaign_foundry.config` | 2026-12-04 | — | Pass | Resolves from the repo `config.yaml` |

## Workflow follow-up

- Optional: repeat checks 1 and 4 by hand in the dev UI (http://127.0.0.1:8086) to see them in the browser; the runs above used the same server's API.

- Write the author's m2-copywriter explore notes (not published) and explore change `m2-copywriter`; it consumes the research contract in `specs/brand-strategist/spec.md`.
- Archive this change after review; the archive creates `openspec/specs/brand-strategist/` and `openspec/specs/settings-and-deploy/`.
