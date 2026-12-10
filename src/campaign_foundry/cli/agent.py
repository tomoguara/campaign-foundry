"""`cfoundry agent <name>`: run one specialist in this process (m6-cli design D1-D3, D10).

Each runner builds the request the Creative Director would send (`_requests`), runs the
agent with an in-process `InMemoryRunner` (no service to start), prints the final reply on
stdout unadorned, and checks it with the agent's own checker: problems are warnings on
stderr, except where the contract makes them the exit code (`design`, `critic`, `pm`).
Upstream work comes from the earlier runners' stdout saved to files, so runs chain:
strategist -> copy -> design -> critic -> pm.
"""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
from types import ModuleType
from typing import Annotated, Any

import typer

from campaign_foundry.captions import check_captions
from campaign_foundry.cli import _requests
from campaign_foundry.cli._common import IMAGE_BACKEND_ENV, ImageBackend
from campaign_foundry.cli._runner import (
    BriefFileOption,
    BriefOption,
    TurnResult,
    VerboseOption,
    agent_turn,
    import_agent_module,
    read_brief,
    read_input_file,
    run_guarded,
)
from campaign_foundry.plan import plan_problems, review_approved
from campaign_foundry.verdict import VerdictFormatError, parse_verdict

app = typer.Typer(help="Run a single agent in this process to check its output.", no_args_is_help=True)

INTERRUPTED = "interrupted: nothing keeps running (the agent ran in this process)"
NOTION_KEYS = (
    "NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID",
    "NOTION_PROJECTS_DATA_SOURCE", "NOTION_TASKS_DATA_SOURCE",
)
NOT_APPROVED_EXIT = 3


def _path_option(flag: str, short: str, help_text: str) -> Any:
    return typer.Option(flag, short, dir_okay=False, help=help_text)


ResearchOption = Annotated[Path | None, _path_option("--research", "-r", "Strategist output (its stdout, saved).")]
CaptionsOption = Annotated[Path | None, _path_option("--captions", "-c", "Copywriter output (its stdout, saved).")]
DesignOption = Annotated[Path | None, _path_option("--design", "-d", "Designer output (its stdout, saved).")]
ImageBackendOption = Annotated[
    ImageBackend | None,
    typer.Option("--image-backend", help="Image backend for this run only (over image_backend in config.yaml)."),
]


# --------------------------------------------------------------------------- #
# Shared steps
# --------------------------------------------------------------------------- #


def load_agent(package: str) -> ModuleType:
    """Import agents/<package>/agent.py; a configuration problem is a usage error (exit 2)."""
    try:
        return import_agent_module(f"{package}.agent")
    except Exception as exc:  # e.g. no gemini.model, an invalid setting read at import
        message = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        typer.echo(f"error: {message}", err=True)
        raise typer.Exit(2) from None


def run_agent(module: ModuleType, package: str, message: str, verbose: bool, with_artifacts: bool = False) -> TurnResult:
    """One turn with module.root_agent; exits 1 (error) or 130 (Ctrl-C) on failure."""
    code, result = run_guarded(
        lambda: agent_turn(module.root_agent, message, app_name=f"cfoundry-{package}", verbose=verbose,
                           with_artifacts=with_artifacts),
        INTERRUPTED,
    )
    if code != 0:
        raise typer.Exit(code)
    return result


def emit(result: TurnResult) -> None:
    if not result.text:
        typer.echo("error: the agent returned no reply", err=True)
        raise typer.Exit(1)
    typer.echo(result.text)


def warn(problems: list[str]) -> None:
    for problem in problems:
        typer.echo(f"warning: {problem}", err=True)


def set_image_backend(backend: ImageBackend | None) -> None:
    """For this run only, as a shell variable would (m3-designer D22): before the agent import."""
    if backend is not None:
        os.environ[IMAGE_BACKEND_ENV] = backend.value


# --------------------------------------------------------------------------- #
# Runners
# --------------------------------------------------------------------------- #


