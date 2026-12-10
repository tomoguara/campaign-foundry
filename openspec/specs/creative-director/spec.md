# creative-director Specification

## Purpose

Defines the Creative Director: the orchestrator that calls the five specialists over A2A in pipeline order, enforces the Critic's verdict with a capped revision loop, hands back signed image links, and can be run locally against local or deployed specialists.

## Requirements

### Requirement: One remote tool per configured specialist
For each specialist whose URL variable is set and non-empty, the Director SHALL register one remote agent tool, named `brand_strategist`, `copywriter`, `designer`, `critic`, or `project_manager`, that calls the specialist over A2A using the agent card at `<URL>/.well-known/agent.json`. A specialist whose URL is unset SHALL get no tool.

#### Scenario: All five set
- **WHEN** the Director is created with all five `*_AGENT_URL` variables set to `http://localhost:8081` … `http://localhost:8085`
- **THEN** it has seven tools: `display_image`, `get_image_links`, and the five specialist tools, each pointing at its URL plus `/.well-known/agent.json`

#### Scenario: Trailing slash
- **WHEN** a URL variable ends with `/`
- **THEN** the card URL contains no double slash

### Requirement: Remote tool descriptions match the agent cards
Each specialist tool's description SHALL be the description that specialist publishes in its own agent card, so the Director's model sees one wording per agent.

#### Scenario: Description drift
- **WHEN** a specialist's agent-card description is changed and the Director's copy is not
- **THEN** the offline test suite fails, naming the specialist

### Requirement: Registry matches the CLI's specialist list
The Director's specialist registry SHALL use the same five URL variable names as the `cfoundry` specialist registry.

#### Scenario: Variable renamed in one place
- **WHEN** a URL variable name differs between the Director and `cfoundry`
- **THEN** the offline test suite fails

### Requirement: Available-agents list
The Director's instruction SHALL list exactly the specialists that have a tool, one line each; with none configured it SHALL say that no specialist agents are configured.

#### Scenario: Partial set
- **WHEN** only the Strategist and Copywriter URLs are set
- **THEN** the instruction lists `brand_strategist` and `copywriter` and no other specialist

### Requirement: Missing specialist URLs warned at startup
When at least one specialist URL variable is unset, the Director SHALL log one warning at creation naming every unset variable. It SHALL still start.

#### Scenario: No PM URL
- **WHEN** the Director is created with every URL set except `PM_AGENT_URL`
- **THEN** one warning names `PM_AGENT_URL`, and the Director starts with four specialist tools

### Requirement: Agent cards read on first use
The Director SHALL NOT contact any specialist when it is created; a specialist's card SHALL be read the first time its tool is called, and an unreachable card SHALL surface as that tool's error.

#### Scenario: Offline creation
- **WHEN** the Director module is imported with five URLs set and no network
- **THEN** the import succeeds

### Requirement: Event compaction
The Director's app SHALL compact session events with a summarizer that uses the configured text model, every 3 invocations with an overlap of 1.

#### Scenario: Compaction configured
- **WHEN** the Director's app is created with `GEMINI_MODEL=gemini-3-flash-preview`
- **THEN** its compaction uses that model, interval 3, overlap 1

### Requirement: Deliverables survive compaction
The compaction summary SHALL be made from the specialists' replies as well as the text, and SHALL keep the latest version of each deliverable verbatim: the brief, the Key Strategic Insights, the captions, the designer blocks with their `gs://` URIs, the last verdict, the plan, and the image links.

#### Scenario: Quote after compaction
- **WHEN** a session is compacted after a delivered campaign and the user then asks for captions 1 and 3 exactly as delivered
- **THEN** the Director quotes the delivered text without calling the copywriter

### Requirement: Rewritten work never presented as delivered
The Director SHALL NOT present new or rewritten work as the version that was delivered; when the exact earlier text is not available to it, it SHALL say so.

