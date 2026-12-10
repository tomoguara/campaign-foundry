# Design

## Context

See proposal.md (Why) and the specs (`cli`, `creative-director`) for the behavior. The current state that shapes the approach:

- **Stubs.** `cli/infra.py` (`card`, `deploy`, `teardown`, `status`, `config`) and `cli/agent.py` (six runners) are stubs that call `not_implemented()` and exit 1. Their options predate the locked runner contracts: for example, `--input/-i` JSON is replaced by `-b/-f` plus plain-text upstream files.
- **Working pieces to reuse:**
  - `cli/run.py`: brief input (`-b` xor `-f`, `-` = stdin), importing an agent from `agents/`, `InMemoryRunner`;
  - `cli/_stream.py`: event rendering;
  - `cli/_remote.py`: the Agent Engine client;
  - `cli/dev.py`: the card path, `resolve_names`;
  - `cli/_common.py`: the registry, `resolve_agent_url`, `local_url`.
- **Output checkers already exist:**
  - `SECTION_LABELS` (Strategist);
  - `campaign_foundry.captions.check_captions`;
  - `campaign_foundry.verdict.parse_verdict`;
  - `campaign_foundry.plan.plan_problems`.
- **Deploy entry points:**
  - `deploy/deploy_all_specialists.py` and `deploy/deploy_orchestrator.py` expose `main(argv)` (m6-deploy). The specialists script exits 1 on a partial deploy (m6-deploy D14).
  - `deploy/teardown_gcp.sh` takes `--dry-run` and `--include-bucket` and reads `yes` from stdin to confirm.
- **Settings:** the CLI loads them once at startup (`_load_settings` in `cli/__init__.py`). Shell values win, then `config.yaml` (via `KEY_TO_ENV`), then `.env` secrets.
- **Signing:** `get_image_links` signs as `SIGNING_SERVICE_ACCOUNT`, else as the credentials' own service account. Otherwise it returns plain links with `signed: false`. An exception during signing currently returns `status: error`.

## Goals / Non-Goals

**Goals:**
- One code path per behavior: the CLI imports the deploy scripts and the output checkers rather than copying them.
- Every command can be tested offline with fakes (HTTP, `gcloud`, the ADK runner, the deploy `main`s), as `test_cli.py`, `test_dev.py` and `test_deploy_*` already are.
- The runners' stdout chains: each one's stdout, saved to a file, is a valid input to the next.

**Non-Goals:**
- `--remote` runners over A2A, `--json` output, and revision input to runners. All are deferred by the M2–M5 contracts.
- Changing the deploy scripts' behavior or the teardown script.
- Adding a deployed check to this change's verification. The deployed paths are tested with fakes; `card` and `status` are checked live against `cfoundry dev up`.

## Decisions

### D1. Module layout
- `infra.py` keeps `card`, `status`, `config`, `deploy` and `teardown`.
- A new `setup.py` adds the `setup` command family, with `signing`.
- A new `_runner.py` holds what the six runners share:
  - brief input, moved out of `run.py` so `run` and the runners parse it the same way;
  - agent import;
  - an `InMemoryRunner` turn that returns the final text and prints `--verbose` diagnostics;
  - `--image-backend` handling.
- A new `_requests.py` builds each runner's request message from the brief and the upstream files.
- **Alternative:** one module per command. Rejected: `card`/`status` and the runners share too much for the split to help.

### D2. Requests built to the shapes the Director sends
`_requests.py` builds the shapes the specialists' specs already define, so a runner exercises the same request path as a campaign:
- **Form 1 or 2:** the brief, then each upstream text under a heading.
- **Designer:** gets only the research's Key Strategic Insights.
- **Critic:** the full-review shape, with "Captions without an image" computed from the `--design` blocks.
- **Project Manager:** the request shape, with Generated Images as `gs://` URIs only. Signing stays the Director's job, as m5 D17 says.

Offline tests feed each built request to the specialist's existing request examples and parsers, so a request shape cannot drift without a test failing.