@app.command()
def strategist(
    brief: BriefOption = None,
    brief_file: BriefFileOption = None,
    query: Annotated[str | None, typer.Option("--query", "-q", help="Another name for --brief.")] = None,
    verbose: VerboseOption = False,
) -> None:
    """Brand Strategist: audience, competitors, trends and key insights (research only)."""
    if query is not None and brief is not None:
        raise typer.BadParameter("--query is another name for --brief: pass one", param_hint="'--query'")
    text = read_brief(brief if query is None else query, brief_file)
    module = load_agent("brand_strategist")
    result = run_agent(module, "brand_strategist", _requests.strategist_request(text), verbose)
    emit(result)
    warn([f"missing section {label}" for label in getattr(module, "SECTION_LABELS", ()) if label not in result.text])


@app.command()
def copy(
    brief: BriefOption = None,
    brief_file: BriefFileOption = None,
    research: ResearchOption = None,
    verbose: VerboseOption = False,
) -> None:
    """Copywriter: three captions in three registers, from a brief and optional research."""
    text = read_brief(brief, brief_file)
    research_text = read_input_file(research, "--research")
    module = load_agent("copywriter")
    result = run_agent(module, "copywriter", _requests.copy_request(text, research_text), verbose)
    emit(result)
    warn(check_captions(result.text))


def design_problems(text: str, made: dict[str, tuple[int, int] | None], captions: str | None) -> list[str]:
    """The Designer's block checks (m3-designer D15): warnings, never a failure."""
    blocks = _requests.design_blocks(text)
    problems = []
    expected = len(_requests.caption_numbers(captions)) if captions else None
    if expected is not None and len(blocks) != expected:
        problems.append(f"{len(blocks)} block(s) for {expected} caption(s)")
    for block in blocks:
        if block.generated.upper().startswith("ERROR"):
            problems.append(f"Caption {block.caption}: Generated: {block.generated}")
        if not block.concept:
            problems.append(f"Caption {block.caption}: no Concept name: line")
        size = made.get(block.concept or "")
        if size and block.size and block.size != size:
            problems.append(f"Caption {block.caption}: Format says {block.size[0]}x{block.size[1]}, "
                            f"the image is {size[0]}x{size[1]}")
    return problems


def save_downloads(result: TurnResult, directory: Path) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    saved = []
    for name, part in result.artifacts.items():
        data = getattr(getattr(part, "inline_data", None), "data", None)
        if data:
            path = directory / Path(name).name
            path.write_bytes(data)
            saved.append(path)
    return saved


@app.command()
def design(
    brief: BriefOption = None,
    brief_file: BriefFileOption = None,
    captions: CaptionsOption = None,
    research: ResearchOption = None,
    download: Annotated[
        Path | None, typer.Option("--download", file_okay=False, help="Also save each image in this directory."),
    ] = None,
    image_backend: ImageBackendOption = None,
    verbose: VerboseOption = False,
) -> None:
    """Designer: one concept and one image per caption, stored in the images bucket."""
    text = read_brief(brief, brief_file)
    captions_text = read_input_file(captions, "--captions")
    research_text = read_input_file(research, "--research")
    if not (os.environ.get("GCS_IMAGES_BUCKET") or "").strip():
        raise typer.BadParameter("gcs.images_bucket is empty in config.yaml", param_hint="GCS_IMAGES_BUCKET")
    set_image_backend(image_backend)
    module = load_agent("designer")
    result = run_agent(module, "designer", _requests.design_request(text, captions_text, research_text), verbose,
                       with_artifacts=download is not None)
    emit(result)
    made = {
        str(call.response.get("concept_name")): (call.response.get("width"), call.response.get("height"))
        for call in result.tool_calls
        if call.name == "generate_image" and call.response and call.response.get("status") == "success"
    }
    warn(design_problems(result.text, made, captions_text))
    if download is not None:
        for path in save_downloads(result, download):
            typer.echo(f"saved {path}", err=True)
    if not made:
        typer.echo("error: no image was made", err=True)
        raise typer.Exit(1)