#### Scenario: Missing text
- **WHEN** the Director no longer has a delivered caption's exact text and the user asks for it
- **THEN** it says the exact text is not available and offers to have it produced again, rather than presenting a rewrite as delivered

### Requirement: Pipeline order
The Director's instruction SHALL run a full campaign as STEP 1 Strategist, STEP 2 Copywriter, STEP 3 Designer, STEP 4 Critic with the revision loop, STEP 5 Project Manager, then the final presentation, using the request shapes defined by the `critic` and `project-manager` specifications for STEP 4 and STEP 5.

#### Scenario: Full run order
- **WHEN** a full campaign runs locally against five local specialists
- **THEN** the specialists' logs show the calls in the order Strategist, Copywriter, Designer, Critic, then any revision calls, then the Project Manager

### Requirement: Revision loop capped
The Director SHALL revise everything the Critic marks NEEDS_REVISION and re-review the full revised package, for at most 2 revision rounds per user message, enforced in code and not only in the prompt. After the cap it SHALL proceed with the latest versions and state the last verdict and score.

#### Scenario: Third revision blocked
- **WHEN** the Copywriter has completed 3 calls in one user message and the Director calls it again
- **THEN** the call is refused with a message stating the cap

#### Scenario: Loop fires and approves
- **WHEN** the borderline brief is run locally with real images
- **THEN** the Critic's first verdict is NEEDS_REVISION, a revision round runs, and the final presentation states an APPROVED verdict

#### Scenario: Cap reached is reported openly
- **WHEN** a run is still NEEDS_REVISION after 2 revision rounds
- **THEN** the final presentation states the last verdict and score and does not claim approval

### Requirement: Failed image review retried, not regenerated
When the Critic reports an image as `review failed` (it could not read the image, for example a transient 403), the Director SHALL retry the review instead of sending that image to the Designer. The retry SHALL NOT count as a revision round, in the prompt or in the code cap; total Critic attempts per user message stay bounded.

#### Scenario: Transient review failure
- **WHEN** the Critic's first verdict has VISUALS NEEDS_REVISION only because every image's review failed, and POSTS is APPROVED
- **THEN** the Director calls the critic again with the same request, calls no designer, and still has 2 revision rounds left

### Requirement: Repeated review failure reported, not approved
If the same image's review fails again after the retry, the Director SHALL NOT retry or regenerate it again; it SHALL continue with the latest versions and state in the final presentation that the image's review failed, never that the image was approved.

#### Scenario: Review failed twice
- **WHEN** the retried review fails again for the same image
- **THEN** no image is regenerated for it, and the final presentation states that its review failed

### Requirement: Retitled caption gets a new image
When a revision gives a caption a new title, the Director SHALL ask the Designer for a new image for that caption in the same round.

#### Scenario: Retitle follow-up
- **WHEN** after a delivered campaign the user asks to retitle caption 2
- **THEN** in that turn the Copywriter returns the retitled caption, the Designer returns a new image for caption 2, and the Critic re-reviews

### Requirement: Image link lifetime is a setting
`get_image_links` SHALL sign each link for the number of hours in `IMAGE_LINK_EXPIRY_HOURS` (default 24, allowed 1–168) and SHALL return that number as `expires_in_hours` together with the links and whether they are signed. A value outside 1–168 or not an integer SHALL return an error naming the setting.

#### Scenario: Default lifetime
- **WHEN** `get_image_links` signs links with no lifetime set
- **THEN** each link expires 24 hours after it was made and the result carries `expires_in_hours: 24` and `signed: true`

#### Scenario: Out of range
- **WHEN** `IMAGE_LINK_EXPIRY_HOURS=200`
- **THEN** the tool returns an error naming `image_links.expiry_hours` and the allowed range

### Requirement: Link lifetime stated in what the Director hands on
The final presentation's Generated Images header and the Generated Images section of the Project Manager request SHALL state the lifetime returned by `get_image_links` ("links expire N h after the run"); when the links are unsigned they SHALL say so instead.

