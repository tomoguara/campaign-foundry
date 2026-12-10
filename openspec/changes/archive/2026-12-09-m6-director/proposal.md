# Proposal: M6a — Creative Director wired to the specialists (`m6-director`)

## Why

All five specialists work, but the Creative Director cannot call them:
- TODO 2 in `agents/creative_director/agent.py` is open, so the Director has only `display_image` and `get_image_links`.
- TODO 3 is open, so its `App` has no compaction.
- The orchestration prompt was edited in M2–M5 but has never run against real specialists.
- No spec describes the Director.
- Running the whole pipeline locally means five terminals and hand-exported URLs.
- Local image links come back unsigned.
- Every agent silently falls back to `gemini-2.5-flash` when `GEMINI_MODEL` is unset (K2/K14).

This change makes the Director work end to end **locally**, before anything is deployed. It is the first of three M6 changes (`m6-director`, `m6-deploy`, `m6-cli`), built and archived in that order.

Source: the author's explore notes (not published; explore done 2026-12-08, decisions [A]–[AB]; this change carries the ones marked `m6-director`).

## What Changes

- **Director wiring (TODO 2)**:
  - one specialist table in `creative_director/agent.py` (tool name, URL variable, description);
  - a `RemoteA2aAgent` plus an `AgentTool` for each specialist whose URL is set, with its card at `/.well-known/agent.json`;
  - each description is the specialist's own agent-card description;
  - a startup warning names any unset URL variables.
- **Compaction (TODO 3)**: an `EventsCompactionConfig` with an `LlmEventSummarizer` on `GEMINI_MODEL`, interval 3 and overlap 1.
- **K2/K14 — model required**:
  - one shared check replaces every `os.getenv("GEMINI_MODEL", "gemini-2.5-flash")` fallback: in the six agents, the Critic's `review_image`, and the deploy scripts;
  - an unset model now stops with a hint naming `gemini.model`.
  - **BREAKING** for anyone relying on the silent fallback.
- **Image links**:
  - a new setting `image_links.expiry_hours` (`IMAGE_LINK_EXPIRY_HOURS`), default 24, maximum 168;
  - `get_image_links` signs links for that long and returns `expires_in_hours`;
  - the Director states the lifetime in the Generated Images header it sends the Project Manager, and the PM copies it into the Notion page and its reply, replacing the hardcoded "one hour";
  - local signing (`signing_service_account`) becomes a documented setup step.
- **Local full pipeline**:
  - new `cfoundry dev up` / `cfoundry dev down`: start the five specialists in the background on their D2 ports, with logs and a PID file, and stop them by PID;
  - `cfoundry run --local` and `--local --local-specialists` execute (D3 rules 3–5, 7, 9): the Director runs in-process, streams its output, and supports same-session follow-up. The default mode and `--dry-run` stay stubs until `m6-deploy`.
- **Borderline brief**: `data/briefs/borderline.md`, an avoid-line brief tuned locally so the revision loop fires once and then approves.
- **Verification**:
  - offline wiring tests;
  - one opt-in live wiring test with placeholder images;
  - four recorded manual runs: a placeholder flow run, one real-image run, the retitle proof, and the borderline loop.
- **Docs**:
  - new `docs/how-to-guide/how-to-use-the-creative-director.md`;
  - the setup guide's signing step;
  - the CLI index;
  - README;
  - `project_context.md`.

## Capabilities

### New Capabilities

- `creative-director`: the orchestrator. Covers:
  - the specialist registry and remote tools, with descriptions, the card path, and the missing-URL warning;
  - compaction;
  - the pipeline order and the D5 revision rules as the prompt states them;
  - the retitle rule;
  - the image tools, link lifetime and signing;
  - its model configuration;
  - the local full-pipeline commands (`cfoundry dev up/down`, `cfoundry run --local`).
  
  The request shapes it sends remain owned by `critic` and `project-manager` and are referenced from here.

### Modified Capabilities

- `project-manager`: the request shape's Generated Images header and the project page's Generated Images note state the link lifetime given in the request, instead of a fixed one hour (MODIFIED: "Request shapes", "Generated Images on the project page", "Director's Project Manager request").
- `designer`: "Model configuration and local port" drops "beyond the existing fallbacks" (MODIFIED); the other specialist specs already say "the configured model" and need no change.
- `settings-and-deploy`: adds the `image_links.expiry_hours` setting and the rule that an unset `GEMINI_MODEL` stops every agent and deploy script with a hint (ADDED). No existing requirement changes.

## Impact

- **Code**:
  - `agents/creative_director/agent.py`, `get_image_links_tool.py`, `prompt.py`;
  - `agents/project_manager/agent.py`, for the lifetime wording;
  - the five other `agents/*/agent.py` and `agents/critic/image_review_tool.py` (K2/K14);
  - `src/campaign_foundry/config.py` and `config.example.yaml`;
  - `src/campaign_foundry/cli/run.py` and a new `cli/dev.py`;
  - `deploy/deploy_orchestrator.py`, `deploy/deploy_all_specialists.py` and `deploy/env_utils.py`: the K2 check only.
  - The agents get the model check from a small module copied into each agent package (the containers have no `campaign_foundry`); a test keeps the copies identical.
- **Data**: new `data/briefs/borderline.md`.
- **Tests**:
  - new `tests/test_director.py`, `tests/test_dev.py` and `tests/test_model_required.py`;
  - updates to `tests/test_cli.py`, `tests/test_project_manager.py`, `tests/test_director_prompt.py` and `tests/test_config.py`.
- **External systems**:
  - The manual runs call the text and image models and write images to the owner's bucket.
  - The real-image runs cost roughly 3–9 image generations and reviews each.
  - The PM step writes to Notion when it is configured.
  - Nothing is deployed.
- **Owner setup**: set `signing_service_account` and grant your account `roles/iam.serviceAccountTokenCreator` on that SA (one-time).
- **Not in scope** (`m6-deploy`):
  - deploying, IAM grants (K24 and the Critic's bucket read), K5, K8, K19, K23, K25, K26;
  - forwarding `IMAGE_LINK_EXPIRY_HOURS` to Agent Engine;
  - the default and `--dry-run` modes of `cfoundry run`;
  - teardown and the deployed demo.
- **Not in scope** (`m6-cli`): the `agent *` runners, `card`, `status`, `config`, `deploy` and `teardown`.