**Alternative:** sending upstream files verbatim, unlabeled. Rejected: the specialists classify requests by these labels.

### D3. Output checks reuse the agents' own checkers
Each runner prints the reply on stdout, then runs its checker and writes any warnings to stderr:

| Runner | Checker |
| --- | --- |
| `strategist` | `SECTION_LABELS` |
| `copy` | `check_captions` |
| `design` | its block checks: count, `Generated: ERROR`, `Concept name:`, format against the reported size |
| `critic` | `parse_verdict` |
| `pm` | `plan_problems` |

Exit codes:
- `critic`: 0, 3 or 1, from `parse_verdict`.
- `pm`: 0 or 1, from `plan_problems`. A rejected plan is still printed, so it can be inspected.
- `design`: counts the images the tool reported as made.

### D4. `card` and `status`
- **Fetching:** `urllib`, with no new dependency. The URL comes from `resolve_agent_url`, the same rule as the Director: the configured URL, else the local port.
- **"Up"** means HTTP 200, parseable JSON, and a `name` equal to the specialist's registered agent name.
- **Timeouts:** 30 s for a remote URL, so a scaled-to-zero Cloud Run service can start; 5 s for a local one.
- **`status`:**
  - fetches the five cards in parallel threads;
  - looks the engine up through the `_remote` client only when `agent_engine.id` is set;
  - otherwise shows the engine as `not configured`, which doesn't count as down, so `status` is useful with `cfoundry dev up` alone.
- **Alternative:** `status` fails when no engine is configured. Rejected: it would always fail during local development.

### D5. `config` sources
- **Snapshot:** `cli/__init__.py` records the shell environment before it loads settings, so `config` can name each value's source:
  - `shell` when it was set before loading;
  - `.env` when a setting was placed in `.env` (owner D25);
  - `config.yaml` when it came from the file;
  - `default` when the code default applies (`port_base` 8081, image-link lifetime 24 h);
  - `unset` otherwise.
- **Secrets:** every key from `.env` prints as `set` or `not set`, never its value. The Notion keys are always listed, so their absence shows.
- **Alternative:** reuse `python -m campaign_foundry.config`. Rejected: it prints only `config.yaml` values and has no sources.

### D6. `deploy` imports the scripts
- **Loading:** `deploy/` is not a package, so `infra.deploy` loads each script by path with `importlib`, as the tests do.
- **Calls:**
  - specialists: `deploy_all_specialists.main(["--only", "<names>"])`, or no `--only` for all five;
  - Director: `deploy_orchestrator.main(["--action", "deploy"] + ["--new"])`, with `--new` only when given.
- **Failure:** a `SystemExit(1)` from the specialists script stops before the Director.
- **Order:** with both targets, the specialists run first. The URLs they write back to `config.yaml` are reloaded into the process environment before the Director deploys, so the Director gets the new URLs. The CLI loaded settings at startup, so without the reload it would deploy the old ones.
- **Validation:** `--new` without `director` or `all` exits 2. Names are resolved with `dev.resolve_names` before any import, so an unknown name exits 2 with no `gcloud` call.
- **Alternative:** subprocess calls. Rejected in [AA]: two code paths, and harder to test.

### D7. `teardown` runs the script
- The script is Bash, so `teardown` runs `bash deploy/teardown_gcp.sh` with `--dry-run` and `--include-bucket` passed through.
- `--yes` writes `yes\n` to the script's stdin. Otherwise stdin is inherited, so the script's own prompt asks.
- The script's exit code is passed through.
- **Alternative:** porting teardown to Python. Rejected: the script is verified and tested (m6-deploy), and porting adds risk for no user-visible gain.