#### Scenario: 24-hour links
- **WHEN** `get_image_links` returns `expires_in_hours: 24`
- **THEN** the final presentation and the Project Manager request both say the links expire 24 h after the run

### Requirement: Signed links repaired from the tool's output
The Director SHALL replace any signed image URL in its `project_manager` request and in its own text that is a near-miss of a URL `get_image_links` returned (the same object path, or the single closest path in the same bucket) with that exact URL, in code. It SHALL leave every other URL unchanged.

#### Scenario: One character changed
- **WHEN** the Director writes a link to `…18fb7a1a.png` and `get_image_links` returned `…18fb7d1a.png`
- **THEN** the PM receives, and FINAL shows, the exact returned URL

#### Scenario: Unknown URL
- **WHEN** the text holds a storage URL that matches no returned link
- **THEN** it is left unchanged

### Requirement: Links refreshed before a late PM retry
Before retrying the Project Manager, the Director SHALL call `get_image_links` again when the links may have expired, judged against the lifetime it was given.

#### Scenario: Prompt wording
- **WHEN** the Director's prompt is read
- **THEN** the retry rule refers to the stated lifetime, not to a fixed hour

### Requirement: Display image skipped when deployed
On Agent Engine, `display_image` SHALL return success without saving an artifact; under `adk web` it SHALL save the image as an artifact.

#### Scenario: Deployed call
- **WHEN** `display_image` runs where artifact saving is unavailable
- **THEN** it returns success and no error reaches the Director

### Requirement: Director model configuration
The Director SHALL use the model named by `GEMINI_MODEL` with the D1 retry policy (6 attempts, exponential base 2, 5 s initial delay, 120 s timeout per call) and SHALL fail to start, naming `gemini.model`, when no model is configured.

#### Scenario: No model
- **WHEN** the Director module is imported with `GEMINI_MODEL` unset
- **THEN** the import fails with an error naming `gemini.model` in `config.yaml`

### Requirement: Local specialists started together
`cfoundry dev up` SHALL start the five specialists as background local A2A services on their D2 ports on `127.0.0.1`, write each one's output to `.cfoundry/dev/<agent>.log` and their process IDs to `.cfoundry/dev/pids.json`, wait up to 30 s for each agent card to answer, and print the shell line that exports the five local URLs. `--only` SHALL start a named subset.

#### Scenario: All five up
- **WHEN** `cfoundry dev up` runs with the ports free
- **THEN** within 30 s each card at `http://127.0.0.1:808N/.well-known/agent.json` answers, the PID file lists five processes, the export line is printed, and the exit code is 0

#### Scenario: Subset
- **WHEN** `cfoundry dev up --only critic,designer` runs
- **THEN** only the Critic and Designer are started

#### Scenario: Subset by any name
- **WHEN** `--only` names an agent by its CLI name (`design`), its folder name (`designer`) or its tool name
- **THEN** that agent is selected, and an unknown name exits 2

### Requirement: Local startup failures reported
`cfoundry dev up` SHALL refuse to start an agent whose port is already in use or that is already recorded as running, and SHALL report an agent whose card does not answer within 30 s with the path of its log; any failure SHALL exit 1.

#### Scenario: Port taken
- **WHEN** port 8084 is in use and `cfoundry dev up` runs
- **THEN** the Critic is not started, the message names port 8084, and the exit code is 1

#### Scenario: Agent never answers
- **WHEN** the Designer exits during startup
- **THEN** the message names the Designer and `.cfoundry/dev/designer.log`, and the exit code is 1

### Requirement: Local specialists stopped by recorded PID
`cfoundry dev down` SHALL stop only the processes recorded in `.cfoundry/dev/pids.json`, never by name or pattern, then remove the stopped entries. A recorded process that has already exited SHALL be reported and removed without error.

#### Scenario: Stop all
- **WHEN** `cfoundry dev down` runs after `dev up`
- **THEN** the five recorded processes are stopped, the PID file is empty or removed, and the exit code is 0

