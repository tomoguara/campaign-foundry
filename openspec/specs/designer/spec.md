# designer Specification

## Purpose

The Designer is the image-making specialist. It turns a campaign brief and the Copywriter's captions into one generated Instagram image per caption, stores each image in Cloud Storage, and returns a `gs://` URI that the Director, the Critic, and the Project Manager use, while revisions keep the caption-to-image mapping.

## Requirements

### Requirement: One image block per caption
For a request with captions, the Designer SHALL return exactly one block per caption, in caption order, and generate exactly one image for each. Each block SHALL be headed `**For Caption [N]: "[Title]"**`, where `[Title]` is the caption's full title as written, register included. The response SHALL contain nothing before the first block or after the last one, and SHALL be in English.

#### Scenario: Brief with three captions
- **WHEN** the agent receives the sample brief `data/briefs/ecoflow.md` followed by three captions in the Copywriter format
- **THEN** the response contains exactly three blocks headed `**For Caption 1:`, `**For Caption 2:`, and `**For Caption 3:`, in that order
- **AND** each heading repeats its caption's full title, including the register in parentheses
- **AND** the response starts with `**For Caption 1:`

### Requirement: Block lines
Each block SHALL contain, in this order: a `Concept:` line with a visual theme name, then the lines `- Concept name:`, `- Prompt:`, `- Generated:`, `- Style:`, `- Colors:`, `- Mood:`, and `- Format:`. The `Generated:` line SHALL hold the image's `gs://` URI, or `ERROR - <message>` when the image could not be made.

#### Scenario: Successful block
- **WHEN** an image is generated for caption 2
- **THEN** its block has every listed line in order
- **AND** its `Generated:` line holds a URI starting with `gs://<images bucket>/campaign-images/`

### Requirement: Concept name is the caption's join key
Each image's concept name SHALL have the form `caption-<N>-<slug>`, where `<N>` is the caption number and `<slug>` is a short lowercase slug of its theme (letters, digits, and hyphens only). The block's `Concept name:` line SHALL show exactly the concept name the image was stored under.

#### Scenario: Concept name from the caption number
- **WHEN** an image is generated for caption 2, titled "Built for Your 3pm Slump (Educational)"
- **THEN** its concept name starts with `caption-2-` and contains only lowercase letters, digits, and hyphens
- **AND** the `Concept name:` line equals the name used in the image's storage path

#### Scenario: Unsafe name supplied
- **WHEN** the image tool receives a concept name containing spaces, slashes, or punctuation
- **THEN** it stores the image under a slugified name made only of lowercase letters, digits, and hyphens
- **AND** it returns the slug it used as the concept name

### Requirement: Format line states the real image
The `Format:` line SHALL state the aspect ratio, the orientation, and the pixel size of the stored image, in the form `<ratio> <orientation> (<width>x<height>)`, for example `4:5 portrait (928x1152)`. The size SHALL be the size of the generated file, not an Instagram display size.

#### Scenario: Portrait image
- **WHEN** a 4:5 image is generated and the model returns a 928×1152 image
- **THEN** the block's `Format:` line reads `4:5 portrait (928x1152)`

### Requirement: Default aspect ratio
The Designer SHALL generate 4:5 portrait images unless the brief's `Image format` line asks for 1:1 square. In a revision, a regenerated image SHALL keep its current aspect ratio unless the feedback asks for a different one.

#### Scenario: Brief without an image format
- **WHEN** the brief has no `Image format` line
- **THEN** every image is generated as 4:5 portrait

#### Scenario: Brief asks for square
- **WHEN** the brief contains `- Image format: 1:1`
- **THEN** every image is generated as 1:1 square

### Requirement: Only square and portrait ratios
The image tool SHALL accept only the aspect ratios `1:1` and `4:5`. For any other value it SHALL make no model call and SHALL return an error result naming the two allowed values. The requested ratio SHALL be given to the image model both in the prompt text ("square 1:1" or "portrait 4:5") and as the model's aspect-ratio setting.

#### Scenario: Square and portrait differ
- **WHEN** the tool is called once with `1:1` and once with `4:5` for the same prompt
- **THEN** the first image's width equals its height
- **AND** the second image's width-to-height ratio is about 0.8

