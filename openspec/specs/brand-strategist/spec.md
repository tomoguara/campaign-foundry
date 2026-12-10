# brand-strategist Specification

## Purpose

The Brand Strategist is the research-only specialist that turns a campaign brief or a research request into a structured, current-year market research brief, which the Creative Director passes to the Copywriter and shows in the final campaign.

## Requirements

### Requirement: Four labelled research sections
The Brand Strategist SHALL return exactly four sections, in this order, each introduced by its bold label: `**Audience Insights:**`, `**Competitive Analysis:**`, `**Trending Topics:**`, `**Key Strategic Insights:**`. It SHALL NOT add other sections or a sources section.

#### Scenario: Full brief
- **WHEN** the agent receives the sample brief `data/briefs/ecoflow.md`
- **THEN** the response contains the four labels exactly once each, in the stated order
- **AND** no other section heading appears

#### Scenario: Labels are stable
- **WHEN** the label strings are read from the agent module
- **THEN** they equal the four labels above, character for character

### Requirement: Research coverage and length
Competitive Analysis SHALL name 2–3 competitor brands in the product category, one bullet per brand, with each brand's positioning and Instagram activity. Trending Topics SHALL list 3–5 trends, each with why it matters now. Key Strategic Insights SHALL give actionable angles stated as insights, not copy. The instruction SHALL set a target of about 3–6 bullets per section and about 300–500 words in total.

#### Scenario: Competitor and trend counts
- **WHEN** the agent answers a brief that names a product category
- **THEN** Competitive Analysis names between two and three brands
- **AND** Trending Topics lists between three and five topics

### Requirement: Current-year search
The Brand Strategist SHALL use web search to ground its research, SHALL run at least three searches per request (audience, competitors, trends), and SHALL include the current year in every search query. Today's date SHALL be stated in its instruction.

#### Scenario: Year in every query
- **WHEN** the agent handles any research request
- **THEN** every search query visible in the event trace contains the current year
- **AND** at least three searches are made

### Requirement: Grounded claims
The Brand Strategist SHALL base its points on search results and SHALL state plainly when results do not cover something, rather than inventing brands, figures, or trends.

#### Scenario: Thin search results
- **WHEN** searches return little about a niche product's audience
- **THEN** Audience Insights says the information is limited instead of inventing statistics

### Requirement: Works without the brief template
The Brand Strategist SHALL accept both a full brief and a bare research request, SHALL research whatever the request names, and SHALL NOT ask for missing brief fields.

#### Scenario: Bare research request
- **WHEN** the agent receives "Research the market for reusable water bottles."
- **THEN** it returns the four sections
- **AND** it does not ask for audience, goal, tone, or other brief fields

### Requirement: Research only
The Brand Strategist SHALL NOT write captions, copy, slogans, hashtags, or designs. Only when a request directly asks it to write them SHALL it decline in one line naming the Creative Director, then return the four sections if a product or category is named. A campaign brief is research input, not such a request. The decline is the only text allowed before the first section.

#### Scenario: Full campaign brief
- **WHEN** the agent receives a brief that opens with "Create a complete Instagram campaign for:"
- **THEN** the response starts with `**Audience Insights:**`
- **AND** it contains no decline line

#### Scenario: Asked for a caption about a named product
- **WHEN** the agent receives "Write an Instagram caption for EcoFlow."
- **THEN** the response starts with a one-line decline that names the Creative Director
- **AND** the four research sections about EcoFlow follow
- **AND** the response contains no caption and no hashtags

#### Scenario: Asked for copy with nothing to research
- **WHEN** the agent receives "Write me a catchy slogan."
- **THEN** the response is the one-line decline only

### Requirement: Output language and framing
The Brand Strategist SHALL write in English and SHALL NOT address or name downstream agents other than the Creative Director.

#### Scenario: Non-English brief
- **WHEN** the brief is written in another language
- **THEN** the research is returned in English

### Requirement: Agent identity and tools
The agent SHALL be named `brand_strategist`, SHALL describe itself as "Market research and competitive insights" in its agent card, and SHALL have web search as its only tool.

#### Scenario: Agent card
- **WHEN** the agent runs as a local A2A service and its card is fetched
- **THEN** the card shows the name `brand_strategist` and the description "Market research and competitive insights"

### Requirement: Model and retry configuration
The agent SHALL use the model named by `GEMINI_MODEL`, SHALL keep the specialist retry policy (3 attempts, exponential base 2, 5 s initial delay, retry on 429/500/503/504, 120 s timeout), and SHALL NOT set its own temperature or output-token limit.

#### Scenario: Model from settings
- **WHEN** `config.yaml` sets `gemini.model` and no `GEMINI_MODEL` is set in the shell
- **THEN** the agent uses the model from `config.yaml`

### Requirement: Runs once per campaign
The Brand Strategist SHALL NOT be a target of the revision loop. Its research is produced once per campaign and reused.

#### Scenario: Revision round
- **WHEN** the Critic returns NEEDS_REVISION for posts or visuals
- **THEN** the revision is routed to the Copywriter or Designer, never to the Brand Strategist
