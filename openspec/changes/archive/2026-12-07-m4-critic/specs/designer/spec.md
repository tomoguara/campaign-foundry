# Spec Delta

## MODIFIED Requirements

### Requirement: Image content rules
Generated images SHALL contain no words, captions, or hashtags, except the product's name on the product itself; screens and devices in the scene SHALL show no readable text. They SHALL NOT show real brand logos or competitor products, or recognisable real people, and SHALL respect anything the brief says to avoid. Every image prompt SHALL describe each device and prop in the scene as unbranded, with no logos, wordmarks, labels, or printed words.

#### Scenario: Brief with competitors in the research
- **WHEN** the request's research names competitor brands
- **THEN** no image prompt asks for a competitor's product, logo, or name (checked manually)

#### Scenario: Props described as unbranded
- **WHEN** the agent generates an image whose scene includes a laptop, headphones, or other devices or props
- **THEN** the image prompt describes them as unbranded, with no logos, wordmarks, or printed words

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