#### Scenario: Unsupported ratio
- **WHEN** the tool is called with `16:9`
- **THEN** it returns an error result stating that the aspect ratio must be `1:1` or `4:5`
- **AND** no image is generated

### Requirement: Image content rules
Generated images SHALL contain no words, captions, or hashtags, except the product's name on the product itself; screens and devices in the scene SHALL show no readable text. The only logo, brand name, or wordmark allowed in an image SHALL be the product's own name on the product. Images SHALL NOT show competitor products or recognisable real people, and SHALL respect anything the brief says to avoid. Image prompts SHALL describe every other device and prop by its plain look.

#### Scenario: Brief with competitors in the research
- **WHEN** the request's research names competitor brands
- **THEN** no image prompt asks for a competitor's product, logo, or name (checked manually)

#### Scenario: Props described as unbranded
- **WHEN** the agent generates an image whose scene includes headphones or other devices or props
- **THEN** the image prompt describes each by its plain look, and names no logo, brand, or emblem other than the product's own name

### Requirement: Same product, name visible, in every image
Every image prompt that shows the product SHALL use the same product description, word for word, and that description SHALL ask for the product's name printed clearly and legibly on it in a plain sans-serif font, written as the brief writes it, and SHALL end with a separate sentence that spells the name letter by letter. In a revision, regenerated prompts SHALL reuse the description from the current prompts.

#### Scenario: Same product in every image
- **WHEN** the agent generates three images for a campaign
- **THEN** every image prompt contains the product's name and the same product description
- **AND** the product looks the same and its name is readable in every image (checked manually)

#### Scenario: Name spelled out
- **WHEN** the agent writes the product description for "EcoFlow"
- **THEN** the description contains the name "EcoFlow" in a plain sans-serif font
- **AND** it ends with a separate sentence spelling the name exactly as "E-c-o-F-l-o-w"
- **AND** the spelled-out form never replaces the name itself
- **AND** every image prompt that shows the product contains both the name and the spelling sentence

### Requirement: Standalone image request
For a request with no captions, the Designer SHALL create one concept and image for each image asked for, or one when no number is given, in the same block format.

#### Scenario: Single image request
- **WHEN** the agent receives "Design one Instagram image for the EcoFlow Smart Water Bottle."
- **THEN** it returns one block with a `gs://` URI on its `Generated:` line

### Requirement: Revision keeps approved images
A request marked `REVISION (round N of 2)` contains the captions, the current blocks, the Critic's feedback, and sometimes a `RETITLED CAPTIONS` list. The Designer SHALL regenerate the image for every caption the feedback names and every retitled caption (using its new title). It SHALL repeat every other block unchanged, including its URI, and return one block per caption in order, without change notes.

#### Scenario: Feedback on one caption
- **WHEN** the feedback asks for a brighter image for caption 2 and names no other caption
- **THEN** caption 2's block has a new `gs://` URI
- **AND** the blocks for captions 1 and 3 are identical to the current version

#### Scenario: Retitled caption with approved visuals
- **WHEN** the feedback is "None: visuals approved" and `RETITLED CAPTIONS` lists caption 3 with a new title
- **THEN** only caption 3 gets a new image, and its heading shows the new title

### Requirement: General visual feedback regenerates all images
In a revision, when the feedback asks for visual changes without naming any caption, the Designer SHALL regenerate the images for all captions.

#### Scenario: Feedback names no caption
- **WHEN** the feedback says "all images feel like generic stock photos" and names no caption
- **THEN** every block has a new `gs://` URI

### Requirement: Failed images do not stop the others
When an image cannot be made, the Designer SHALL write `Generated: ERROR - <message>` for that caption and continue with the remaining captions. When the model refuses an image, the Designer SHALL rewrite that caption's prompt at most once and try again before reporting the error.

#### Scenario: Storage failure
- **WHEN** the images bucket does not exist
- **THEN** every block shows `Generated: ERROR - ` followed by a message naming the bucket problem
- **AND** the agent returns a complete response instead of failing

#### Scenario: Refused image
- **WHEN** the image model returns no image for caption 1 because of a safety block
- **THEN** the Designer makes at most one more image call for caption 1, with a rewritten prompt
- **AND** if that also fails, caption 1's block shows `Generated: ERROR - ` with the reason

