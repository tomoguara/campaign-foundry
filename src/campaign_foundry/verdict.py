"""Critic verdict parser (m4-critic design D18; spec critic "Verdict parser").

The Critic's reply has a fixed format (project context §3.2) that the Director's
revision loop reads. This module parses it and rejects drift, for the tests, the
`cfoundry agent critic` command, and later milestones. The Director itself keeps
reading the verdict through its prompt.

    verdict = parse_verdict(text)          # raises VerdictFormatError on drift
    verdict.visuals.status                 # "APPROVED" | "NEEDS_REVISION" | "NOT_REVIEWED"
    caption_numbers(verdict.visuals.issues)  # {2}
    rule_problems(verdict)                 # [] when the D5 aggregation rules hold
"""

from __future__ import annotations

import re
from dataclasses import dataclass

__all__ = [
    "Review",
    "Verdict",
    "VerdictFormatError",
    "caption_numbers",
    "parse_verdict",
    "rule_problems",
    "split_points",
]

APPROVED, NEEDS_REVISION, NOT_REVIEWED = "APPROVED", "NEEDS_REVISION", "NOT_REVIEWED"

SECTIONS = (
    ("posts", "**POSTS REVIEW:**", ("Score", "Status", "What Works", "Issues", "Suggestions")),
    ("visuals", "**VISUALS REVIEW:**", ("Score", "Status", "What Works", "Issues", "Suggestions")),
    ("overall", "**OVERALL ASSESSMENT:**", ("All Approved", "Priority Revisions", "Overall Score")),
)
STATUSES = {"posts": (APPROVED, NEEDS_REVISION), "visuals": (APPROVED, NEEDS_REVISION, NOT_REVIEWED)}
SCORE = re.compile(r"^(\d{1,2})\s*/\s*10$")
POINT_START = re.compile(r";\s+(?=(?:Caption \d+|All captions):)")
CAPTION = re.compile(r"\bCaption (\d+):")
EMPTY = {"", "none", "none.", "n/a"}


class VerdictFormatError(ValueError):
    """The text is not a verdict in the fixed format; the message names the field."""


@dataclass(frozen=True)
class Review:
    score: int | None  # None only for VISUALS "N/A"
    status: str
    what_works: str
    issues: tuple[str, ...]
    suggestions: tuple[str, ...]


@dataclass(frozen=True)
class Verdict:
    posts: Review
    visuals: Review
    all_approved: bool
    priority_revisions: tuple[str, ...]
    overall_score: int


def split_points(value: str) -> tuple[str, ...]:
    """Split a field into its points: "; " before each `Caption N:` / `All captions:`."""
    value = " ".join(value.split())
    if value.lower() in EMPTY:
        return ()
    return tuple(p.strip() for p in POINT_START.split(value) if p.strip())


def caption_numbers(points) -> set[int]:
    """The caption numbers a list of points names."""
    return {int(n) for point in points for n in CAPTION.findall(point)}


def _score(section: str, value: str, allow_na: bool) -> int | None:
    if allow_na and value == "N/A":
        return None
    match = SCORE.match(value)
    if not match or not 1 <= int(match.group(1)) <= 10:
        allowed = "X/10 (1-10) or N/A" if allow_na else "X/10 (1-10)"
        raise VerdictFormatError(f"{section} Score: {value!r} is not {allowed}")
    return int(match.group(1))


def _fields(section: str, lines: list[str], names: tuple[str, ...]) -> dict[str, str]:
    """Read `- Name: value` lines in order; other lines continue the previous value."""
    values: dict[str, str] = {}
    current = None
    for line in lines:
        match = re.match(r"^- ([A-Za-z ]+):\s*(.*)$", line.strip())
        if match and match.group(1) in names:
            current = match.group(1)
            if current in values:
                raise VerdictFormatError(f"{section}: field {current!r} appears twice")
            values[current] = match.group(2).strip()
        elif not line.strip():
            continue
        elif current is None:
            raise VerdictFormatError(f"{section}: unexpected text {line.strip()[:60]!r}")
        else:
            values[current] += " " + line.strip()
    missing = [n for n in names if n not in values]
    if missing:
        raise VerdictFormatError(f"{section}: missing field(s) {missing}")
    if list(values) != list(names):
        raise VerdictFormatError(f"{section}: fields out of order {list(values)}")
    return values


