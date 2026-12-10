"""Project Manager plan checker (m5-project-manager design D4, D5; spec project-manager).

The Project Manager's reply has a fixed five-section format. This module parses it and
reports every rule it breaks, for the tests, the planned `cfoundry agent pm` command,
and later milestones. Nothing in the running system depends on it.

    plan = parse_plan(text)                       # never raises; format problems are kept
    plan_problems(text, brief=brief, today=today) # [] when the plan meets every rule
    plan_problems(text, existing=shown_plan)      # sync-only: dates kept, sections unchanged
    review_approved(request)                      # True / False / None from a request's REVIEW
"""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

__all__ = [
    "OWNERS",
    "PHASES",
    "REVIEW_TASK",
    "SECTIONS",
    "STATUSES",
    "Plan",
    "parse_plan",
    "plan_problems",
    "review_approved",
]

SECTIONS = (
    "**Project Timeline:**",
    "**Task List:**",
    "**Budget Breakdown:**",
    "**Milestones:**",
    "**Notion Status:**",
)
PHASES = ("Strategy", "Creation", "Review", "Launch")
OWNERS = (
    "Brand Strategist",
    "Copywriter",
    "Designer",
    "Critic",
    "Project Manager",
    "Creative Director",
    "Marketer",
)
STATUSES = ("Not started", "In progress", "Done")
TASK_HEADER = ("Task", "Owner", "Deadline", "Status")
REVIEW_TASK = "Resolve open review issues"
MIN_TASKS, MAX_TASKS = 8, 12
MIN_MILESTONES, MAX_MILESTONES = 3, 5
DEFAULT_LAUNCH_DAYS = 14
ASSUMPTION = "- Assumption: no timeline in the brief; launch set to 14 days from today"
NOT_SPECIFIED = "Not specified in the brief"

ISO = r"\d{4}-\d{2}-\d{2}"
PHASE_LINE = re.compile(rf"^- (\w+): ({ISO}) to ({ISO}) - (\S.*)$")
BUDGET_LINE = re.compile(r"^- ([^:]+?): (.+)$")
MILESTONE_LINE = re.compile(rf"^- ({ISO}): (\S.*)$")
AMOUNT = re.compile(r"^(?P<sym>[^\d\s.,-]*)\s*(?P<num>\d[\d,]*(?:\.\d{1,2})?)\s*(?P<code>[A-Z]{3})?$")
NOTION_FORMS = (
    re.compile(r"^Notion not configured - text timeline only$"),
    re.compile(r"^Project created: \S+; \d+ of \d+ tasks created$"),
    re.compile(r"^Notion sync failed: .+; the text plan above is complete$"),
)
BRIEF_BUDGET = re.compile(r"^\s*-?\s*Budget:\s*(.+)$", re.M | re.I)
BRIEF_TIMELINE = re.compile(r"^\s*-?\s*Timeline:\s*(.+)$", re.M | re.I)
LAUNCH_IN = re.compile(r"\bin\s+(\d+)\s+(day|week)s?\b", re.I)
ALL_APPROVED = re.compile(r"^- All Approved:\s*(YES|NO)\s*$", re.M)


@dataclass(frozen=True)
class Phase:
    name: str
    start: dt.date
    end: dt.date
    scope: str


@dataclass(frozen=True)
class Task:
    task: str
    owner: str
    deadline: dt.date | None
    status: str


@dataclass(frozen=True)
class Money:
    currency: str
    amount: Decimal


@dataclass
class Plan:
    sections: dict[str, str] = field(default_factory=dict)  # heading -> body text
    phases: list[Phase] = field(default_factory=list)
    assumption: bool = False
    tasks: list[Task] = field(default_factory=list)
    budget: list[tuple[str, Money]] = field(default_factory=list)
    total: Money | None = None
    budget_not_specified: bool = False
    milestones: list[tuple[dt.date, str]] = field(default_factory=list)
    notion_status: str = ""
    format_problems: list[str] = field(default_factory=list)

    @property
    def launch(self) -> dt.date | None:
        return self.phases[-1].end if len(self.phases) == len(PHASES) else None


