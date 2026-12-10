"""Copywriter caption contract checker (spec copywriter; m4-critic design D7).

Shared by the tests, the `cfoundry agent` CLI, and later milestones. It cannot run
inside the deployed agents, which do not ship the `campaign_foundry` package.
"""

from __future__ import annotations

import re

__all__ = ["REGISTERS", "TITLE", "HASHTAG", "check_captions"]


REGISTERS = ("Inspirational", "Educational", "Community", "Urgency", "Story")
TITLE = re.compile(r"^\*\*Caption (\d+): (.+) \(([A-Za-z/ -]+)\)\*\*[ \t]*$", re.MULTILINE)
HASHTAG = re.compile(r"(?<!\w)#\w+")


def check_captions(text: str) -> list[str]:
    """Check a Copywriter reply against the three-caption contract.

    Returns the list of problems found; an empty list means the text meets the contract.
    """
    problems: list[str] = []
    text = text.strip()
    titles = list(TITLE.finditer(text))
    if len(titles) != 3:
        # Report the count and keep checking the captions that are there (m4-critic D7),
        # so a short set still shows its per-caption problems.
        problems.append(f"expected 3 caption titles, found {len(titles)}")
    if not titles:
        return problems
    if titles[0].start() != 0:
        problems.append(f"text before the first caption: {text[: titles[0].start()].strip()[:60]!r}")
    numbers = [int(m.group(1)) for m in titles]
    expected = list(range(1, len(titles) + 1))
    if numbers != expected:
        problems.append(f"captions numbered {numbers}, expected {expected}")
    registers = [m.group(3).strip() for m in titles]
    unknown = [r for r in registers if r not in REGISTERS]
    if unknown:
        problems.append(f"unknown register(s) {unknown}; expected one of {list(REGISTERS)}")
    if len(set(registers)) != len(registers):
        problems.append(f"registers not distinct: {registers}")

    for i, match in enumerate(titles):
        n = match.group(1)
        end = titles[i + 1].start() if i + 1 < len(titles) else len(text)
        lines = [line.rstrip() for line in text[match.end() : end].strip("\n").splitlines()]
        while lines and not lines[-1].strip():
            lines.pop()
        dot = [j for j, line in enumerate(lines) if line.strip() == "."]
        if len(dot) != 1:
            problems.append(f"caption {n}: expected one '.' line, found {len(dot)}")
            continue
        body = "\n".join(lines[: dot[0]]).strip()
        if not body:
            problems.append(f"caption {n}: empty caption text")
        if len(body) > 2200:
            problems.append(f"caption {n}: caption text is {len(body)} characters (max 2,200)")
        tail = lines[dot[0] + 1 :]
        cta = [j for j, line in enumerate(tail) if line.strip().startswith("CTA:")]
        if len(cta) != 1:
            problems.append(f"caption {n}: expected one 'CTA:' line, found {len(cta)}")
            # Still count the hashtags (m4-critic D7), outside any CTA line.
            tags = HASHTAG.findall(" ".join(line for line in tail if not line.strip().startswith("CTA:")))
        else:
            if cta[0] != len(tail) - 1:
                problems.append(f"caption {n}: text after the CTA line: {tail[-1].strip()[:60]!r}")
            if not tail[cta[0]].strip()[len("CTA:") :].strip():
                problems.append(f"caption {n}: empty CTA")
            tags = HASHTAG.findall(" ".join(tail[: cta[0]]))
        if not 5 <= len(tags) <= 10:
            problems.append(f"caption {n}: {len(tags)} hashtags (expected 5-10)")
    return problems