def parse_verdict(text: str) -> Verdict:
    """Parse a Critic verdict; raise VerdictFormatError naming the first drift found."""
    text = text.strip()
    positions = []
    for key, heading, _ in SECTIONS:
        count = text.count(heading)
        if count != 1:
            raise VerdictFormatError(f"section {heading} found {count} times, expected once")
        positions.append(text.index(heading))
    if positions != sorted(positions):
        raise VerdictFormatError("sections out of order")
    if positions[0] != 0:
        raise VerdictFormatError(f"text before **POSTS REVIEW:**: {text[: positions[0]].strip()[:60]!r}")

    parsed: dict[str, dict[str, str]] = {}
    for i, (key, heading, names) in enumerate(SECTIONS):
        end = positions[i + 1] if i + 1 < len(SECTIONS) else len(text)
        body = text[positions[i] + len(heading) : end]
        parsed[key] = _fields(heading.strip("*:"), body.splitlines(), names)

    reviews = {}
    for key in ("posts", "visuals"):
        f, name = parsed[key], key.upper()
        status = f["Status"]
        if status not in STATUSES[key]:
            raise VerdictFormatError(f"{name} Status: {status!r} is not one of {list(STATUSES[key])}")
        reviews[key] = Review(
            score=_score(name, f["Score"], allow_na=key == "visuals"),
            status=status,
            what_works=f["What Works"],
            issues=split_points(f["Issues"]),
            suggestions=split_points(f["Suggestions"]),
        )

    overall = parsed["overall"]
    if overall["All Approved"] not in ("YES", "NO"):
        raise VerdictFormatError(f"OVERALL All Approved: {overall['All Approved']!r} is not YES or NO")
    return Verdict(
        posts=reviews["posts"],
        visuals=reviews["visuals"],
        all_approved=overall["All Approved"] == "YES",
        priority_revisions=split_points(overall["Priority Revisions"]),
        overall_score=_score("OVERALL Overall", overall["Overall Score"], allow_na=False),
    )


def rule_problems(verdict: Verdict) -> list[str]:
    """Check the aggregation rules (design D5) on a parsed verdict; [] when they hold."""
    problems = []
    posts, visuals = verdict.posts, verdict.visuals
    approved = posts.status == APPROVED and visuals.status in (APPROVED, NOT_REVIEWED)
    if verdict.all_approved != approved:
        problems.append(f"All Approved is {'YES' if verdict.all_approved else 'NO'}, "
                        f"but POSTS is {posts.status} and VISUALS is {visuals.status}")
    expected = posts.score if visuals.score is None else min(posts.score, visuals.score)
    if verdict.overall_score != expected:
        problems.append(f"Overall Score is {verdict.overall_score}/10, expected {expected}/10")
    if (posts.score >= 7) != (posts.status == APPROVED):  # a hard-check failure caps POSTS at 6
        problems.append(f"POSTS score {posts.score}/10 does not match status {posts.status}")
    # VISUALS may be NEEDS_REVISION at 7+ (a missing image or a failed review, D4), never
    # APPROVED below 7 or without a score.
    if visuals.status == APPROVED and (visuals.score is None or visuals.score < 7):
        problems.append(f"VISUALS is APPROVED with score {visuals.score}")
    if visuals.status == NOT_REVIEWED and visuals.score is not None:
        problems.append("VISUALS is NOT_REVIEWED but has a score")
    if not verdict.all_approved and not verdict.priority_revisions:
        problems.append("All Approved is NO but Priority Revisions is empty")
    return problems
