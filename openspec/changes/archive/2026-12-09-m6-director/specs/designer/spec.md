# Spec Delta

## MODIFIED Requirements

### Requirement: Model configuration and local port
The Designer SHALL use the configured text model for its own reasoning and the configured image model for images, with no text model name hardcoded: when `GEMINI_MODEL` is unset it SHALL fail to start with an error naming `gemini.model`. When started directly without `PORT`, it SHALL listen on port 8083.

#### Scenario: Local start without PORT
- **WHEN** the Designer is started with `HOST=127.0.0.1` and no `PORT`
- **THEN** it listens on port 8083 and serves its agent card there

#### Scenario: No text model
- **WHEN** the Designer module is imported with `GEMINI_MODEL` unset
- **THEN** the import fails with an error naming `gemini.model` in `config.yaml`

### Requirement: Image content rules
Generated images SHALL contain no words, captions, or hashtags, except the product's name on the product itself; screens and devices in the scene SHALL show no readable text. The only logo, brand name, or wordmark allowed in an image SHALL be the product's own name on the product. Images SHALL NOT show competitor products or recognisable real people, and SHALL respect anything the brief says to avoid. Image prompts SHALL describe every other device and prop by its plain look.

#### Scenario: Brief with competitors in the research
- **WHEN** the request's research names competitor brands
- **THEN** no image prompt asks for a competitor's product, logo, or name (checked manually)

#### Scenario: Props described as unbranded
- **WHEN** the agent generates an image whose scene includes headphones or other devices or props
- **THEN** the image prompt describes each by its plain look, and names no logo, brand, or emblem other than the product's own name

## ADDED Requirements

### Requirement: No electronic devices in the scene
Image prompts SHALL show no electronic devices (laptops, screens, phones, tablets, headphones, earbuds, smartwatches, fitness trackers), not even in the background, because the image model draws real brand logos and app icons on them even when the prompt says not to; work, focus, or training SHALL be shown with non-electronic props. Image prompts SHALL never contain the words "logo", "brand", or "emblem".

#### Scenario: Busy-professional brief
- **WHEN** the brief's audience works at a desk
- **THEN** the image prompts show the desk with non-electronic props (for example a paper notebook and a mug), name no electronic device, and contain no "logo"
