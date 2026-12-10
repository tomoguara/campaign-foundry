# Spec Delta

## ADDED Requirements

### Requirement: Image link lifetime is a setting
`config.yaml` SHALL accept `image_links.expiry_hours`, mapped to `IMAGE_LINK_EXPIRY_HOURS`, and the example configuration SHALL ship it as `24` with a comment giving the allowed range 1–168.

#### Scenario: Lifetime from config.yaml
- **WHEN** `config.yaml` sets `image_links.expiry_hours: 48` and the shell does not set `IMAGE_LINK_EXPIRY_HOURS`
- **THEN** every entry point sees `IMAGE_LINK_EXPIRY_HOURS=48`

### Requirement: Text model is required
Every agent, the Critic's image review, and both deploy scripts SHALL take the text model only from `GEMINI_MODEL`, with no hardcoded fallback model. When it is unset or empty they SHALL stop with an error that names `gemini.model` in `config.yaml` and `GEMINI_MODEL`.

#### Scenario: Agent without a model
- **WHEN** any of the six agent modules is imported with `GEMINI_MODEL` unset
- **THEN** the import fails with the error naming `gemini.model`

#### Scenario: Deploy without a model
- **WHEN** a deploy script starts with `GEMINI_MODEL` unset
- **THEN** it stops before any `gcloud` or Vertex AI call with the error naming `gemini.model`

#### Scenario: Image review without a model
- **WHEN** the Critic's image review runs with `GEMINI_MODEL` unset
- **THEN** it returns an error result naming `gemini.model` and makes no model call
