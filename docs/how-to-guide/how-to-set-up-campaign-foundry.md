# How to Set Up Campaign Foundry

This guide takes you from a fresh clone to a working local environment: a Google Cloud project that can call the Gemini models on Vertex AI, and the ADK dev UI running all six agents on your machine. It ends with a real model call through one of the agents.

The optional Notion connection is covered at the end, in [What's next](#whats-next). Deploying to Cloud Run / Agent Engine is not covered here.

| | |
| --- | --- |
| **Time** | 45–90 minutes, mostly waiting on installs, billing setup, and API enablement |
| **Cost** | Cents. One text call is a fraction of a cent; one generated test image is a few cents. Nothing is deployed, so nothing runs while you are away |
| **Platform** | Linux or macOS with `bash` or `zsh` (on Windows, use WSL) |

* * *

## Contents

1. [Before you start](#1-before-you-start)
2. [How configuration works](#2-how-configuration-works)
3. [Step-by-step setup](#3-step-by-step-setup)
4. [Troubleshooting](#4-troubleshooting)
5. [Setup checklist](#5-setup-checklist)
6. [What's next](#whats-next)

* * *

## 1. Before You Start

**You need:**

*   A Google account.
*   A Google Cloud **billing account**. If you have none, the free trial at https://console.cloud.google.com/billing gives $300 of credit for 90 days. It asks for a card but does not charge it while trial credit remains. Note that some preview models used here require a paid (non-trial) billing account; see [Troubleshooting](#4-troubleshooting).
*   `git`.
*   A browser on the machine (or the ability to copy a login link from a terminal).

**You do not need:** a Gemini or Google API key, a service-account key file, Docker, or Node.js (Node.js is needed only for the optional Notion connection). Local runs authenticate with your own Google login (Application Default Credentials, "ADC").

**Decide these values first.** Each is used several times.

| Value | Rule | Recommended |
| --- | --- | --- |
| **Project ID** | 6–30 characters: lowercase letters, digits, hyphens; starts with a letter. **Globally unique and permanent**, even after deletion | `campaign-foundry-<suffix>`, e.g. your initials plus three digits |
| **Region** | A real region, **never `global`** | `us-central1` (widest Vertex AI and Agent Engine coverage) |
| **Image bucket** | 3–63 characters: lowercase letters, digits, hyphens; **globally unique** | `<project-id>-campaign-images`. Keep this convention: the teardown script deletes that exact name |

Set them once in the terminal you will use for the whole guide (adjust the values):

```bash
export PROJECT_ID="campaign-foundry-abc123"
export REGION="us-central1"
export BUCKET="${PROJECT_ID}-campaign-images"
```

These shell variables only make the commands below copy-pasteable. The permanent values go into `config.yaml` in Step 9. If you open a new terminal, re-run the three lines.

* * *

## 2. How Configuration Works

Read this once; it explains most setup problems.

| File | Holds | In git? |
| --- | --- | --- |
| `config.yaml` | **Non-secret settings**: project, region, bucket, model names, telemetry flags, agent URLs, local port base | No (git-ignored). Template: `config.example.yaml` |
| `.env` | **Secrets only**: the Notion token and database IDs (optional, needed later) | No (git-ignored). Template: `.env.example` |

The code itself reads **environment variables** (e.g. `GOOGLE_CLOUD_PROJECT`, `GEMINI_MODEL`), because that is what the Google libraries, ADK, and Cloud Run use. The loader `src/campaign_foundry/config.py` fills those variables from the two files. Each key in `config.yaml` has a comment naming the variable it fills, and `.env.example` lists every variable, commented out, with its `config.yaml` key. A variable set in your shell (or in `.env`) overrides `config.yaml`.

Precedence, highest first:

1. Variables already set in your shell (or injected by a deployment).
2. `.env`.
3. `config.yaml`.

Two commands you will use:

```bash
uv run python -m campaign_foundry.config                     # show what config.yaml resolves to
eval "$(uv run python -m campaign_foundry.config --export)"   # optional: load config.yaml into this shell
```

Neither prints anything from `.env`, so secrets never appear on screen. The agents and `cfoundry` load both files themselves (since M2), so the `eval` line is optional: use it only for other shell tools that need the settings (e.g. `gcloud` commands you type by hand). Re-run it after editing `config.yaml`.

> **Rules the loader enforces**: an unknown key in `config.yaml` is an error, so a typo, a secret, or a `port` / `host` key cannot slip in. Empty values (`""`) mean "not set". Never put `PORT`, `HOST`, `PUBLIC_PORT`, or `PUBLIC_HOST` in either file: every agent loads them, so all agents would try to bind the same port. Those are passed per process.

* * *

## 3. Step-by-Step Setup

Each step ends with a **Verify** check. Do not move on until it passes.

### Step 1 — Install `uv`

`uv` manages Python and the project's dependencies; it downloads a suitable Python (3.11 or 3.12) for you.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Restart the terminal (or `source` the file the installer names) so `uv` is on your `PATH`.

**Verify**: `uv --version` prints a version.

### Step 2 — Install the Google Cloud CLI (`gcloud`)

*   **Debian / Ubuntu** (x86-64 and ARM64):

    ```bash
    sudo apt-get update
    sudo apt-get install -y apt-transport-https ca-certificates gnupg curl
    curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg \
      | sudo gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg
    echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" \
      | sudo tee /etc/apt/sources.list.d/google-cloud-sdk.list
    sudo apt-get update && sudo apt-get install -y google-cloud-cli
    ```

*   **macOS** (Homebrew): `brew install --cask google-cloud-sdk`
*   **Anything else**, or if the above fails: follow https://cloud.google.com/sdk/docs/install (archive install).

**Verify**: `gcloud version` prints `Google Cloud SDK …`.

### Step 3 — Clone the Repository and Install Dependencies

```bash
git clone <repository-url> campaign-foundry
cd campaign-foundry
uv sync
uv run pytest -q
```

`uv sync` creates `.venv` and installs everything, including the `cfoundry` CLI. The test run is **offline**: it needs no cloud account and costs nothing.

**Verify**: `uv sync` finishes without errors, and pytest reports all tests passed, with some **deselected**. The deselected tests are the **live** tests, which call real services and run only when asked: the paid model tests (Step 10), the free Notion checks ([What's next](#whats-next)), and each agent's own live tests (see its guide).

> All remaining commands are run from the repository root.

### Step 4 — Log In to the gcloud CLI

```bash
gcloud auth login
```

A browser opens; sign in with the Google account that will own the project. Without a local browser (e.g. over SSH), use `gcloud auth login --no-launch-browser` and follow the link it prints.

**Verify**: `gcloud auth list` shows your account as `ACTIVE`.

> This login is for **`gcloud` commands**. The Python code uses a separate credential, ADC, set up in Step 7. You need both.

### Step 5 — Create the Project and Turn On Billing

A dedicated project is strongly recommended: the teardown script deletes buckets and services by name, and an isolated project keeps costs and permissions clean.

```bash
gcloud projects create "$PROJECT_ID" --name="Campaign Foundry"
gcloud config set project "$PROJECT_ID"

gcloud billing accounts list        # copy the ACCOUNT_ID (format XXXXXX-XXXXXX-XXXXXX)
gcloud billing projects link "$PROJECT_ID" --billing-account=XXXXXX-XXXXXX-XXXXXX
```

**Verify**:

```bash
gcloud config get-value project                                                  # → your project ID
gcloud billing projects describe "$PROJECT_ID" --format="value(billingEnabled)"   # → True
```

**Recommended: a budget alert.** In the console, go to **Billing → Budgets & alerts → Create budget**, scope it to this project, set an amount (e.g. $100), and add email alerts at 50 / 90 / 100%. Image generation and Agent Engine are the main spenders.

### Step 6 — Enable the APIs

Five APIs are required. Two more are needed later for deployment and are cheaper to enable now.

```bash
gcloud services enable \
  aiplatform.googleapis.com \
  run.googleapis.com \
  storage.googleapis.com \
  secretmanager.googleapis.com \
  artifactregistry.googleapis.com \
  cloudbuild.googleapis.com \
  iamcredentials.googleapis.com
```

| API | Used for | Required now? |
| --- | --- | --- |
| `aiplatform` (Vertex AI) | Gemini text and image models; Agent Engine | Yes |
| `run` (Cloud Run) | Hosts the five specialist agents | Yes |
| `storage` (Cloud Storage) | Generated images; deployment staging | Yes |
| `secretmanager` | Notion credentials at deploy time | Yes |
| `artifactregistry` | Container images for Cloud Run | Yes |
| `cloudbuild` | Builds the containers during deployment | Recommended |
| `iamcredentials` | Signs the image links in the final campaign ([Step 13](#step-13--sign-image-links-locally)) | Required before real-image runs |

Enabling can take a minute or two.

**Verify**:

```bash
gcloud services list --enabled --format="value(config.name)" \
  | grep -E 'aiplatform|^run\.|^storage\.|secretmanager|artifactregistry|cloudbuild|iamcredentials'
```

All seven names are listed.

### Step 7 — Set Up Application Default Credentials (ADC)

ADC is the credential that `google-genai`, ADK, and `google-cloud-storage` use on your machine. No key file is needed, and none should be created.

```bash
gcloud auth application-default login
gcloud auth application-default set-quota-project "$PROJECT_ID"
```

The second command bills API quota to your project and removes "no quota project" warnings.

**Verify**:

```bash
gcloud auth application-default print-access-token >/dev/null && echo "ADC OK"
uv run python -c "import google.auth; c, p = google.auth.default(); print('ADC project:', p)"
```

The Python line prints your project ID (a harmless warning may appear above it).

### Step 8 — Create the Image Bucket

The Designer agent stores generated images here. Create it private, with uniform access, **in the same region** you will use for Cloud Run:

```bash
gcloud storage buckets create "gs://$BUCKET" \
  --project="$PROJECT_ID" \
  --location="$REGION" \
  --uniform-bucket-level-access \
  --public-access-prevention
```

Nothing needs public access: people see images through short-lived signed links, and the Critic agent reads them server-side through Vertex AI.

**Verify** (describe, then a write / read / delete round-trip):

```bash
gcloud storage buckets describe "gs://$BUCKET" --format="value(name,location)"
echo "setup check" | gcloud storage cp - "gs://$BUCKET/setup-check.txt"
gcloud storage cat "gs://$BUCKET/setup-check.txt"      # → setup check
gcloud storage rm "gs://$BUCKET/setup-check.txt"
```

The location printed must match `$REGION` (shown in capitals, e.g. `US-CENTRAL1`).

### Step 9 — Create `config.yaml`

```bash
cp config.example.yaml config.yaml
git check-ignore -v config.yaml          # must print a .gitignore rule; if it prints nothing, STOP
gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)"   # for the table below
```

Edit `config.yaml`:

| Key | Set to |
| --- | --- |
| `gcp.project` | your project ID |
| `gcp.project_number` | the number printed above |
| `gcp.location` | `global` (keep: this is the model endpoint, and `global` unlocks preview models) |
| `cloud_run.region` | your region, e.g. `us-central1` (**never** `global`; must match the bucket) |
| `gcs.images_bucket` | your bucket name, without `gs://` |
| `gemini.use_vertexai` | `true` (keep) |
| `gemini.model` | `gemini-3-flash-preview` (keep unless Step 10 says otherwise) |
| `gemini.image_model` | `gemini-3.1-flash-image` (keep unless Step 10 says otherwise) |
| `image_links.expiry_hours` | `24` (keep), or any whole number of hours from 1 to 168: how long the signed image links stay valid |
| `telemetry.*` | keep as shipped |

**Leave empty for now**: `signing_service_account` (set in [Step 13](#step-13--sign-image-links-locally)), `agent_urls.*`, and `agent_engine.*` (filled during deployment). Keep `port_base: 8081` unless ports 8081–8086 are taken on your machine.

**`.env` is not needed for this guide.** It holds only secrets, and the only secrets (Notion) come later. If you already have a `.env` in the repository root, see the warning below.

> **Warning — API keys in `.env`.** This project uses ADC, not API keys. If a `.env` in the repository root contains `GEMINI_API_KEY` or `GOOGLE_API_KEY` (for example copied from another project), remove or comment them out. If the Vertex settings are ever missing from the environment, the Google SDK silently falls back to such a key. That sends calls to the separate Gemini Developer API (AI Studio) and bills that key's account instead of your project.

**Verify**:

```bash
uv run python -m campaign_foundry.config
git status --short          # config.yaml must NOT be listed
```

The first command prints `NAME=value` lines. Check that `GOOGLE_CLOUD_PROJECT`, `CLOUD_RUN_REGION`, and `GCS_IMAGES_BUCKET` are correct and that `CLOUD_RUN_REGION` is a real region.

### Step 10 — Confirm the Models Are Reachable (Live Tests)

The live tests make one tiny text call and generate one small image through the same SDK the agents use. They load `config.yaml` through the loader and create the client with no arguments, so they prove that billing, the Vertex AI API, ADC, the `global` endpoint, the model names, and the configuration all work together.

```bash
uv run pytest -m live -s -q tests/test_models.py
```

Expected:

```text
text model gemini-3-flash-preview -> 'ready'
image model gemini-3.1-flash-image -> <N> bytes, image/png, saved to /tmp/pytest-of-<user>/…/m1-smoke.png
2 passed, … deselected
```

Open the saved image to see it. To run only the cheap text check: `uv run pytest -m live -s -q -k text_model`.

A `429 RESOURCE_EXHAUSTED` right after enabling the API is normal: wait a minute and retry. For other errors, see [Troubleshooting](#4-troubleshooting).

### Step 11 — Launch the ADK Dev UI

```bash
eval "$(uv run python -m campaign_foundry.config --export)"   # optional since M2
uv run adk web agents --port 8086
```

The `eval` line is optional: each agent loads `.env` and `config.yaml` itself when `adk web` imports it (since M2). It only matters for other shell tools that need the settings. After editing `config.yaml`, restart `adk web`.

Port 8086 keeps the dev UI clear of the specialist agents' local ports 8081–8085 (the local port scheme is `port_base` plus the agent's position in the pipeline).

Open http://127.0.0.1:8086.

**Verify**: the agent dropdown lists all six agents: `brand_strategist`, `copywriter`, `creative_director`, `critic`, `designer`, `project_manager`.

### Step 12 — End-to-End Check Through an Agent

In the dev UI, select **`critic`** and send:

```text
Review this Instagram caption for a smart water bottle: "Stay hydrated! Buy now. #water"
```

**Verify**: the reply uses the strict review format, with **POSTS REVIEW**, **VISUALS REVIEW**, and **OVERALL ASSESSMENT** sections. VISUALS shows `NOT_REVIEWED` (no images were given) and POSTS most likely `NEEDS_REVISION`. This confirms the full path ADK → ADC → Vertex AI → your configured model.

Stop the dev UI with **Ctrl-C**.

> Some agents are still under construction and may not answer fully yet; the Critic is the reliable one to test with.

### Step 13 — Sign Image Links Locally

**Required before any run that generates real images** (`image_backend: gemini`). The Creative Director's `get_image_links` tool turns each `gs://` image into an HTTPS link that opens in a browser. On your machine, ADC holds your user account, which cannot sign links on its own. It signs as a service account through the IAM Credentials API instead, and that needs two things: the service account's address in `config.yaml`, and permission for your account to sign as it. Without them, the links come back unsigned and don't open (the bucket is private), and the campaign says `Generated Images (links are not signed):`.

Use the project's default compute service account, the identity the deployed agents also sign with. One command does the whole setup:

```bash
uv run cfoundry setup signing
```

It:
1. reads your signed-in gcloud account and the project number (looking it up and writing `gcp.project_number` if it is empty);
2. grants your account `roles/iam.serviceAccountTokenCreator` on the default compute service account (`<project number>-compute@developer.gserviceaccount.com`), or on `signing_service_account` if that is already set. The grant covers that one service account only, never the project, and running the command again adds nothing;
3. writes the address to `signing_service_account` in `config.yaml`;
4. signs a test payload, retrying every 10 s for up to 2 minutes while the grant applies.

It ends with `test signing: works` and exit code 0. If the grant hasn't applied after 2 minutes, it exits 1; run `uv run cfoundry setup signing --check` a few minutes later. `--check` only reports (the account, whether the grant is there, whether a test signing works) and changes nothing. Signing uses your application-default credentials: if `--check` still fails with the grant in place, run `gcloud auth application-default login` with the same account as gcloud.

Even with `signing_service_account` empty, local runs sign as the default compute service account when `gcp.project_number` is set. Without the grant, the links come back unsigned with a note naming `cfoundry setup signing`, and the campaign carries on.

**The same by hand** (what the command runs):

```bash
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format="value(projectNumber)")
SIGNER="$PROJECT_NUMBER-compute@developer.gserviceaccount.com"
gcloud iam service-accounts add-iam-policy-binding "$SIGNER" \
  --project="$PROJECT_ID" \
  --member="user:$(gcloud config get-value account)" \
  --role="roles/iam.serviceAccountTokenCreator"
echo "$SIGNER"
```

Then set `signing_service_account` in `config.yaml` to the address printed last. The grant can take a minute or two to apply.

The links stay valid for `image_links.expiry_hours` (default 24, at most 168, the V4 signed-URL limit). The Director states this lifetime in the final campaign and in the request it sends the Project Manager, which copies it to the Notion page.

**Verify**:

```bash
uv run cfoundry setup signing --check
```

Both lines are listed. Then sign one link for an object in your bucket (any image the Designer made, or upload one first):

```bash
uv run python -c "
import sys; sys.path.insert(0, 'agents/creative_director')
from campaign_foundry.config import load_settings; load_settings()
from get_image_links_tool import get_image_links
print(get_image_links(['gs://$BUCKET/campaign-images/<object>.png']))"
```

The result shows `'signed': True` and `'expires_in_hours': 24`, and the printed link opens the image in a browser.

**You are set up.**

* * *

## 4. Troubleshooting

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `uv: command not found` / `gcloud: command not found` after install | Shell not reloaded | Open a new terminal, or `exec $SHELL -l` |
| `projects create` fails: ID in use | Project IDs are global and permanent, even after deletion | Choose another ID |
| `billing projects link` permission error | Your account cannot use that billing account | Use the account that owns the billing account, or ask its admin |
| `services enable` fails with a billing error | Billing not linked yet | Finish Step 5, then retry |
| Warning "no quota project" / `403 USER_PROJECT_DENIED` | ADC quota project not set | `gcloud auth application-default set-quota-project "$PROJECT_ID"` |
| `DefaultCredentialsError` | ADC not created | Step 7 |
| `403 PERMISSION_DENIED … aiplatform` | Vertex AI API not enabled yet, or billing off | Re-check Steps 5 and 6; wait 1–2 minutes after enabling |
| `404 NOT_FOUND` / "model … not found" | Model name wrong, not served at the `global` endpoint, or not available to your account (some preview models need paid, non-trial billing) | Keep `gcp.location: global`; check the exact model ID in the Vertex AI Model Garden; if a preview model is unavailable, set the current GA Flash model in `gemini.model` / `gemini.image_model` |
| `429 RESOURCE_EXHAUSTED` | Shared quota busy, common right after enabling the API | Wait a minute and retry; the agents also retry automatically |
| Bucket create fails: name unavailable | Bucket names are global | Pick another name and set `gcs.images_bucket` |
| `ConfigError: … unknown key(s)` | Typo in `config.yaml`, or a secret / `port` / `host` key added there | Compare with `config.example.yaml`; secrets go in `.env`; ports are set per process |
| Live test fails: "not set (fill config.yaml)" | `config.yaml` missing, or a required key empty | Step 9; check with `uv run python -m campaign_foundry.config` |
| Dev UI: errors about project, API key, or credentials | `config.yaml` is missing, or a value in it is wrong or empty | Run `uv run python -m campaign_foundry.config` to see what it resolves to, fix `config.yaml`, then restart `adk web` |
| Dev UI: `402 RESOURCE_EXHAUSTED … Your prepayment credits are depleted … AI Studio`, although Cloud billing is active | The call went to the **Gemini Developer API (AI Studio)**, not Vertex AI. The Vertex settings (`gemini.use_vertexai`, `gcp.project`) were missing, so the SDK fell back to a `GEMINI_API_KEY` / `GOOGLE_API_KEY` that it found in `.env`. AI Studio credits are separate from Cloud billing | Check `uv run python -m campaign_foundry.config` shows `GOOGLE_GENAI_USE_VERTEXAI=true` and the project, then restart `adk web`. Remove those API keys from this project's `.env` so a missing setting fails loudly instead |
| `adk web` lists fewer than six agents | Wrong directory | Run from the repository root: `uv run adk web agents --port 8086` |
| Image links say `links are not signed`, or open as `AccessDenied` | No project number and no `signing_service_account`, or your account lacks `roles/iam.serviceAccountTokenCreator` on the signing account | `uv run cfoundry setup signing` (Step 13); check with `--check` after 1–2 minutes |
| `get_image_links` error naming `image_links.expiry_hours` | The value is not a whole number from 1 to 168 | Fix it in `config.yaml` |
| `no text model configured: set gemini.model in config.yaml` | `gemini.model` is empty; there is no fallback model | Step 9 |
| `adk web`: port already in use | Something else is on 8086 | Stop it, or set `port_base` (e.g. `9101`) and use `--port 9106` |

* * *

## 5. Setup Checklist

**Tools**
- [ ] `uv --version` and `gcloud version` work (Steps 1–2)
- [ ] `uv sync` completes; offline `uv run pytest -q` passes with the live tests deselected (Step 3)
- [ ] `gcloud auth list` shows the right account as active (Step 4)

**Google Cloud project**
- [ ] Project created; `gcloud config get-value project` shows it (Step 5)
- [ ] `billingEnabled` is `True` (Step 5)
- [ ] Budget alert created (Step 5, recommended)
- [ ] Vertex AI, Cloud Run, Cloud Storage, Secret Manager, Artifact Registry enabled (Step 6)
- [ ] Cloud Build and IAM Credentials enabled (Step 6, recommended)

**Credentials and storage**
- [ ] ADC created and its quota project set; the Python check prints your project (Step 7)
- [ ] Private image bucket created in your region; round-trip succeeded (Step 8)

**Configuration**
- [ ] `config.yaml` created from `config.example.yaml` and confirmed git-ignored (Step 9)
- [ ] Project, project number, a real region (not `global`), and the bucket name set; checked with `uv run python -m campaign_foundry.config` (Step 9)
- [ ] No `GEMINI_API_KEY` / `GOOGLE_API_KEY` in this project's `.env`, if a `.env` exists (Step 9)

**Working system**
- [ ] `uv run pytest -m live -s -q tests/test_models.py`: text model replied and an image was generated (Step 10)
- [ ] Dev UI on port 8086 lists all six agents (Step 11)
- [ ] The Critic answered in the POSTS / VISUALS / OVERALL review format (Step 12)
- [ ] `uv run cfoundry setup signing --check` reports `test signing: works` (Step 13, before real-image runs)

* * *

## What's Next

*   **Use the agents**: [How to Use the Brand Strategist](how-to-use-the-brand-strategist.md) is the first agent guide. The [`cfoundry` CLI index](cfoundry-cli.md) lists every command, its status, and its guide.
*   **Architecture and design**: `docs/design-docs/project_context.md` describes the agents, the A2A wiring, the data contracts, and the design decisions (§9.4 covers configuration in depth).
*   **Notion integration (optional)**: see [Connect Notion](#optional-connect-notion) below.
*   **Deployment** to Cloud Run (five specialists) and Vertex AI Agent Engine (the Creative Director) uses the scripts in `deploy/`: see [How to Deploy Campaign Foundry](how-to-deploy-campaign-foundry.md). It needs three more APIs (Cloud Resource Manager, Telemetry, Cloud Trace).
*   **Cost while idle**: an empty or nearly empty bucket costs effectively nothing, and nothing else runs until you deploy. To remove everything, delete the project: `gcloud projects delete "$PROJECT_ID"`.

### Optional: Connect Notion

The Project Manager agent can copy each campaign's timeline and tasks into two Notion databases. This is optional; without Notion, the agent still returns the full text timeline. The setup takes about 15 minutes and costs nothing.

**What the agent expects:**

*   **Five values, all set or none:** three secrets in `.env` (`NOTION_TOKEN`, `NOTION_PROJECT_DATABASE_ID`, `NOTION_TASKS_DATABASE_ID`) and the two databases' names in `config.yaml` (`notion.projects_data_source`, `notion.tasks_data_source`). With only some set, the agent logs a warning naming the missing ones and runs text-only.
*   **The Notion MCP server 2.6.1** on your `PATH`, which needs Node.js 18 or later.
*   **Columns are flexible.** The agent reads each database's columns at runtime and fills those that exist.
*   **People columns are never filled**, because a token cannot assign users. Owners go in a plain Text column.
*   **Tasks has exactly one relation to Projects.**

**1. Create an internal connection.**
*   Open the Notion developer portal at https://app.notion.com/developers/connections.
*   Choose **Developer connections → New connection**, with authentication method **API token**.
*   Select the workspace that will hold the databases, and allow it to read, update, and insert content.
*   Copy the token from the **Configuration** tab.

Only a **workspace owner** can create one. If the button is greyed out, select a workspace you own or create a free one for this project.

> A **personal access token** (developer portal → Personal access tokens) also works, but it acts as you across your whole workspace and it expires. Prefer the internal connection, which reaches only what you add it to.

**2. Create two full-page databases.**

*   **Projects:** Name (Title), Status, Start Date (Date), Launch Date (Date), Budget (Number), Description (Text).
*   **Tasks:** Name (Title), **Project** (two-way Relation → Projects), **Owner (Text, not Person)**, Deadline (Date), Status, Phase (Select: Strategy / Creation / Review / Launch).

If you use Notion's Tasks template:

*   Its required **Assignee** (Person) column cannot be deleted. Leave it; the agent ignores it.
*   Make sure you end up with **one** relation to Projects, not two.

**3. Give the connection access to both databases.**

*   **In the developer portal:** open the connection → **Content access** → add both databases.
*   **Or in Notion:** on each database's full page → **•••** → **Connections** → add the connection.

Add it **at each database's top level**, not just on a page or view that contains it. A new connection sees nothing until you add it.

**4. Copy each database ID.** Open the database as a full page. In the URL `notion.so/<workspace>/<32-characters>?v=…`, the ID is the 32 characters **before `?v=`**.

**5. Store the values.**

```bash
cp .env.example .env              # skip if .env already exists
git check-ignore -v .env          # must print a .gitignore rule; if it prints nothing, STOP
```

Then fill in `NOTION_TOKEN`, `NOTION_PROJECT_DATABASE_ID`, and `NOTION_TASKS_DATABASE_ID` in `.env`.

**6. Name the databases in `config.yaml`.** The agent finds both databases by name, so no ID ever reaches the model. Add (or uncomment) this block, using each database's name exactly as its header shows it:

```yaml
notion:
  projects_data_source: Projects   # fills NOTION_PROJECTS_DATA_SOURCE
  tasks_data_source: Tasks         # fills NOTION_TASKS_DATA_SOURCE
```

Use the **database's** name, not the title of a row inside it. These names are not secrets; the IDs stay in `.env`, where the agent's write guard uses them to allow writes only into these two databases.

**7. Install the Notion MCP server.**

```bash
node --version                                         # v18 or later
npm install -g @notionhq/notion-mcp-server@2.6.1
command -v notion-mcp-server                           # must print a path
```

Keep version 2.6.1: the agent's tools and checks were verified against it.

**8. Verify (free, read-only).**

```bash
uv run pytest -m live tests/test_notion.py -s -q
```

The test reads both databases directly through the Notion API (not through the MCP server), so a pass means the token works and both databases are shared with the connection.

*   **Pass:** it prints each database's columns (never the token) and reports `2 passed`.
*   **Checks:** both databases are reachable and distinct, each has a title column, and Tasks has exactly one relation to Projects.
*   **Not configured:** the test skips when none of the three values are set.

| Test failure | Fix |
| --- | --- |
| `HTTP 401` | Token wrong, revoked, or expired: copy it again |
| `HTTP 404` | Connection not added at the database's top level (step 3), a view ID copied instead of the database ID (step 4), or the connection is in another workspace |
| "exactly one relation to Projects, found 2" | Delete the extra relation column in Tasks |
| "needs all three values or none" | Fill all three `NOTION_*` values, or clear all three |

Then try the agent: [How to Use the Project Manager](how-to-use-the-project-manager.md) runs a plan with Notion and shows how to delete the pages it creates.
