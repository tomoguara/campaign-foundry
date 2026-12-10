# Spec Delta

## ADDED Requirements

### Requirement: Notion data source names are settings
`config.yaml` SHALL accept `notion.projects_data_source` and `notion.tasks_data_source`, mapped to `NOTION_PROJECTS_DATA_SOURCE` and `NOTION_TASKS_DATA_SOURCE`. The example configuration SHALL ship `Projects` and `Tasks`. No code SHALL supply a default for either name. The Notion token and database IDs SHALL remain secrets in `.env` only.

#### Scenario: Names from config.yaml
- **WHEN** `config.yaml` sets `notion.projects_data_source: Projects` and the shell does not set `NOTION_PROJECTS_DATA_SOURCE`
- **THEN** every entry point sees `NOTION_PROJECTS_DATA_SOURCE=Projects`

#### Scenario: Secret key in config.yaml
- **WHEN** `config.yaml` contains a `notion.token` key
- **THEN** loading fails with the unknown-key error

### Requirement: Deploy forwards the data source names
The specialist deploy SHALL pass `NOTION_PROJECTS_DATA_SOURCE` and `NOTION_TASKS_DATA_SOURCE` to the Project Manager service as plain environment variables when they are set, and SHALL NOT pass them to any other service.

#### Scenario: Names forwarded
- **WHEN** the specialist deploy runs with both names set
- **THEN** the Project Manager's deploy command sets both variables and no other service's command does

### Requirement: Notion secrets stored all or none
The specialist deploy SHALL store the Notion secrets in Secret Manager only when `NOTION_TOKEN`, `NOTION_PROJECT_DATABASE_ID`, and `NOTION_TASKS_DATABASE_ID` are all set. With one or two set, it SHALL warn, naming the missing variables, and store none. It SHALL never print a secret value.

#### Scenario: Tasks ID missing
- **WHEN** the deploy runs with the token and the projects database ID set but not the tasks database ID
- **THEN** no Notion secret is stored, the Project Manager deploys without Notion secrets, and the warning names `NOTION_TASKS_DATABASE_ID`

#### Scenario: All three set
- **WHEN** all three Notion values are set
- **THEN** the deploy stores three secrets and references all three in the Project Manager's deploy command