def _date(value: str) -> dt.date | None:
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        return None


def _money(value: str) -> Money | None:
    match = AMOUNT.match(value.strip())
    if not match or (match["sym"] and match["code"]):
        return None
    currency = match["sym"] or match["code"] or ""
    try:
        return Money(currency, Decimal(match["num"].replace(",", "")))
    except InvalidOperation:
        return None


def _lines(body: str) -> list[str]:
    return [line.strip() for line in body.splitlines() if line.strip()]


def _split_sections(text: str, plan: Plan) -> None:
    positions = []
    for heading in SECTIONS:
        found = [m.start() for m in re.finditer(rf"^{re.escape(heading)}", text, re.M)]
        if not found:
            plan.format_problems.append(f"{heading} section is missing")
        elif len(found) > 1:
            plan.format_problems.append(f"{heading} section appears {len(found)} times")
        else:
            positions.append((found[0], heading))
    if [h for _, h in sorted(positions)] != [h for _, h in positions]:
        plan.format_problems.append("sections are out of order: " + ", ".join(h for _, h in sorted(positions)))
    positions.sort()
    if positions and text[: positions[0][0]].strip():
        plan.format_problems.append(f"text before {positions[0][1]}")
    for i, (start, heading) in enumerate(positions):
        end = positions[i + 1][0] if i + 1 < len(positions) else len(text)
        plan.sections[heading] = text[start + len(heading) : end]


def _parse_timeline(plan: Plan) -> None:
    for line in _lines(plan.sections.get(SECTIONS[0], "")):
        if line == ASSUMPTION:
            plan.assumption = True
            continue
        match = PHASE_LINE.match(line)
        start, end = (_date(match[2]), _date(match[3])) if match else (None, None)
        if not match or start is None or end is None:
            plan.format_problems.append(f"Project Timeline: unexpected line {line!r}")
            continue
        plan.phases.append(Phase(match[1], start, end, match[4]))


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _parse_tasks(plan: Plan) -> None:
    lines = _lines(plan.sections.get(SECTIONS[1], ""))
    if not lines or tuple(_cells(lines[0])) != TASK_HEADER:
        plan.format_problems.append("Task List: the table header must be `Task | Owner | Deadline | Status`")
        return
    for line in lines[1:]:
        cells = _cells(line)
        if not line.startswith("|") or len(cells) != len(TASK_HEADER):
            plan.format_problems.append(f"Task List: unexpected line {line!r}")
        elif all(set(cell) <= set("-: ") for cell in cells):
            continue  # the separator row
        else:
            plan.tasks.append(Task(cells[0], cells[1], _date(cells[2]), cells[3]))


def _parse_budget(plan: Plan) -> None:
    lines = _lines(plan.sections.get(SECTIONS[2], ""))
    if lines == [NOT_SPECIFIED]:
        plan.budget_not_specified = True
        return
    for line in lines:
        match = BUDGET_LINE.match(line)
        money = _money(match[2]) if match else None
        if money is None:
            plan.format_problems.append(f"Budget Breakdown: unexpected line {line!r}")
        elif match[1] == "Total":
            plan.total = money
        else:
            plan.budget.append((match[1], money))
    if lines and plan.total is None:
        plan.format_problems.append("Budget Breakdown: the `- Total:` line is missing")
    elif lines and not lines[-1].startswith("- Total:"):
        plan.format_problems.append("Budget Breakdown: `- Total:` must be the last line")


def _parse_milestones(plan: Plan) -> None:
    for line in _lines(plan.sections.get(SECTIONS[3], "")):
        match = MILESTONE_LINE.match(line)
        date = _date(match[1]) if match else None
        if date is None:
            plan.format_problems.append(f"Milestones: unexpected line {line!r}")
        else:
            plan.milestones.append((date, match[2]))


def _parse_notion(plan: Plan) -> None:
    lines = _lines(plan.sections.get(SECTIONS[4], ""))
    if len(lines) != 1:
        plan.format_problems.append(f"Notion Status: expected one line, found {len(lines)}")
    plan.notion_status = lines[0] if lines else ""


