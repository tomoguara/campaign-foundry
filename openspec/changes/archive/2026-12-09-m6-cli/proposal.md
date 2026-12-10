# Proposal

## Why

`cfoundry` is how the Developer drives Campaign Foundry. Only `dev up/down` and `run` work today. Every other command is a stub that echoes its arguments and exits 1. Operators fall back to raw scripts and `curl` loops: the deploy guide's card check, `teardown_gcp.sh`, and the hand-written signing setup in the setup guide's Step 13. The contracts for these commands were designed and locked in M2–M5 and in the M6 explore ([AA], [AC]). This last M6 change builds them, so the system can be deployed, checked, run, and torn down from one tool.

## What Changes

The operator commands come first; the `agent *` runners follow ([AA]).

- **`cfoundry config`**: prints the resolved settings and where each value came from, with secrets masked (the Notion token and database IDs are never printed).
- **`cfoundry card <specialist>`**: fetches and checks one specialist's A2A agent card (HTTP 200, and its `name` matches the registry). It reads the configured URL, or the local port when none is set. `director` is a usage error (exit 2).
- **`cfoundry status`**: checks all five cards and confirms the Agent Engine exists, then prints a table. It exits 1 if anything is down. It wakes scaled-to-zero services, which also makes it the demo warm-up.
- **`cfoundry deploy`**: `--agents/-a all|director|<specialist>` (repeatable). It imports the deploy scripts' `main(args)`, so one code path serves both the script and the CLI.
- **`cfoundry teardown`**: wraps `deploy/teardown_gcp.sh`, keeping its options and exit codes. `--yes/-y` skips the prompt.
- **`cfoundry setup signing`** ([AC]): the one-time local signing setup.
  - It works out the project's default compute service account.
  - It grants the signed-in user `roles/iam.serviceAccountTokenCreator` on that account only.
  - It writes `signing_service_account` to `config.yaml`.
  - It signs one test link to verify the setup.
  - `--check` only reports and changes nothing.
  - The Director never runs it: an agent must not grant itself IAM roles.
- **`cfoundry agent strategist|copy|design|critic|pm`**: run one specialist in-process with an ADK `InMemoryRunner` (no service to start), to the contracts locked in m2-brand-strategist D13, m2-copywriter D11, m3-designer D15, m4-critic D19 and m5-project-manager D17. This includes:
  - the Critic's exit codes: 0 approved, 3 not approved;
  - the PM's `--plan` and `--no-notion`;
  - `--image-backend gemini|placeholder` on `agent design` and on `run --local` (m3-designer D22).
  
  `--remote` over A2A is out of scope.
- **`cfoundry agent director`**: inspects the Director without running a campaign: its model, its registered remote tools and their URLs, and any missing specialist URLs. It makes no network call.
- **Default signing account** ([AC]): when `signing_service_account` is empty and the credentials carry no service account (local user credentials), `get_image_links` signs as `<project number>-compute@developer.gserviceaccount.com`. Unsigned-link output names `cfoundry setup signing` as the fix.
- **Docs**: update the CLI how-to, the setup guide's Step 13, and the deploy guide's card and status checks to use the new commands. Project context §8.2 and §10 are marked done.

None of these changes is breaking: each command replaces a stub that only exited 1.

## Capabilities

### New Capabilities
- `cli`: the `cfoundry` command line: its command families, how each command reads settings, options, output and exit codes, and the operator commands (`config`, `card`, `status`, `deploy`, `teardown`, `setup signing`) and `agent *` runners. Per [B], `dev` and `run`, whose requirements live in `creative-director`, are not restated here.

### Modified Capabilities
- `creative-director`: `get_image_links` falls back to the default compute service account when none is configured, and its unsigned-link result names `cfoundry setup signing` as the fix.

## Impact

- **Code**:
  - `src/campaign_foundry/cli/`: `infra.py`, `agent.py`, a new `setup` family, `__init__.py`; `run.py` for `--image-backend`;
  - `agents/creative_director/get_image_links_tool.py`;
  - the deploy scripts only if their `main(args)` needs a small change to be imported.
- **Tests**: new offline tests for every command, faking gcloud, HTTP and the runners as the existing tests do. Live checks are opt-in only. At most one text-only live runner check per agent, and image runs use the placeholder backend unless the owner asks for one real-image run.
- **Cloud**: `setup signing` makes one IAM grant, on the compute service account only. `status` and `card` wake Cloud Run services. No deploy is needed to build or verify this change: the deployed paths can be checked with fakes, plus one optional deployed check if the owner wants it.
- **Dependencies**: none new (`typer`, `httpx`/`urllib`, ADK and `google-auth` are already present).
- **Docs**: `cfoundry-cli.md`, `how-to-set-up-campaign-foundry.md` (Step 13), `how-to-deploy-campaign-foundry.md` (card and status checks), and project context §8.2 and §10.

## Owner decisions (agreed 2026-12-09)

All three were agreed as recommended. The owner also capped live testing at one real-image run.

- **D21: `cfoundry teardown` options.** The stub has only `--yes`, but the script also has `--dry-run` and `--include-bucket`. Recommendation: expose all three, with the script's meanings.
- **D22: `cfoundry deploy` pass-through.** `deploy_orchestrator.py` also has `--new` (force a new engine) and `--action test`. Recommendation: expose `--new` only. `--action test` overlaps with `cfoundry run` and stays on the script.
- **D23: the default signing account when the grant is missing.** If the account falls back to the compute default but the user lacks the grant, the signing call fails. Recommendation: return unsigned links with a note naming `cfoundry setup signing`, not an error, so a campaign never fails just because links are unsigned.
