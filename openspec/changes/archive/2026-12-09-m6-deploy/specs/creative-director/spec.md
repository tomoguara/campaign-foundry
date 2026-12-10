## ADDED Requirements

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