#### Scenario: Unrelated process
- **WHEN** another process on the machine runs `agents/critic/agent.py` and was not started by `dev up`
- **THEN** `cfoundry dev down` leaves it running

### Requirement: Local Director run
`cfoundry run --local` SHALL run the Director in-process, after setting each specialist URL from its setting or, when unset or with `--local-specialists`, from its local port. It SHALL print the session ID first, then stream the Director's text as it arrives.

#### Scenario: Fully local
- **WHEN** `cfoundry run --local --local-specialists -f data/briefs/ecoflow.md` runs with `config.yaml` holding Cloud Run URLs
- **THEN** the Director's specialist tools point at `http://localhost:8081` … `8085`

#### Scenario: Deployed specialists
- **WHEN** `cfoundry run --local -f data/briefs/ecoflow.md` runs with `config.yaml` holding Cloud Run URLs
- **THEN** the Director's specialist tools point at those URLs

#### Scenario: Plugin log on stderr
- **WHEN** `cfoundry run --local` runs
- **THEN** stdout holds only the session line, the Director's text and the tool-call markers, and everything else printed during the run (the logging plugin, with its token counts) goes to stderr

### Requirement: Local run follow-up and exit codes
With stdin a terminal, after each turn `cfoundry run --local` SHALL prompt `reply (blank to quit) >` and send the reply in the same session until a blank line; without a terminal it SHALL exit after the first turn. It SHALL exit 0 on a completed run, 1 when the run fails, and 2 on a usage error, and take the user ID from `CFOUNDRY_USER_ID` (default `cfoundry-user`).

#### Scenario: Piped brief
- **WHEN** `cat data/briefs/ecoflow.md | cfoundry run --local -f -` completes
- **THEN** no reply prompt is shown, the session ID has been printed, and the exit code is 0

#### Scenario: Run fails
- **WHEN** the Director's run raises an error
- **THEN** the error is printed and the exit code is 1

### Requirement: Borderline demo brief
The repository SHALL include `data/briefs/borderline.md`: the D4 template's opening line and seven fields plus an `- Avoid: …` extra line that a first draft tends to break, such that a local real-image run with it fires at least one revision round and ends APPROVED. Local runs with placeholder images SHALL end APPROVED (the approve path).

#### Scenario: Brief format
- **WHEN** `data/briefs/borderline.md` is checked against the D4 template
- **THEN** it has the opening line, the seven fields, and a non-empty `- Avoid:` line

### Requirement: Deployed Director run
`cfoundry run` without `--local` SHALL send the brief to the deployed Director on the Agent Engine named by `agent_engine.id` in `cloud_run.region`, print the session ID first, then stream the Director's text and one `→ tool` / `← tool` line per specialist call as they arrive. Its follow-up loop, exit codes, and user ID SHALL follow the same rules as `cfoundry run --local`.

#### Scenario: Piped brief
- **WHEN** `cat data/briefs/ecoflow.md | cfoundry run -f -` completes against a deployed Director
- **THEN** stdout starts with the session ID, no reply prompt is shown, and the exit code is 0

#### Scenario: Follow-up on a terminal
- **WHEN** `cfoundry run -f data/briefs/ecoflow.md` finishes a turn with stdin a terminal and the user types a reply
- **THEN** the reply is sent in the same Agent Engine session

#### Scenario: Stream fails
- **WHEN** the Agent Engine stream raises an error
- **THEN** a one-line error is printed and the exit code is 1

### Requirement: Deployed run needs an engine
When `agent_engine.id` is empty, `cfoundry run` without `--local` SHALL stop before any network call with an error that names `agent_engine.id`, says to deploy the Director first or use `--local`, and exits 1.

#### Scenario: Nothing deployed
- **WHEN** `cfoundry run -b "…"` runs with `agent_engine.id` empty
- **THEN** it prints the error naming `agent_engine.id` and `--local`, makes no network call, and exits 1