### Requirement: Images stored in Cloud Storage, never returned as bytes
Each generated image SHALL be uploaded to the configured images bucket under `campaign-images/<concept name>-<8 hex characters>.<png|jpg>`, or `campaign-images/ph-<concept name>-<8 hex characters>.png` for a placeholder image, with the image's content type. The tool result and the agent's response SHALL reference the image only by its `gs://` URI, and SHALL NOT contain image bytes or encoded image data.

#### Scenario: Object written
- **WHEN** an image is generated for `caption-1-morning-reset`
- **THEN** an object named like `campaign-images/caption-1-morning-reset-3fa9c1d2.png` exists in the images bucket with content type `image/png`
- **AND** the tool result contains its `gs://` URI and no bytes or base64 data

#### Scenario: Concept recoverable from the object name
- **WHEN** the Director's image-link tool reads that object's name
- **THEN** it recovers the concept name `caption-1-morning-reset`

#### Scenario: Placeholder name marked
- **WHEN** the Director's image-link tool reads the name of a placeholder object for `caption-1-morning-reset`
- **THEN** it shows the label `ph-caption-1-morning-reset`

### Requirement: Stored image metadata
Each stored image SHALL carry object metadata naming the image model, the aspect ratio, the concept name, and the first 500 characters of the image prompt.

#### Scenario: Metadata present
- **WHEN** an image is stored
- **THEN** its object metadata contains the model name, the aspect ratio, the concept name, and a prompt of at most 500 characters

### Requirement: Image tool result
On success the image tool SHALL return `status` `success`, the `gs://` URI, the concept name it used, the aspect ratio, the MIME type, and the width and height of the stored image. On failure it SHALL return `status` `error` and an error message.

#### Scenario: Success result
- **WHEN** a 1:1 image is generated
- **THEN** the result has `status`, `gcs_uri`, `concept_name`, `aspect_ratio`, `mime_type`, `width`, and `height`, with `width` equal to `height`

### Requirement: Missing image explained
When the image model returns no image, the tool SHALL return an error that states why, using the finish reason, the prompt block reason, or the start of the model's text reply, whichever is available. It SHALL NOT retry the same prompt itself.

#### Scenario: Safety block
- **WHEN** the model ends with a safety finish reason and no image
- **THEN** the error message names that finish reason

#### Scenario: Prompt blocked before generation
- **WHEN** the model returns no candidates and a prompt block reason
- **THEN** the error message names the block reason

### Requirement: Recovery hints for common failures
Tool errors SHALL tell the user what to fix: an unset or missing bucket names the bucket setting; a denied upload names the object-creator role; an unknown model names the image-model and location settings; a rejected aspect-ratio setting says the model may not support it; exhausted quota says to retry later and keeps the text `429`.

#### Scenario: Missing bucket
- **WHEN** the configured bucket does not exist
- **THEN** the error message names the bucket and says to create it or fix the bucket setting

#### Scenario: Quota exhausted
- **WHEN** the image model still answers 429 after all retries
- **THEN** the error message contains `429` and says the image quota is exhausted

### Requirement: Transient failures retried
Image-model calls SHALL be retried with exponential backoff on HTTP 429, 500, 503, and 504: 5 attempts, base 2, 30 seconds initial delay, with a 180-second timeout per attempt.

#### Scenario: Temporary quota error
- **WHEN** the image model answers 429 once and then succeeds
- **THEN** the tool returns a success result

### Requirement: Images in one turn generated concurrently
When the agent requests several images in one step, the tool SHALL generate them concurrently, and SHALL NOT block the service's other requests while waiting for the model or the upload.

#### Scenario: Three images requested together
- **WHEN** three image calls are made in one model turn and each takes about 9 seconds
- **THEN** all three complete in well under the sum of their durations

### Requirement: Inline preview only outside the A2A service
When run under the ADK developer UI or an in-process runner, the tool SHALL also save each image as an artifact so it can be previewed. When the agent runs as its A2A service, it SHALL NOT keep image artifacts.

#### Scenario: Developer UI
- **WHEN** the Designer runs in `adk web` and generates an image
- **THEN** the image is shown inline in the UI

