"""The deployed Creative Director on Agent Engine (m6-deploy design D6).

One streaming path for `cfoundry run` (default mode) and `run_campaign.py`:

* `connect(env)` checks the settings and returns the engine handle. With `agent_engine.id`
  empty it stops before any client is built.
* `create_session` / `remote_turn` drive one session. Agent Engine streams plain dicts;
  `remote_turn` prints them exactly as `_stream.render_event` prints ADK events: the text,
  one `→ tool` line per call and one `← tool` line per result, never arguments or results.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from types import SimpleNamespace
from typing import Any

from campaign_foundry.cli._stream import render_event

Echo = Callable[[str], None]

# config.yaml key -> environment variable (campaign_foundry.config.KEY_TO_ENV).
PROJECT_KEY, PROJECT_ENV = "gcp.project", "GOOGLE_CLOUD_PROJECT"
REGION_KEY, REGION_ENV = "cloud_run.region", "CLOUD_RUN_REGION"
ENGINE_KEY, ENGINE_ENV = "agent_engine.id", "AGENT_ENGINE_ID"

NO_ENGINE_HINT = (
    f"{ENGINE_KEY} is empty in config.yaml: deploy the Director first "
    "(uv run python deploy/deploy_orchestrator.py --action deploy) or use --local"
)


class RemoteConfigError(ValueError):
    """A setting the deployed run needs is missing or wrong; the message names it."""


def resource_name(env: Mapping[str, str] | None = None) -> str:
    """`projects/<p>/locations/<r>/reasoningEngines/<id>`, or RemoteConfigError naming the setting."""
    env = os.environ if env is None else env
    engine_id = (env.get(ENGINE_ENV) or "").strip()
    if not engine_id:
        raise RemoteConfigError(NO_ENGINE_HINT)
    project = (env.get(PROJECT_ENV) or "").strip()
    if not project:
        raise RemoteConfigError(f"{PROJECT_KEY} is empty in config.yaml")
    region = (env.get(REGION_ENV) or "").strip()
    if not region or region == "global":
        raise RemoteConfigError(f"{REGION_KEY} must be a real region (e.g. us-central1), got {region!r}")
    return f"projects/{project}/locations/{region}/reasoningEngines/{engine_id}"


def _make_client(project: str, location: str) -> Any:
    from vertexai import Client

    return Client(project=project, location=location)


# The engine handle does not keep its client alive, and `vertexai.Client.__del__` closes the
# client's aiohttp session on the running loop: a client dropped after `connect` fails the first
# async call ("assert self._connector is not None"). Clients are kept for the process's life.
_CLIENTS: list[Any] = []


def connect(env: Mapping[str, str] | None = None) -> Any:
    """Return the deployed Director's engine handle; checks the settings before any client."""
    env = os.environ if env is None else env
    name = resource_name(env)
    client = _make_client(env[PROJECT_ENV].strip(), env[REGION_ENV].strip())
    _CLIENTS.append(client)
    return client.agent_engines.get(name=name)


async def create_session(engine: Any, user_id: str) -> str:
    session = await engine.async_create_session(user_id=user_id)
    return session["id"] if isinstance(session, Mapping) else session.id


def _named(value: Any) -> SimpleNamespace | None:
    if not value:
        return None
    return SimpleNamespace(name=value.get("name") if isinstance(value, Mapping) else getattr(value, "name", None))


def as_event(event: Mapping[str, Any]) -> SimpleNamespace:
    """An Agent Engine dict event in the shape `render_event` reads (author, content.parts)."""
    parts = [
        SimpleNamespace(
            text=part.get("text"),
            thought=part.get("thought"),
            function_call=_named(part.get("function_call")),
            function_response=_named(part.get("function_response")),
        )
        for part in ((event.get("content") or {}).get("parts") or [])
    ]
    return SimpleNamespace(author=event.get("author"), content=SimpleNamespace(parts=parts))


async def remote_turn(engine: Any, user_id: str, session_id: str, text: str, echo: Echo) -> None:
    """Send one message in the session and print the streamed reply as it arrives."""
    async for event in engine.async_stream_query(user_id=user_id, session_id=session_id, message=text):
        if isinstance(event, Mapping):
            render_event(as_event(event), echo)
