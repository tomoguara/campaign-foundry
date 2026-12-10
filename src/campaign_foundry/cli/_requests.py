"""Request messages for the `cfoundry agent` runners (m6-cli design D2).

Each builder produces the shape the Creative Director sends that specialist (its prompt's
STEP 1-5), so a runner exercises the same request path as a campaign. Upstream work comes
from the earlier runners' stdout, saved to files: research (Strategist), captions
(Copywriter), designer blocks (Designer), and a verdict (Critic).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from campaign_foundry.captions import TITLE

INSIGHTS_LABEL = "**Key Strategic Insights:**"
OVERALL_LABEL = "**OVERALL ASSESSMENT:**"
BLOCK_HEAD = re.compile(r"^\*\*For Caption (\d+):.*\*\*[ \t]*$", re.MULTILINE)
GCS_URI = re.compile(r"gs://[^\s)`'\"]+")
FORMAT_SIZE = re.compile(r"\((\d+)\s*x\s*(\d+)\)")


def key_insights(research: str) -> str | None:
    """The Key Strategic Insights section of the Strategist's output, or None if absent."""
    index = research.find(INSIGHTS_LABEL)
    return research[index:].strip() if index >= 0 else None


def overall_block(verdict: str) -> str:
    """The OVERALL ASSESSMENT block of a Critic verdict (the whole text when it is absent)."""
    index = verdict.find(OVERALL_LABEL)
    return verdict[index:].strip() if index >= 0 else verdict.strip()


def caption_numbers(captions: str) -> list[int]:
    return [int(m.group(1)) for m in TITLE.finditer(captions)]


@dataclass
class DesignBlock:
    caption: int
    concept: str | None
    gcs_uri: str | None
    generated: str  # the Generated: value as written
    format: str | None

    @property
    def size(self) -> tuple[int, int] | None:
        match = FORMAT_SIZE.search(self.format or "")
        return (int(match.group(1)), int(match.group(2))) if match else None


def _field(body: str, name: str) -> str | None:
    match = re.search(rf"^\s*-?\s*{re.escape(name)}:\s*(.*)$", body, re.MULTILINE)
    return match.group(1).strip() if match else None


def design_blocks(design: str) -> list[DesignBlock]:
    """The Designer's blocks, one per `**For Caption N: ...**` heading."""
    heads = list(BLOCK_HEAD.finditer(design))
    blocks = []
    for i, head in enumerate(heads):
        body = design[head.end(): heads[i + 1].start() if i + 1 < len(heads) else len(design)]
        generated = _field(body, "Generated") or ""
        uri = GCS_URI.search(generated)
        blocks.append(DesignBlock(
            caption=int(head.group(1)),
            concept=_field(body, "Concept name"),
            gcs_uri=uri.group(0) if uri else None,
            generated=generated,
            format=_field(body, "Format"),
        ))
    return blocks


def _section(label: str, text: str) -> str:
    return f"{label}\n\n{text.strip()}"


# --------------------------------------------------------------------------- #
# One builder per runner
# --------------------------------------------------------------------------- #


def strategist_request(brief: str) -> str:
    return brief.strip()


def copy_request(brief: str, research: str | None) -> str:
    """Copywriter form 1 (brief and research) or form 2 (brief alone)."""
    parts = [brief.strip()]
    if research:
        parts.append(_section("MARKET RESEARCH:", research))
    return "\n\n".join(parts) + "\n"


def design_request(brief: str, captions: str | None, research: str | None) -> str:
    """The Director's STEP 3: brief, captions, and only the Key Strategic Insights."""
    parts = [brief.strip()]
    if captions:
        parts.append(_section("INSTAGRAM CAPTIONS:", captions))
    insights = key_insights(research) if research else None
    if insights:
        parts.append(_section("KEY STRATEGIC INSIGHTS:", insights))
    return "\n\n".join(parts) + "\n"


def captions_without_image(captions: str, design: str) -> list[int]:
    """Caption numbers whose design block has no gs:// URI, or that have no block at all."""
    with_image = {block.caption for block in design_blocks(design) if block.gcs_uri}
    return [n for n in caption_numbers(captions) if n not in with_image]


def critic_request(brief: str, captions: str | None, design: str | None, research: str | None) -> str:
    """The Director's STEP 4 full review; a standalone review when captions or design is missing."""
    parts = ["Review these campaign materials.", _section("CAMPAIGN BRIEF:", brief)]
    insights = key_insights(research) if research else None
    if insights:
        parts.append(_section("KEY STRATEGIC INSIGHTS:", insights))
    if captions:
        parts.append(_section("INSTAGRAM CAPTIONS:", captions))
    if design:
        parts.append(_section("DESIGNER BLOCKS:", design))
    if captions and design:
        missing = captions_without_image(captions, design)
        parts.append(f"Captions without an image: {', '.join(map(str, missing)) if missing else 'none'}")
    return "\n\n".join(parts) + "\n"


def plain_link(gcs_uri: str) -> str:
    return "https://storage.googleapis.com/" + gcs_uri[len("gs://"):]


def pm_request(brief: str, captions: str | None, design: str | None, verdict: str | None) -> str:
    """The Director's STEP 5 request. Links are plain, unsigned: signing stays the Director's (m5 D17)."""
    parts = [_section("CAMPAIGN BRIEF:", brief)]
    if captions:
        parts.append(_section("INSTAGRAM CAPTIONS:", captions))
    blocks = [b for b in design_blocks(design) if b.gcs_uri] if design else []
    if blocks:
        concepts = "\n".join(f"- Caption {b.caption} - {b.concept or 'caption-' + str(b.caption)} - {b.format or 'unknown'}"
                             for b in blocks)
        parts.append(_section("VISUAL CONCEPTS:", concepts))
    if verdict:
        parts.append(_section("REVIEW:", overall_block(verdict)))
    if blocks:
        links = "\n".join(f"- {b.concept or 'caption-' + str(b.caption)}: {plain_link(b.gcs_uri)} - {b.gcs_uri}"
                          for b in blocks if b.gcs_uri)
        parts.append(_section("Generated Images (links are not signed):", links))
    return "\n\n".join(parts) + "\n"


def pm_sync_request(brief: str, plan: str) -> str:
    """A sync-only request: return the shown plan and write it to Notion, no re-planning."""
    return "\n\n".join([_section("CAMPAIGN BRIEF:", brief), _section("EXISTING PLAN:", plan)]) + "\n"
