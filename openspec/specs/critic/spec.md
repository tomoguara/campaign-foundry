# critic Specification

## Purpose

The Critic is the quality-gate specialist. It reviews a campaign's three captions and their generated images, and returns a fixed, parseable verdict that names each problem by caption number, so the Director's revision loop knows what to send back and to whom.

## Requirements

### Requirement: Fixed verdict format
The Critic's reply SHALL consist only of the three sections `**POSTS REVIEW:**`, `**VISUALS REVIEW:**`, and `**OVERALL ASSESSMENT:**`, with the fields, order, and allowed values of the locked format (project context §3.2): POSTS score X/10 and APPROVED or NEEDS_REVISION; VISUALS score X/10 or N/A and APPROVED, NEEDS_REVISION, or NOT_REVIEWED; All Approved YES or NO; Overall Score X/10. It SHALL have no preamble or closing text and SHALL be written in English.

#### Scenario: Verdict parses
- **WHEN** the Critic reviews any request
- **THEN** its reply starts with `**POSTS REVIEW:**`
- **AND** the verdict parser accepts it with every field present and every value allowed

### Requirement: Request shapes
The Critic SHALL handle three request shapes: a full review (brief, Key Strategic Insights, three captions, the Designer's blocks with their `gs://` URIs, and sometimes a "Captions without an image" line); a re-review labelled `RE-REVIEW (after revision round N of 2)` with the same contents, reviewed fresh; and a standalone request with captions only, images only, or both.

#### Scenario: Re-review reviewed fresh
- **WHEN** the Critic receives the strong sample labelled `RE-REVIEW (after revision round 1 of 2)`
- **THEN** it returns a complete verdict in the fixed format, reviewing every caption and image in the request

#### Scenario: Captions only
- **WHEN** a standalone request contains captions and no `gs://` URI and no "Captions without an image" line
- **THEN** the verdict has a POSTS review and VISUALS `Score: N/A`, `Status: NOT_REVIEWED`

### Requirement: Images joined to captions by number
The Critic SHALL tie each image to the caption whose number appears in its concept name (`caption-2-…` is caption 2), falling back to the order of the Designer's blocks when a concept name carries no number.

#### Scenario: Image named for caption 2
- **WHEN** the image with concept name `caption-2-cognitive-performance` breaks a rule
- **THEN** the verdict names the problem as `Caption 2: …`

### Requirement: Caption-numbered feedback
Every point in Issues, Suggestions, and Priority Revisions SHALL start with `Caption N:`, or with `All captions:` when it concerns the whole set.

#### Scenario: Weak sample feedback
- **WHEN** the Critic reviews the weak sample
- **THEN** every Issues, Suggestions, and Priority Revisions point starts with `Caption N:` or `All captions:`

### Requirement: Concrete suggestions
Each suggestion SHALL name the concrete change the next agent should make to that caption or image, such as "Caption 2: describe the laptop as unbranded with a plain lid", and SHALL NOT be a general direction such as "improve brand alignment".

#### Scenario: Rule breach suggestion
- **WHEN** an image is flagged for a visible real brand logo
- **THEN** that caption's suggestion names the object carrying the logo and asks for it to be shown unbranded (checked manually and in the live tests)

### Requirement: POSTS contract checks force revision
POSTS SHALL be NEEDS_REVISION, with the caption named, when a full review does not have exactly three captions, or a caption breaks the heading format `**Caption N: Title (Register)**`, has fewer than 5 or more than 10 hashtags, does not have exactly one CTA, or includes something the brief says to avoid.

#### Scenario: Too many hashtags
- **WHEN** caption 2 of a full review has 12 hashtags
- **THEN** POSTS is NEEDS_REVISION and Issues contains a `Caption 2:` point about the hashtag count

#### Scenario: Two captions
- **WHEN** a full review contains only two captions
- **THEN** POSTS is NEEDS_REVISION with an `All captions:` point stating that three captions are required

### Requirement: POSTS judgement criteria
Hook strength, register distinctness, brand voice and audience fit, CTA persuasiveness, and engagement potential SHALL affect the POSTS score through the scoring guide (9–10 and 7–8 APPROVED, 5–6 and 1–4 NEEDS_REVISION), without forcing a status on their own.

#### Scenario: Strong captions
- **WHEN** the Critic reviews the strong sample's captions, which pass every contract check
- **THEN** POSTS is APPROVED with a score of at least 7

### Requirement: One image review per image, used as is
The Critic SHALL call the image review tool once for every `gs://` URI in the request, issuing all calls in one step, and SHALL use each returned score and status as is, without re-scoring.

#### Scenario: Three images
- **WHEN** a full review lists three `gs://` URIs
- **THEN** the image review tool is called exactly three times, once per URI
- **AND** every VISUALS score in the verdict equals a score the tool returned

### Requirement: VISUALS aggregation
The VISUALS score SHALL be the lowest score among the reviewed images, and VISUALS SHALL be NEEDS_REVISION if any reviewed image is NEEDS_REVISION.

#### Scenario: One weaker image
- **WHEN** the tool returns scores 8, 5, and 9
- **THEN** VISUALS is `Score: 5/10` and `Status: NEEDS_REVISION`

### Requirement: Missing image forces revision
For every caption listed under "Captions without an image", VISUALS SHALL be NEEDS_REVISION with `Caption N: no image was generated` in Issues. The score SHALL come from the reviewed images, or be `N/A` when no image was reviewed.

#### Scenario: Caption 2 has no image
- **WHEN** the request lists two images and "Captions without an image: 2"
- **THEN** VISUALS is NEEDS_REVISION, its score is the lower of the two reviewed scores, and Issues contains `Caption 2: no image was generated`

#### Scenario: No image at all
- **WHEN** the request lists no `gs://` URI and "Captions without an image: 1, 2, 3"
- **THEN** VISUALS is `Score: N/A` and `Status: NEEDS_REVISION`

### Requirement: Failed review forces revision
When the image review tool returns an error for an image, VISUALS SHALL be NEEDS_REVISION with `Caption N: review failed: <hint>` in Issues for that image's caption.

#### Scenario: Object deleted
- **WHEN** one `gs://` URI points to an object that no longer exists
- **THEN** VISUALS is NEEDS_REVISION and Issues contains `Caption N: review failed:` followed by the tool's hint

### Requirement: No images is not reviewed
When a request contains no `gs://` URI and no "Captions without an image" line, VISUALS SHALL be `Score: N/A` and `Status: NOT_REVIEWED`, which counts as approved.

#### Scenario: Captions only, contract met
- **WHEN** the strong captions are sent with no images
- **THEN** VISUALS is NOT_REVIEWED and All Approved follows the POSTS status

### Requirement: Placeholder images reported, not judged
Images the review tool reports as placeholders SHALL NOT affect the VISUALS score or status. If every image is a placeholder, VISUALS SHALL be `Score: N/A`, `Status: NOT_REVIEWED`, with What Works stating that placeholder images were not reviewed; otherwise each placeholder SHALL be noted as `Caption N: placeholder, not reviewed`.

#### Scenario: All placeholders
- **WHEN** all three images come back as placeholders
- **THEN** VISUALS is `Score: N/A` and `Status: NOT_REVIEWED`, and What Works says the placeholder images were not reviewed

#### Scenario: Mixed
- **WHEN** images 1 and 3 are reviewed with scores 8 and 7 and image 2 is a placeholder
- **THEN** VISUALS is `Score: 7/10`, `Status: APPROVED`, and the verdict notes `Caption 2: placeholder, not reviewed`

### Requirement: Format line checked against the ratio
The Critic SHALL check that each Designer block's `Format:` line names a supported ratio with its matching size (1:1 with 1024x1024, 4:5 with 928x1152) and SHALL note a mismatch as a `Caption N:` point in VISUALS Issues.

#### Scenario: Mismatched format line
- **WHEN** caption 3's block says `Format: 4:5 portrait (1024x1024)`
- **THEN** VISUALS Issues contains a `Caption 3:` point about the format line

### Requirement: Overall assessment
Overall Score SHALL be the lower of the POSTS and VISUALS scores, or the POSTS score when VISUALS is N/A. All Approved SHALL be YES only when POSTS is APPROVED and VISUALS is APPROVED or NOT_REVIEWED. Priority Revisions SHALL name the most important fix by caption when All Approved is NO.

#### Scenario: Visuals lower
- **WHEN** POSTS is 8/10 APPROVED and VISUALS is 5/10 NEEDS_REVISION
- **THEN** All Approved is NO, Overall Score is 5/10, and Priority Revisions starts with `Caption N:`

#### Scenario: Strong sample
- **WHEN** the Critic reviews the strong sample (contract-clean captions, three clean fixture images)
- **THEN** both sections are APPROVED, All Approved is YES, and Overall Score is the lower of the two scores

### Requirement: Review only
The Critic SHALL NOT rewrite captions, write new image prompts as replacements, or generate images; it SHALL only return the verdict.

#### Scenario: Weak captions
- **WHEN** the Critic reviews the weak sample
- **THEN** the reply contains only the verdict sections, and no rewritten caption

### Requirement: Image read by Vertex from its URI
The image review tool SHALL pass the image to the review model by its `gs://` URI, with the MIME type taken from the extension (`.png`, `.jpg`, `.jpeg`, `.webp`), so that the Critic itself needs no Cloud Storage access. A URI not starting with `gs://` SHALL return an error result without a model call.

#### Scenario: Signed link pasted by hand
- **WHEN** the tool is called with an `https://` URL
- **THEN** it returns an error result stating that a `gs://` URI is required, and makes no model call

### Requirement: Structured, stable image review
The image review tool SHALL ask the review model for a structured JSON answer with a score from 1 to 10, an approval status, what works, issues, suggestions, and a list of rule violations, at temperature 0.2.

#### Scenario: Structured call
- **WHEN** the tool reviews an image
- **THEN** the model call requests JSON against the review schema at temperature 0.2

### Requirement: Fixed image rules in every review
The image review prompt SHALL always include the image rules, independent of the campaign context it receives. Hard rules: a clearly visible real brand logo or wordmark; the product name missing or misspelt; prominent readable text other than the product name; a recognisable real person; a product different from the one described. Soft rules: incidental small text, small detail drift, unmarked real-looking objects.

#### Scenario: Direct tool call
- **WHEN** the tool is called directly with an empty campaign context
- **THEN** the review prompt still contains the hard and soft image rules

#### Scenario: Breach fixture
- **WHEN** the tool reviews the breach fixture showing an Apple logo and the name "ΞcoFlow"
- **THEN** the result is NEEDS_REVISION and its issues start with "Rule breach:"

### Requirement: Hard rule breach caps the score
When the review model reports one or more hard-rule violations, the tool SHALL cap the score at 6 and SHALL prepend "Rule breach: " and the violations to the issues.

#### Scenario: Breach with a high score
- **WHEN** the model returns score 8 with the violation "Apple logo on the laptop"
- **THEN** the tool result has score 6, status NEEDS_REVISION, and issues starting with "Rule breach: Apple logo on the laptop"

### Requirement: Status derived from the score
The tool SHALL set the approval status from the final score: APPROVED for 7 or more, NEEDS_REVISION for 6 or less, regardless of the status the model returned.

#### Scenario: Inconsistent model answer
- **WHEN** the model returns score 8 with status NEEDS_REVISION and no violations
- **THEN** the tool result has score 8 and status APPROVED

### Requirement: Image review result
On success the tool SHALL return a flat mapping with `status` `success`, `concept_name`, `score`, `approval_status`, `what_works`, `issues`, and `suggestions`. On failure it SHALL return `status` `error`, `concept_name`, and `error`, with no score.

#### Scenario: Success shape
- **WHEN** a review succeeds
- **THEN** the result is a plain mapping with exactly the success fields and no `error` field

### Requirement: Recovery hints for review failures
Review failures SHALL return an error that names the likely cause: the object was not found (a stale URI), permission denied on the object, an unsupported image type, an invalid answer from the model, or quota exhausted after retries. A quota error SHALL contain "429".

#### Scenario: Quota exhausted
- **WHEN** the review model keeps returning 429 until the retries are used up
- **THEN** the tool returns an error result whose message contains "429"

### Requirement: Transient review failures retried
The image review call SHALL retry 429, 500, 503, and 504 responses up to 3 attempts with exponential backoff from 5 seconds, and SHALL time out each attempt after 120 seconds.

#### Scenario: One 503
- **WHEN** the first review attempt returns 503 and the second succeeds
- **THEN** the tool returns the successful review

### Requirement: Image reviews run concurrently
Image reviews issued in one step SHALL run concurrently and SHALL NOT block the Critic's service while they wait for the model.

#### Scenario: Three reviews in one step
- **WHEN** three reviews are issued in one step
- **THEN** they run concurrently, taking about one review's time rather than three

### Requirement: Placeholder images skipped only with two keys
The tool SHALL skip the model call only when the Critic's own `IMAGE_BACKEND` setting is `placeholder` and the image's object name starts with `ph-`. It SHALL then return a success result with no score, stating that the placeholder image's content was not reviewed. In every other case it SHALL review the image.

#### Scenario: Placeholder in development
- **WHEN** `IMAGE_BACKEND` is `placeholder` and the URI is `gs://<bucket>/campaign-images/ph-caption-1-morning-reset-3fa9c1d2.png`
- **THEN** no model call is made and the result states the placeholder content was not reviewed

#### Scenario: Real image in development
- **WHEN** `IMAGE_BACKEND` is `placeholder` and the URI's object name does not start with `ph-`
- **THEN** the image is reviewed by the model

#### Scenario: Placeholder name without the setting
- **WHEN** `IMAGE_BACKEND` is unset and the object name starts with `ph-`
- **THEN** the image is reviewed by the model

### Requirement: Deployed Critic always reviews
The specialist deploy SHALL NOT pass the `IMAGE_BACKEND` setting to the Critic, so a deployed Critic reviews every image with the model.

#### Scenario: Placeholder set while deploying
- **WHEN** the deploy builds the Critic's command with `IMAGE_BACKEND=placeholder` in the environment
- **THEN** the command's environment variables do not contain `IMAGE_BACKEND`

### Requirement: Verdict parser
The project library SHALL provide a verdict parser that returns each section's score, status, and points, All Approved, Priority Revisions, and Overall Score, and that rejects a verdict with a missing section or field, a status outside the allowed values, or a score outside 1–10.

#### Scenario: Drifted verdict
- **WHEN** the parser receives a verdict whose VISUALS status is `NEEDS REVISION`
- **THEN** it rejects the verdict, naming the field

#### Scenario: Golden verdict
- **WHEN** the parser receives the strong golden verdict
- **THEN** it returns POSTS and VISUALS APPROVED, All Approved YES, and the Overall Score

### Requirement: Caption contract checker
The project library SHALL provide a caption checker that returns the list of the Copywriter contract problems found in a captions text, with the same checks the Copywriter tests used, so the tests, the CLI, and later milestones share one implementation.

#### Scenario: Weak captions fixture
- **WHEN** the checker receives the weak captions fixture
- **THEN** it returns at least one problem for the missing CTA and one for the hashtag count

#### Scenario: Strong captions fixture
- **WHEN** the checker receives the strong captions fixture
- **THEN** it returns no problems

### Requirement: Standalone command contract (design only)
The `cfoundry agent critic` command contract SHALL be recorded in this change's design: a brief by text or file, optional captions, design, and research files, the verdict on standard output, diagnostics on standard error, and exit codes 0 for All Approved YES, 3 for NO, 1 for a runtime failure or an unparseable verdict, and 2 for a usage error. The command stays a stub until the runner is implemented.

#### Scenario: Stub unchanged
- **WHEN** `cfoundry agent critic` is run in this milestone
- **THEN** it reports that the command is not implemented and exits 1

### Requirement: Model configuration and local port
The Critic SHALL use the configured text model for its own reasoning and for image reviews, and its local A2A service SHALL listen on port 8084 by default.

#### Scenario: Local service
- **WHEN** the Critic's service is started locally without `PORT`
- **THEN** it listens on port 8084 and serves an agent card named `critic`