def parse_plan(text: str) -> Plan:
    """Parse a plan. Never raises: what cannot be parsed is kept in ``format_problems``."""
    plan = Plan()
    _split_sections(text, plan)
    _parse_timeline(plan)
    _parse_tasks(plan)
    _parse_budget(plan)
    _parse_milestones(plan)
    _parse_notion(plan)
    return plan


def review_approved(request: str) -> bool | None:
    """`All Approved:` from a request's REVIEW section: True, False, or None when absent."""
    match = ALL_APPROVED.search(request)
    return None if match is None else match[1] == "YES"


def _brief_launch(brief: str, today: dt.date) -> dt.date | None | str:
    """The launch date the brief asks for; "none" when it has no timeline; None if unclear."""
    timeline = BRIEF_TIMELINE.search(brief)
    if timeline is None:
        return "none"
    match = LAUNCH_IN.search(timeline[1])
    if match is None:
        return None
    days = int(match[1]) * (7 if match[2].lower() == "week" else 1)
    return today + dt.timedelta(days=days)


def _brief_budget(brief: str) -> Money | None | str:
    budget = BRIEF_BUDGET.search(brief)
    if budget is None:
        return "none"
    first = re.match(r"\s*([^\d\s]*\s*\d[\d,]*(?:\.\d{1,2})?(?:\s*[A-Z]{3}\b)?)", budget[1])
    return _money(first[1]) if first else None


def _timeline_problems(plan: Plan, today: dt.date | None) -> list[str]:
    problems = []
    names = [p.name for p in plan.phases]
    if names != list(PHASES):
        problems.append(f"Project Timeline: phases must be {', '.join(PHASES)} in that order, found {', '.join(names) or 'none'}")
        return problems
    for before, phase in zip([None, *plan.phases], plan.phases):
        if phase.end < phase.start:
            problems.append(f"Project Timeline: {phase.name} ends before it starts")
        if before and phase.start < before.end:
            problems.append(f"Project Timeline: {phase.name} starts before {before.name} ends")
    if today and plan.phases[0].start != today:
        problems.append(f"Project Timeline: Strategy starts {plan.phases[0].start}, not today ({today})")
    return problems


def _launch_problems(plan: Plan, brief: str, today: dt.date) -> list[str]:
    wanted = _brief_launch(brief, today)
    launch = plan.launch
    if wanted == "none":
        problems = [] if plan.assumption else ["Project Timeline: the no-timeline assumption line is missing"]
        expected = today + dt.timedelta(days=DEFAULT_LAUNCH_DAYS)
        if launch != expected:
            problems.append(f"Project Timeline: launch {launch} is not {DEFAULT_LAUNCH_DAYS} days from today ({expected})")
        return problems
    problems = ["Project Timeline: the assumption line is for briefs without a timeline"] if plan.assumption else []
    if wanted is not None and launch != wanted:
        problems.append(f"Project Timeline: launch {launch} does not match the brief's timeline ({wanted})")
    return problems


def _task_problems(plan: Plan, approved: bool | None) -> list[str]:
    problems = []
    if not MIN_TASKS <= len(plan.tasks) <= MAX_TASKS:
        problems.append(f"Task List: {len(plan.tasks)} tasks, expected {MIN_TASKS}-{MAX_TASKS}")
    phases = plan.phases if [p.name for p in plan.phases] == list(PHASES) else []
    for task in plan.tasks:
        if not task.task:
            problems.append("Task List: a row has no task name")
        if task.owner not in OWNERS:
            problems.append(f"Task List: {task.task!r} has unknown owner {task.owner!r}")
        if task.status not in STATUSES:
            problems.append(f"Task List: {task.task!r} has unknown status {task.status!r}")
        if task.deadline is None:
            problems.append(f"Task List: {task.task!r} has no ISO deadline")
            continue
        if phases and not any(p.start <= task.deadline <= p.end for p in phases):
            problems.append(f"Task List: {task.task!r} deadline {task.deadline} is inside no phase")
        if plan.launch and task.deadline > plan.launch:
            problems.append(f"Task List: {task.task!r} deadline {task.deadline} is after launch ({plan.launch})")
    if approved is False:
        review = next((p for p in phases if p.name == "Review"), None)
        rows = [t for t in plan.tasks if t.task == REVIEW_TASK]
        ok = any(
            t.owner == "Creative Director"
            and t.status == "Not started"
            and t.deadline is not None
            and (review is None or review.start <= t.deadline <= review.end)
            for t in rows
        )
        if not ok:
            problems.append(
                f"Task List: unapproved work needs `{REVIEW_TASK} | Creative Director | <date in Review> | Not started`"
            )
    return problems


