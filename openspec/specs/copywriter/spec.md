# copywriter Specification

## Purpose

The Copywriter is the caption-writing specialist. It turns a campaign brief, and the Brand Strategist's research when present, into exactly three Instagram captions in distinct tonal registers. It takes its writing rules from the `instagram-copywriting` Skill and revises captions on the Critic's feedback without breaking the caption-to-image mapping.

## Requirements


### Requirement: Exactly three captions in the Skill format
The Copywriter SHALL return exactly three captions, numbered 1 to 3. Each caption SHALL have this structure:
- a bold title line `**Caption [N]: [Theme Title] ([Register])**`;
- the caption text, at most 2,200 characters;
- a line holding a single `.`;
- one line of 5–10 hashtags;
- one line starting `CTA:`.

The response SHALL contain nothing before the first title line or after the third `CTA:` line.

#### Scenario: Brief with research
- **WHEN** the agent receives the sample brief `data/briefs/ecoflow.md` followed by Brand Strategist research
- **THEN** the response contains exactly three title lines, `**Caption 1:`, `**Caption 2:`, and `**Caption 3:`, in that order
- **AND** each caption has 5–10 hashtags and exactly one `CTA:` line
- **AND** the response starts with `**Caption 1:` and ends with the third caption's `CTA:` line

#### Scenario: Caption length
- **WHEN** any caption is returned
- **THEN** its caption text is at most 2,200 characters

### Requirement: Hook and call to action
Each caption SHALL open with a hook that is complete within its first line, before the roughly 125-character fold. It SHALL NOT use generic openers ("Are you ready?", "Introducing...", "We are excited to..."). Its one call to action SHALL be specific and SHALL appear on the `CTA:` line; the caption body SHALL NOT add a second, different call to action.

#### Scenario: Hook before the fold
- **WHEN** a caption is returned
- **THEN** its first line is a complete hook of at most about 125 characters
- **AND** it does not start with a generic opener

### Requirement: Three distinct registers chosen per brief
The three captions SHALL each use a different register from the Skill's five: inspirational, educational, community, urgency/FOMO, story-driven. The Copywriter SHALL choose the three to fit the brief's goal and the research, and SHALL name each caption's register in parentheses at the end of its title line.

#### Scenario: Registers visible and distinct
- **WHEN** three captions are returned
- **THEN** each title line ends with a register name in parentheses
- **AND** the three register names are different and each is one of the five

### Requirement: Builds on the research
When the request contains market research, the Copywriter SHALL use it as its creative foundation: each caption SHALL build on a specific audience insight, trend, competitor gap, or strategic angle from that research, wherever the research appears in the request or conversation.

#### Scenario: Strategist then Copywriter
- **WHEN** the Brand Strategist's research for a brief and the brief itself are given to the Copywriter
- **THEN** each caption reflects at least one specific point from the research (checked manually)

### Requirement: Works without research
When the request contains no research, the Copywriter SHALL write the three captions from the brief alone, with no note about the missing research. It SHALL NOT invent research findings, statistics, or competitor claims.

#### Scenario: Copy-only request
- **WHEN** the agent receives "Write 3 Instagram captions for the EcoFlow Smart Water Bottle."
- **THEN** it returns three captions in the required format
- **AND** it states no statistics or competitor claims that the request did not contain

### Requirement: Revision keeps the caption-to-image mapping
A request marked `REVISION (round N of 2)` contains the current version and the Critic's feedback. For such a request, the Copywriter SHALL:
- address every point of the feedback;
- keep the caption numbers and their order;
- keep each caption's title (and so its theme and register) unless the feedback asks for a different theme, angle, or tone for that caption;
- keep the three registers different;
- return all three captions in the normal format, without change notes.

#### Scenario: Revision without a retitle request
- **WHEN** the feedback asks for stronger hooks and a more specific CTA but no new theme or tone
- **THEN** the three title lines are identical to the current version's, in the same order
- **AND** the caption text addresses the feedback

#### Scenario: Revision asking for a new angle
- **WHEN** the feedback asks for a different angle for caption 2 only
- **THEN** captions 1 and 3 keep their titles, and caption 2 keeps its number and position
- **AND** caption 2 may have a new title and register, and the three registers remain different
- **AND** all three captions are returned

### Requirement: Rules come from the Skill
The Copywriter SHALL load the `instagram-copywriting` Skill before writing, and the Skill SHALL be its only tool. Caption formulas, platform rules, hashtag strategy, and voice examples SHALL live in the Skill's files, not in the agent's instruction. The instruction SHALL state only the contract essentials: exactly three captions, different registers, and loading the Skill.

#### Scenario: Skill load in the trace
- **WHEN** the agent handles a caption request in the ADK dev UI
- **THEN** the event trace shows the Skill being loaded and its reference files being read before the captions are returned

#### Scenario: Toolset wiring
- **WHEN** the agent module is imported
- **THEN** the agent's only tool is a skill toolset holding the skill named `instagram-copywriting`

### Requirement: Skill states the three-caption contract
The `instagram-copywriting` Skill SHALL ask for exactly three captions, never a range, SHALL give the rule for choosing three different registers, and SHALL show the title format with the register in parentheses.

#### Scenario: K3 fixed
- **WHEN** `SKILL.md` is read
- **THEN** it says "exactly 3" and does not contain "3-5"

#### Scenario: Title format matches
- **WHEN** `SKILL.md`'s output format is read
- **THEN** its title line is `**Caption [N]: [Theme Title] ([Register])**`

### Requirement: Skill points to its inputs and resources
The Skill SHALL tell the model to use the research given in the request, or to write from the brief when there is none, and SHALL tell it to load both reference files (`caption-formulas.md`, `platform-guide.md`) and the brand-voice examples. Its platform guide SHALL NOT date its algorithm-signals heading.

#### Scenario: Resources named
- **WHEN** `SKILL.md` is read
- **THEN** it names `references/caption-formulas.md`, `references/platform-guide.md`, and `assets/brand-voice-examples.md` as files to load
- **AND** it does not refer to "the conversation history"

#### Scenario: Undated signals
- **WHEN** `references/platform-guide.md` is read
- **THEN** its algorithm-signals heading contains no year

### Requirement: Captions only
The Copywriter SHALL write captions only and SHALL NOT add research, image ideas, posting schedules, or remarks addressed to other agents. It SHALL write in English.

#### Scenario: Non-English brief
- **WHEN** the brief is written in another language
- **THEN** the captions are written in English

### Requirement: Agent identity, model, and local port
The agent SHALL be named `copywriter` and SHALL describe itself as "Expert social media copywriter for creating engaging captions and copy" in its agent card. It SHALL use the model named by `GEMINI_MODEL` and keep the specialist retry policy (3 attempts, exponential base 2, 5 s initial delay, retry on 429/500/503/504, 120 s timeout), with no temperature or output-token limit of its own. Run locally without `PORT`, it SHALL listen on 8082.

#### Scenario: Agent card on the default port
- **WHEN** the agent runs as a local A2A service with `HOST=127.0.0.1` and no `PORT`
- **THEN** it listens on port 8082
- **AND** its card shows the name `copywriter` and the description above