@app.command()
def critic(
    brief: BriefOption = None,
    brief_file: BriefFileOption = None,
    captions: CaptionsOption = None,
    design: DesignOption = None,
    research: ResearchOption = None,
    verbose: VerboseOption = False,
) -> None:
    """Critic: review captions and images; exit 0 approved, 3 not approved."""
    text = read_brief(brief, brief_file)
    captions_text = read_input_file(captions, "--captions")
    design_text = read_input_file(design, "--design")
    research_text = read_input_file(research, "--research")
    if captions_text:
        warn([f"--captions: {p}" for p in check_captions(captions_text)])
    module = load_agent("critic")
    request = _requests.critic_request(text, captions_text, design_text, research_text)
    result = run_agent(module, "critic", request, verbose)
    emit(result)
    try:
        verdict = parse_verdict(result.text)
    except VerdictFormatError as exc:
        typer.echo(f"error: the verdict is not in the fixed format: {exc}", err=True)
        raise typer.Exit(1) from None
    raise typer.Exit(0 if verdict.all_approved else NOT_APPROVED_EXIT)


@app.command()
def pm(
    brief: BriefOption = None,
    brief_file: BriefFileOption = None,
    captions: CaptionsOption = None,
    design: DesignOption = None,
    verdict: Annotated[Path | None, _path_option("--verdict", "-v", "Critic output (its stdout, saved).")] = None,
    plan: Annotated[Path | None, _path_option("--plan", "-p", "Sync this existing plan to Notion; no re-planning.")] = None,
    no_notion: Annotated[bool, typer.Option("--no-notion", help="Text-only plan: no Notion calls.")] = False,
    verbose: VerboseOption = False,
) -> None:
    """Project Manager: timeline, tasks, budget and milestones; optionally written to Notion."""
    if plan is not None and no_notion:
        raise typer.BadParameter("--plan syncs a plan to Notion: it cannot be combined with --no-notion",
                                 param_hint="'--plan' / '--no-notion'")
    text = read_brief(brief, brief_file)
    captions_text = read_input_file(captions, "--captions")
    design_text = read_input_file(design, "--design")
    verdict_text = read_input_file(verdict, "--verdict")
    plan_text = read_input_file(plan, "--plan")
    if no_notion:
        # Set them empty, not removed: the agent loads .env again at import, and the loader
        # never overrides a variable that is set (even to ""). Removed, .env would bring them back.
        for key in NOTION_KEYS:
            os.environ[key] = ""
    module = load_agent("project_manager")
    if plan_text:
        request = _requests.pm_sync_request(text, plan_text)
    else:
        request = _requests.pm_request(text, captions_text, design_text, verdict_text)
    result = run_agent(module, "project_manager", request, verbose)
    emit(result)
    problems = plan_problems(result.text, brief=text, today=dt.date.today(), existing=plan_text,
                             approved=review_approved(request))
    warn(problems)
    if problems:
        typer.echo("error: the plan does not pass the plan checks", err=True)
        raise typer.Exit(1)


@app.command()
def director() -> None:
    """Creative Director: its model and remote tools, without any model or network call."""
    module = load_agent("creative_director")
    registered = {getattr(tool, "name", "") for tool in getattr(module.root_agent, "tools", [])}
    typer.echo(f"model: {module.root_agent.model}")
    typer.echo("remote tools:")
    unset = []
    for spec in module.SPECIALISTS:
        url = (os.environ.get(spec.url_env) or "").strip().rstrip("/")
        if url and spec.tool_name in registered:
            typer.echo(f"  {spec.tool_name}: {url}")
        else:
            unset.append(spec)
    if len(unset) == len(module.SPECIALISTS):
        typer.echo("  (none)")
    for spec in unset:
        typer.echo(f"unset: {spec.url_env} (no {spec.tool_name} tool)")
