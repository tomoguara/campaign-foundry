# Spec Delta

## ADDED Requirements

### Requirement: Unsigned links header
A sender whose image links are not signed SHALL use the Generated Images header `Generated Images (links are not signed):`, and the Project Manager SHALL accept it in place of the lifetime header.

#### Scenario: Unsigned header accepted
- **WHEN** a request carries `Generated Images (links are not signed):` with two image lines
- **THEN** the plan is made and no link lifetime is stated anywhere in the reply

## MODIFIED Requirements

### Requirement: Request shapes
The Project Manager SHALL accept a request with the sections `CAMPAIGN BRIEF:` (verbatim), `INSTAGRAM CAPTIONS:`, `VISUAL CONCEPTS:` (`- Caption N - <concept name> - <Format>`), `REVIEW:` (the last verdict's OVERALL ASSESSMENT block), and `Generated Images (links expire <N> h after the run):` (`- <concept name>: <https link> - <gs:// URI>`) (`<N>`: the stated link lifetime). Every section other than the brief is optional; the plan SHALL be made from what is given.

#### Scenario: Brief only
- **WHEN** a standalone request contains only a campaign brief
- **THEN** the reply is a complete plan with all four phases and no invented captions or image links

#### Scenario: Stated lifetime accepted
- **WHEN** a request's header reads `Generated Images (links expire 24 h after the run):`
- **THEN** the request is accepted and the lifetime used for the Generated Images note is 24 h

### Requirement: Generated Images on the project page
When the request carries Generated Images, the agent SHALL write the project page body once, as a `## Generated Images` heading, a note line, and one bullet per image with its concept name, its link, and its `gs://` URI. For a stated lifetime of N hours the note SHALL be `Links expire N h after the run; the gs:// URI is permanent.` and each link label `(expires N h)`; unsigned links get the note and label shown in the scenario. No unstated lifetime SHALL be written.

#### Scenario: Body written
- **WHEN** a Notion run's request lists three Generated Images under `Generated Images (links expire 24 h after the run):`
- **THEN** the project page body has the heading, the note `Links expire 24 h after the run; the gs:// URI is permanent.`, and three bullets, each with a concept name, a link labelled `(expires 24 h)`, and a `gs://` URI

#### Scenario: Unsigned links
- **WHEN** a Notion run's request lists images under `Generated Images (links are not signed):`
- **THEN** the note is `Links are not signed and may not open; the gs:// URI is permanent.` and each link is labelled `(unsigned)`

### Requirement: Director's Project Manager request
The Creative Director SHALL send the Project Manager the request shape above, built from the latest versions, pairing each link from `get_image_links` with its concept name and its `gs://` URI from the Designer's blocks, stating in the Generated Images header the lifetime `get_image_links` returned (or that the links are not signed), and SHALL include one example request in its prompt.

#### Scenario: Prompt wording
- **WHEN** the Director's prompt is read
- **THEN** STEP 5 names the five request sections and the `concept: link - gs:// URI` image line, its Generated Images header takes the lifetime from `get_image_links`, and it contains an example request