### Requirement: Interrupting a deployed run
When the user presses Ctrl-C during a deployed run, `cfoundry run` SHALL stop the client, print a one-line warning that the run may continue on Agent Engine (and keep spending) until it finishes, and exit 130.

#### Scenario: Ctrl-C mid-run
- **WHEN** the user presses Ctrl-C while the deployed Director is streaming
- **THEN** the warning is printed and the exit code is 130

### Requirement: Dry run is offline
`cfoundry run --dry-run`, with or without `--local`, SHALL run neither the Director nor any specialist and SHALL make no model call and no network call. It SHALL exit 0 when every configuration check passes and 1 when any fails, naming each failing setting.

#### Scenario: No calls
- **WHEN** `cfoundry run --dry-run -f data/briefs/ecoflow.md` runs with network access blocked
- **THEN** it completes without any network attempt

#### Scenario: Missing engine in default mode
- **WHEN** `cfoundry run --dry-run -b "…"` runs with `agent_engine.id` empty
- **THEN** the report names `agent_engine.id` as failing and the exit code is 1

### Requirement: Dry run report
The dry-run report SHALL list the configuration checks and their results, the specialist tools that would be registered with the URL each resolves to, and the planned pipeline including the revision cap. In the default mode it SHALL state that the URLs come from the local configuration and may differ from those fixed when the Director was deployed.

#### Scenario: Local dry run
- **WHEN** `cfoundry run --local --local-specialists --dry-run -f data/briefs/ecoflow.md` runs
- **THEN** the report lists the five tools at `http://localhost:8081` … `8085`, the pipeline order, and the 2-round revision cap

#### Scenario: Default-mode label
- **WHEN** `cfoundry run --dry-run -f data/briefs/ecoflow.md` runs with an engine ID set
- **THEN** the report says the specialist URLs are from the local configuration and may differ from the deployed Director's

### Requirement: Deployed links are signed
On Agent Engine, `get_image_links` SHALL return signed links (`signed: true`) with the configured lifetime, so the final presentation and the Project Manager request carry links that open without a sign-in.

#### Scenario: Deployed campaign
- **WHEN** a deployed campaign with real images completes
- **THEN** its Generated Images header states "links expire N h after the run" and each link returns HTTP 200

### Requirement: Default signing account
When `signing_service_account` is empty and the credentials carry no service account (local user credentials), `get_image_links` SHALL sign as `<project number>-compute@developer.gserviceaccount.com`, using the configured project number. Without a project number it SHALL return unsigned links.

#### Scenario: Local run without the setting
- **WHEN** a local campaign runs with `signing_service_account` empty, the project number set, and the user holding the token-creator binding on the default compute service account
- **THEN** `get_image_links` returns signed links with the configured lifetime

### Requirement: Unsigned links name the fix
When `get_image_links` cannot sign, including when signing is refused for lack of permission, it SHALL return unsigned links with `signed: false` and a note naming `cfoundry setup signing`, not an error, so a campaign never fails only because its links are unsigned.

#### Scenario: Permission missing
- **WHEN** a local campaign falls back to the default compute service account and the user lacks the token-creator binding on it
- **THEN** `get_image_links` returns the plain links with `signed: false` and the note, and the run continues with the "links are not signed" header

### Requirement: Local specialists image backend
`cfoundry dev up --image-backend gemini|placeholder` SHALL start the local specialists with that image backend, over `config.yaml`, so the Designer makes and the Critic reviews images of that kind for as long as they run. `cfoundry run` SHALL have no image-backend option: the Director never makes images itself, and deployed specialists always use Gemini.

#### Scenario: Placeholder local campaign
- **WHEN** `cfoundry dev up --image-backend placeholder` has started the specialists and `cfoundry run --local --local-specialists -f data/briefs/ecoflow.md` runs
- **THEN** the Designer makes placeholder images and no image model is called

#### Scenario: Backend from the settings
- **WHEN** `cfoundry dev up` runs without `--image-backend`
- **THEN** the specialists use `image_backend` from `config.yaml`, or a value set in the shell
