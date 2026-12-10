"""Infra / A2A commands: card, deploy, teardown, status, config."""

import importlib.util
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Annotated, Any

import typer
from dotenv import dotenv_values

from campaign_foundry import config as cfg
from campaign_foundry.cli import _remote
from campaign_foundry.cli._common import (
    AGENT_DIRS,
    DEFAULT_PORT_BASE,
    DEPLOY_ROOT,
    PORT_BASE_ENV,
    SHELL_ENV,
    DeployTarget,
    Specialist,
    URL_ENV,
    resolve_agent_url,
)
from campaign_foundry.config import KEY_TO_ENV


# --------------------------------------------------------------------------- #
# cfoundry card / status (m6-cli design D4)
# --------------------------------------------------------------------------- #

CARD_PATH = "/.well-known/agent.json"
REMOTE_TIMEOUT_S = 30.0  # a scaled-to-zero Cloud Run service needs time to start
LOCAL_TIMEOUT_S = 5.0


@dataclass
class CardCheck:
    agent: str
    url: str
    ok: bool
    problem: str = ""
    card: dict[str, Any] = field(default_factory=dict)


def expected_card_name(agent: str) -> str:
    """The name a specialist's card carries: its agent name, which is its folder name."""
    return AGENT_DIRS[str(agent)]


def _timeout(url: str) -> float:
    host = urllib.parse.urlparse(url).hostname or ""
    return LOCAL_TIMEOUT_S if host in ("localhost", "127.0.0.1") else REMOTE_TIMEOUT_S


def fetch_card(url: str, timeout: float) -> tuple[int, bytes]:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return response.status, response.read()


def check_card(agent: str) -> CardCheck:
    """Fetch one specialist's card; up = HTTP 200, JSON, and the expected name."""
    base = resolve_agent_url(agent)
    url = base + CARD_PATH
    try:
        status_code, body = fetch_card(url, _timeout(base))
    except urllib.error.HTTPError as exc:
        return CardCheck(agent, url, False, f"HTTP {exc.code}")
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", None) or exc
        return CardCheck(agent, url, False, f"unreachable ({reason})")
    if status_code != 200:
        return CardCheck(agent, url, False, f"HTTP {status_code}")
    try:
        data = json.loads(body)
    except ValueError:
        return CardCheck(agent, url, False, "the response is not JSON")
    if not isinstance(data, dict):
        return CardCheck(agent, url, False, "the response is not an agent card")
    expected, found = expected_card_name(agent), data.get("name")
    if found != expected:
        return CardCheck(agent, url, False, f"expected the card of {expected!r}, found {found!r}", data)
    return CardCheck(agent, url, True, card=data)


def card(
    agent: Annotated[Specialist, typer.Argument(help="Specialist whose A2A agent card to fetch.")],
) -> None:
    """Fetch and check a specialist's A2A agent card (configured URL, else its local port)."""
    result = check_card(agent.value)
    if not result.ok:
        typer.echo(f"error: {result.url}: {result.problem}", err=True)
        raise typer.Exit(1)
    data = result.card
    skills = [str(skill.get("name") or skill.get("id")) for skill in data.get("skills") or [] if isinstance(skill, dict)]
    typer.echo(f"name: {data.get('name')}")
    typer.echo(f"url: {result.url}")
    typer.echo(f"description: {data.get('description', '')}")
    typer.echo(f"skills: {', '.join(skills) if skills else '(none)'}")


@dataclass
class StatusRow:
    item: str
    where: str
    state: str  # up | down | not configured
    detail: str = ""


def engine_row() -> StatusRow:
    """The Agent Engine row: looked up only when agent_engine.id is set."""
    if not (os.environ.get(_remote.ENGINE_ENV) or "").strip():
        return StatusRow("director", "Agent Engine", "not configured", "agent_engine.id is empty")
    try:
        name = _remote.resource_name()
    except _remote.RemoteConfigError as exc:
        return StatusRow("director", "Agent Engine", "down", str(exc))
    try:
        _remote.connect()
    except Exception as exc:  # any lookup failure: not found, permission, network
        message = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        return StatusRow("director", name, "down", message)
    return StatusRow("director", name, "up")


def status() -> None:
    """Check the five specialist cards and the Agent Engine; exit 1 if anything is down."""
    with ThreadPoolExecutor(max_workers=len(URL_ENV)) as pool:
        checks = list(pool.map(check_card, list(URL_ENV)))
    rows = [StatusRow(c.agent, c.url, "up" if c.ok else "down", c.problem) for c in checks]
    rows.append(engine_row())
    width = max(len(r.item) for r in rows)
    for r in rows:
        detail = f"  ({r.detail})" if r.detail else ""
        typer.echo(f"{r.item:<{width}}  {r.state:<14}  {r.where}{detail}")
    raise typer.Exit(1 if any(r.state == "down" for r in rows) else 0)


# --------------------------------------------------------------------------- #
# cfoundry deploy (m6-cli design D6, owner D22)
# --------------------------------------------------------------------------- #


