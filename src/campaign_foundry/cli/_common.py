"""Shared CLI types and helpers."""

import os
from enum import StrEnum
from pathlib import Path


# src/campaign_foundry/cli/_common.py -> repo root (valid for editable/dev installs).
PROJECT_ROOT = Path(__file__).resolve().parents[3]
AGENTS_ROOT = PROJECT_ROOT / "agents"
DEPLOY_ROOT = PROJECT_ROOT / "deploy"


class Specialist(StrEnum):
    """The five specialists that run as their own A2A services on Cloud Run."""

    strategist = "strategist"
    copy = "copy"
    design = "design"
    critic = "critic"
    pm = "pm"


class ImageBackend(StrEnum):
    """`--image-backend` values (m3-designer D22; on `agent design` and `dev up`, m6-cli D10/D24)."""

    gemini = "gemini"
    placeholder = "placeholder"


IMAGE_BACKEND_ENV = "IMAGE_BACKEND"


class DeployTarget(StrEnum):
    """What `cfoundry deploy` can target: everything, the director, or a single specialist."""

    all = "all"
    director = "director"
    strategist = "strategist"
    copy = "copy"
    design = "design"
    critic = "critic"
    pm = "pm"


# CLI short name -> folder under agents/ (names fixed by the starter's deploy scripts).
AGENT_DIRS: dict[str, str] = {
    "director": "creative_director",
    "strategist": "brand_strategist",
    "copy": "copywriter",
    "design": "designer",
    "critic": "critic",
    "pm": "project_manager",
}


# Pipeline order (§2.5): sets each agent's local port offset. The director comes last
# because it runs `adk web`, not an A2A server.
PIPELINE_ORDER: tuple[str, ...] = ("strategist", "copy", "design", "critic", "pm", "director")

# Specialist CLI name -> env var holding its *base* URL (no card path). Must match
# deploy/env_utils.get_agent_name_mapping(); tests/test_cli.py checks this.
URL_ENV: dict[str, str] = {
    "strategist": "STRATEGIST_AGENT_URL",
    "copy": "COPYWRITER_AGENT_URL",
    "design": "DESIGNER_AGENT_URL",
    "critic": "CRITIC_AGENT_URL",
    "pm": "PM_AGENT_URL",
}

# Local ports are PORT_BASE + position in PIPELINE_ORDER (8081..8086 by default).
# Set CFOUNDRY_PORT_BASE to move the whole block if something else uses it.
# Names set in the environment before cfoundry loaded .env and config.yaml (recorded by the
# root callback), so `cfoundry config` can say which values came from the shell (m6-cli D5).
SHELL_ENV: set[str] = set()

PORT_BASE_ENV = "CFOUNDRY_PORT_BASE"
DEFAULT_PORT_BASE = 8081
LOCAL_HOST = "127.0.0.1"


def port_base() -> int:
    """Return the first local port, from CFOUNDRY_PORT_BASE or the default 8081."""
    raw = os.environ.get(PORT_BASE_ENV) or str(DEFAULT_PORT_BASE)
    try:
        base = int(raw)
    except ValueError:
        raise ValueError(f"{PORT_BASE_ENV}={raw!r} is not an integer") from None
    if not 1024 <= base <= 65535 - (len(PIPELINE_ORDER) - 1):
        raise ValueError(f"{PORT_BASE_ENV}={base} is out of range (1024..{65535 - len(PIPELINE_ORDER) + 1})")
    return base


def local_port(name: str) -> int:
    """Return the local dev port for a CLI name (e.g. 'copy' -> 8082 with the default base)."""
    if str(name) not in PIPELINE_ORDER:
        raise ValueError(f"unknown agent {name!r}; expected one of {list(PIPELINE_ORDER)}")
    return port_base() + PIPELINE_ORDER.index(str(name))


def local_url(name: str) -> str:
    """Return the local base URL for a specialist (no card path; the Director adds it)."""
    return f"http://localhost:{local_port(name)}"


def resolve_agent_url(name: str, *, prefer_local: bool = False) -> str:
    """Return a specialist's base URL: env var if set and non-empty, else the local URL.

    `config.example.yaml` ships the agent_urls keys empty, and an empty value can still
    reach the environment as "" (e.g. from a shell export), so the fallback must use
    `or`, not os.environ.get's default. `prefer_local=True` ignores the env var, which
    is how `--local` reaches local agents after a deploy has written Cloud Run URLs
    into config.yaml.
    """
    try:
        env_var = URL_ENV[str(name)]
    except KeyError:
        raise ValueError(f"{name!r} is not a specialist; expected one of {sorted(URL_ENV)}") from None
    if prefer_local:
        return local_url(name)
    return (os.environ.get(env_var) or "").strip().rstrip("/") or local_url(name)


def agent_dir(name: str) -> Path:
    """Return the agents/<folder> path for a CLI short name (e.g. 'copy' -> agents/copywriter)."""
    try:
        return AGENTS_ROOT / AGENT_DIRS[str(name)]
    except KeyError:
        raise ValueError(f"unknown agent {name!r}; expected one of {sorted(AGENT_DIRS)}") from None
