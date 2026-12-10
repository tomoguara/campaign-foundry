## ADDED Requirements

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