def load_deploy_script(name: str) -> ModuleType:
    """Import `deploy/<name>.py` by path (deploy/ is not a package)."""
    spec = importlib.util.spec_from_file_location(f"cfoundry_{name}", DEPLOY_ROOT / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _call_main(module: ModuleType, argv: list[str]) -> int:
    """A script's main(argv) as an exit code; the scripts signal failure with sys.exit."""
    try:
        result = module.main(argv)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    return result if isinstance(result, int) else 0


def reload_agent_urls() -> None:
    """Put the URLs the specialist deploy wrote to config.yaml into this process.

    The CLI loaded config.yaml before the deploy, so without this the Director would be
    deployed with the old URLs. A URL set in the shell still wins, as everywhere (D6).
    """
    path = cfg.find_config_file()
    if path is None:
        return
    values = cfg.read_config(path)
    for env in URL_ENV.values():
        if env not in SHELL_ENV:
            os.environ[env] = values.get(env, "")


def deploy(
    agents: Annotated[
        list[DeployTarget],
        typer.Option("--agents", "-a", help="What to deploy: all, director, or a specialist; repeat for several."),
    ] = [DeployTarget.all],  # noqa: B006 - Typer needs a literal default
    new: Annotated[
        bool,
        typer.Option("--new", help="Create a new Agent Engine for the Director even when agent_engine.id is set."),
    ] = False,
) -> None:
    """Deploy specialists to Cloud Run, then the Director to Agent Engine."""
    targets = list(dict.fromkeys(a.value for a in agents))
    everything = DeployTarget.all.value in targets
    with_director = everything or DeployTarget.director.value in targets
    specialists = [t for t in targets if t not in (DeployTarget.all.value, DeployTarget.director.value)]
    if new and not with_director:
        raise typer.BadParameter("--new applies to the Director: add --agents director (or all)", param_hint="'--new'")

    if everything or specialists:
        argv = [] if everything else ["--only", ",".join(specialists)]
        code = _call_main(load_deploy_script("deploy_all_specialists"), argv)
        if code != 0:
            if with_director:
                typer.echo("error: the specialist deploy failed, so the Director was not deployed", err=True)
            raise typer.Exit(1 if code == 1 else code)
        reload_agent_urls()
    if with_director:
        code = _call_main(load_deploy_script("deploy_orchestrator"), ["--action", "deploy", *(["--new"] if new else [])])
        raise typer.Exit(code)


# --------------------------------------------------------------------------- #
# cfoundry teardown (m6-cli design D7, owner D21)
# --------------------------------------------------------------------------- #

TEARDOWN_SCRIPT = DEPLOY_ROOT / "teardown_gcp.sh"


def teardown(
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Print what would be deleted and removed; delete nothing, ask nothing."),
    ] = False,
    include_bucket: Annotated[
        bool, typer.Option("--include-bucket", help="Also delete the images bucket and its images (kept by default)."),
    ] = False,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Skip the confirmation prompt.")] = False,
) -> None:
    """Delete the deployed services and the Agent Engine, and remove the deploy grants."""
    argv = [shutil.which("bash") or "/bin/bash", str(TEARDOWN_SCRIPT)]
    argv += ["--dry-run"] if dry_run else []
    argv += ["--include-bucket"] if include_bucket else []
    if yes and not dry_run:
        completed = subprocess.run(argv, input="yes\n", text=True, check=False)
    else:  # the script asks on the terminal itself (stdin inherited)
        completed = subprocess.run(argv, check=False)
    raise typer.Exit(completed.returncode)


# --------------------------------------------------------------------------- #
# cfoundry config (m6-cli design D5)
# --------------------------------------------------------------------------- #

NOTION_SECRETS = ("NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID")
CODE_DEFAULTS = {  # what the code uses when nothing sets the variable
    PORT_BASE_ENV: str(DEFAULT_PORT_BASE),
    "IMAGE_LINK_EXPIRY_HOURS": "24",
    "IMAGE_BACKEND": "gemini",
}


@dataclass
class SettingRow:
    key: str
    env: str
    value: str
    source: str  # shell | .env | config.yaml | default | unset


def setting_rows(config_values: dict[str, str], dotenv_values: dict[str, str | None]) -> list[SettingRow]:
    """Each config.yaml setting with its resolved value and where it came from."""
    rows = []
    for key, env in KEY_TO_ENV.items():
        value = os.environ.get(env, "")
        if env in SHELL_ENV and value:
            source = "shell"
        elif env in dotenv_values and value:
            source = ".env"
        elif config_values.get(env):
            source = "config.yaml"
        elif env in CODE_DEFAULTS:
            value, source = CODE_DEFAULTS[env], "default"
        else:
            value, source = "", "unset"
        rows.append(SettingRow(key, env, value, source))
    return rows


def secret_names(dotenv_values: dict[str, str | None]) -> list[str]:
    """The .env keys that are not config.yaml settings, plus the Notion secrets: names only."""
    settings = set(KEY_TO_ENV.values())
    names = [name for name in dotenv_values if name not in settings]
    return names + [name for name in NOTION_SECRETS if name not in names]


def config() -> None:
    """Show each setting's resolved value and source; secrets only as set / not set."""
    try:
        path = cfg.find_config_file()
        config_values = cfg.read_config(path) if path else {}
    except cfg.ConfigError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from None
    if path is None:
        typer.echo(f"error: {cfg.CONFIG_FILENAME} not found; {cfg.SETUP_HINT}", err=True)
        raise typer.Exit(1)
    dotenv_path = cfg._find_upwards(cfg.DOTENV_FILENAME, Path.cwd().resolve())
    dotenv = dict(dotenv_values(dotenv_path)) if dotenv_path else {}

    rows = setting_rows(config_values, dotenv)
    width = max(len(row.key) for row in rows)
    typer.echo(f"Settings (config: {path}):")
    for row in rows:
        shown = row.value if row.value else "-"
        typer.echo(f"  {row.key:<{width}}  {shown}  [{row.source}]")
    typer.echo(f"Secrets ({dotenv_path or '.env not found'}):")
    for name in secret_names(dotenv):
        typer.echo(f"  {name}: {'set' if os.environ.get(name) else 'not set'}")