def _budget_problems(plan: Plan, brief: str | None) -> list[str]:
    problems = []
    wanted = _brief_budget(brief) if brief is not None else None
    if plan.budget_not_specified:
        if brief is not None and wanted != "none":
            problems.append("Budget Breakdown: the brief has a budget, but the plan says it is not specified")
        return problems
    if brief is not None and wanted == "none":
        problems.append(f"Budget Breakdown: the brief has no budget; the section must be `{NOT_SPECIFIED}`")
    if plan.total is None:
        return problems
    currencies = {money.currency for _, money in plan.budget} | {plan.total.currency}
    if len(currencies) > 1:
        problems.append(f"Budget Breakdown: mixed currencies {sorted(currencies)}")
    if not plan.budget:
        problems.append("Budget Breakdown: no categories")
    total = sum((money.amount for _, money in plan.budget), Decimal(0))
    if plan.budget and total != plan.total.amount:
        problems.append(f"Budget Breakdown: categories sum to {total}, but Total is {plan.total.amount}")
    if isinstance(wanted, Money) and (wanted.currency, wanted.amount) != (plan.total.currency, plan.total.amount):
        problems.append(
            f"Budget Breakdown: Total {plan.total.currency}{plan.total.amount} is not the brief's "
            f"{wanted.currency}{wanted.amount}"
        )
    return problems


def _milestone_problems(plan: Plan) -> list[str]:
    problems = []
    if not MIN_MILESTONES <= len(plan.milestones) <= MAX_MILESTONES:
        problems.append(f"Milestones: {len(plan.milestones)} milestones, expected {MIN_MILESTONES}-{MAX_MILESTONES}")
    ends = {p.end for p in plan.phases}
    for date, text in plan.milestones:
        if ends and date not in ends:
            problems.append(f"Milestones: {date} ({text}) is not on a phase end date")
    return problems


def _sync_problems(plan: Plan, existing: str) -> list[str]:
    shown = parse_plan(existing)
    problems = []
    for heading in SECTIONS[:-1]:
        if _lines(plan.sections.get(heading, "")) != _lines(shown.sections.get(heading, "")):
            problems.append(f"{heading} changed in a sync-only reply")
    return problems


def plan_problems(
    text: str,
    *,
    brief: str | None = None,
    today: dt.date | None = None,
    existing: str | None = None,
    approved: bool | None = None,
) -> list[str]:
    """Every rule the plan breaks, each naming its section and item; [] when it meets them all.

    ``brief`` enables the launch-period and budget checks, ``today`` the start-date check,
    ``approved=False`` the review-row check, and ``existing`` sync-only mode (design D5):
    the checks against today and the brief's launch period are skipped and every section
    but Notion Status must match the shown plan.
    """
    plan = parse_plan(text)
    sync = existing is not None
    problems = list(plan.format_problems)
    problems += _timeline_problems(plan, None if sync else today)
    if brief is not None and today is not None and not sync and plan.launch:
        problems += _launch_problems(plan, brief, today)
    problems += _task_problems(plan, approved)
    problems += _budget_problems(plan, brief)
    problems += _milestone_problems(plan)
    if plan.notion_status and not any(form.match(plan.notion_status) for form in NOTION_FORMS):
        problems.append(f"Notion Status: {plan.notion_status!r} is not one of the three forms")
    if sync:
        problems += _sync_problems(plan, existing)
    return problems