#### Scenario: A2A service
- **WHEN** the Designer runs as its A2A service and generates an image
- **THEN** no artifact copy of the image is kept in the service

### Requirement: Deployed request timeout
The deployed Designer service SHALL allow each request up to 600 seconds, matching how long the Creative Director waits for a specialist. The other specialist services keep 300 seconds.

#### Scenario: Deploy command
- **WHEN** the specialist deploy builds the Designer's deploy command
- **THEN** the command sets a 600-second request timeout
- **AND** the other four specialists' commands set 300 seconds

### Requirement: Image backend setting
The image tool SHALL choose its backend from the `IMAGE_BACKEND` setting: `gemini` (the default when unset) generates images with the configured image model, and `placeholder` generates placeholder images for development. For any other value it SHALL make no model call and no upload, and SHALL return an error result naming the two allowed values.

#### Scenario: Setting unset
- **WHEN** `IMAGE_BACKEND` is not set and the tool is called
- **THEN** the image is generated by the configured image model

#### Scenario: Unknown backend
- **WHEN** `IMAGE_BACKEND` is `watercolor`
- **THEN** the tool returns an error result stating that the backend must be `gemini` or `placeholder`
- **AND** no model call or upload is made

### Requirement: Placeholder images for development
With `IMAGE_BACKEND` set to `placeholder`, the image tool SHALL make no image-model call. It SHALL create a solid-colour PNG of 1024×1024 for `1:1` or 928×1152 for `4:5`, with a different colour for each stored image, and SHALL store it under a name starting with `ph-` and return its result exactly as for a generated image, with the metadata model `placeholder` and the concept name without the `ph-` prefix.

#### Scenario: Placeholder portrait image
- **WHEN** `IMAGE_BACKEND` is `placeholder` and the tool is called with `4:5` for `caption-1-morning-reset`
- **THEN** no image-model call is made
- **AND** a PNG object named like `campaign-images/ph-caption-1-morning-reset-3fa9c1d2.png` exists in the images bucket, 928×1152, with metadata model `placeholder`
- **AND** the result has `status` `success`, `concept_name` `caption-1-morning-reset`, `width` 928, and `height` 1152

#### Scenario: Generated image not marked
- **WHEN** `IMAGE_BACKEND` is `gemini`
- **THEN** the stored object's name does not start with `ph-`

### Requirement: Deployed Designer always uses the image model
The specialist deploy SHALL NOT pass the `IMAGE_BACKEND` setting to any deployed service, so a deployed Designer always generates images with the image model.

#### Scenario: Placeholder set while deploying
- **WHEN** the deploy builds its commands with `IMAGE_BACKEND=placeholder` in the environment
- **THEN** no command's environment variables contain `IMAGE_BACKEND`

### Requirement: Design only
The Designer SHALL design visuals only. It SHALL NOT rewrite the captions, add research, or plan schedules.

#### Scenario: Weak caption supplied
- **WHEN** the captions it receives contain a typo
- **THEN** the response contains only image blocks and does not propose caption changes

### Requirement: Model configuration and local port
The Designer SHALL use the configured text model for its own reasoning and the configured image model for images, with no text model name hardcoded: when `GEMINI_MODEL` is unset it SHALL fail to start with an error naming `gemini.model`. When started directly without `PORT`, it SHALL listen on port 8083.

#### Scenario: Local start without PORT
- **WHEN** the Designer is started with `HOST=127.0.0.1` and no `PORT`
- **THEN** it listens on port 8083 and serves its agent card there

#### Scenario: No text model
- **WHEN** the Designer module is imported with `GEMINI_MODEL` unset
- **THEN** the import fails with an error naming `gemini.model` in `config.yaml`

### Requirement: No electronic devices in the scene
Image prompts SHALL show no electronic devices (laptops, screens, phones, tablets, headphones, earbuds, smartwatches, fitness trackers), not even in the background, because the image model draws real brand logos and app icons on them even when the prompt says not to; work, focus, or training SHALL be shown with non-electronic props. Image prompts SHALL never contain the words "logo", "brand", or "emblem".

#### Scenario: Busy-professional brief
- **WHEN** the brief's audience works at a desk
- **THEN** the image prompts show the desk with non-electronic props (for example a paper notebook and a mug), name no electronic device, and contain no "logo"