### D8. `setup signing`
The steps, each printed as it runs:
1. **Account:** read the signed-in account (`gcloud config get-value account`). The member is `user:` for a person and `serviceAccount:` for an address ending in `gserviceaccount.com`.
2. **Project number:** use `gcp.project_number`, else look it up with `gcloud projects describe` and write it back. The `get_image_links` default needs it too (D9).
3. **Signing account:** `signing_service_account`, else the default compute account.
4. **Grant:** `gcloud iam service-accounts add-iam-policy-binding <sa> --member=<member> --role=roles/iam.serviceAccountTokenCreator`, on that service account only. It is idempotent by IAM semantics.
5. **Write** `signing_service_account` with `update_config_file`.
6. **Test:** sign a fixed payload through the IAM `signBlob` path that `get_image_links` uses, so the test proves what a campaign needs. Retry every 10 s for up to 2 minutes.

`--check` runs steps 1–3, reads the service account's IAM policy for the binding, and runs step 6 once, granting nothing and writing nothing.

The signed-in account's address is printed only in this command's own output and never stored in files or logs.

### D9. `get_image_links` default and unsigned fallback (D23)
- **Default:** when no service account is configured and the credentials carry none, the account is `<GOOGLE_CLOUD_PROJECT_NUMBER>-compute@developer.gserviceaccount.com`. With no project number, the links stay unsigned.
- **Fallback:** any error from the credential refresh or from signing is caught. The result is then the plain links with `signed: false` and `note: "links are not signed: run cfoundry setup signing"`, and the error goes to the log.
- **Unchanged:** the Director prompt's "links are not signed" header and the Project Manager's unsigned labels need no change.
- **Deployed side:** on Agent Engine, the m6-deploy probe still requires `signed: true`, so a deployed signing fault still shows.

### D10. `--image-backend` (amended by owner D24 during apply, 2026-12-09)
- On `agent design`, the option sets `IMAGE_BACKEND` in the process environment before the agent module is imported, so it wins over `config.yaml` for that run only (m3-designer D22).
- **D24:** it is **not** on `run --local`. There the Director calls the Designer and Critic over A2A, as the separate processes `cfoundry dev up` started (or Cloud Run), so a variable set in the CLI process reaches neither. The option moves to `cfoundry dev up`, which passes `IMAGE_BACKEND` to the specialists it starts: both the Designer (which makes the images) and the Critic (which handles placeholder images) see the same backend. `run` has no such option. The m3-designer D22 text assumed in-process specialists; M6 runs them as services.

### D11. Tests and live checks
- **Offline:** every requirement's scenarios run against fakes:
  - an HTTP stub server for cards;
  - a fake `gcloud` on `PATH`, as in `test_teardown.py`;
  - stub deploy `main`s;
  - a stub `InMemoryRunner` returning canned replies, including replies that trigger each warning and each exit code.
- **Live (opt-in, `-m live -k cli`):**
  - `card` and `status` against `cfoundry dev up`, which is local and free;
  - one text-only run each of `agent strategist`, `copy`, `critic` and `pm --no-notion`;
  - `agent design` once with `--image-backend placeholder`;
  - exactly one real-image run: `agent design` with a one-caption input and the Gemini backend, **1 image billed**, inspected right after;
  - `setup signing --check`, plus one real `setup signing` against the owner's project, after the owner confirms.
- **No deploy is needed.**

## Risks / Trade-offs

- **[D9 fallback hides a real signing fault locally]** → The note names the fix, the log keeps the error, and the deployed probe still requires signed links.
- **[`setup signing` grants an IAM role]** → It runs only when the Developer types it, never from an agent. It is scoped to one service account, idempotent, and reported. `--check` changes nothing.
- **[`status` wakes Cloud Run services]** → Intended (the demo warm-up). There is no idle cost at `min-instances=0`.
- **[Stale URLs between the two deploy steps]** → Reloaded after the specialists' write-back (D6), and tested.
- **[Request shapes drift from the Director's]** → Offline tests check them against the specialists' parsers (D2).
- **[Long real runs block the terminal]** → The runners print progress with `--verbose`. Ctrl-C exits with 130 and no traceback, as `run --local` does.

## Migration Plan

None for users: each command replaces a stub that exited 1. The runners' stub options (`--input/-i` JSON, `--concepts`) are replaced by the locked contracts. The docs and `tests/test_cli.py`'s stub tests are updated in the same change. There is no rollback concern: nothing deployed changes.
