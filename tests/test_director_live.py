"""Opt-in live wiring test: the Director in-process against five local specialists (m6-director D7).

    uv run pytest -m live -k director -s

Uses the developer's settings, with IMAGE_BACKEND=placeholder (the Designer makes `ph-`
images, the Critic skips them) and Notion switched off for the specialists, so it costs
text-model calls only. The specialists are started and always stopped with the
`cfoundry dev` logic; their logs go to a temporary folder (printed if one fails to start).
"""

from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

import pytest

from campaign_foundry import config as cfg
from campaign_foundry.cli import dev
from campaign_foundry.cli._common import URL_ENV, local_url

pytestmark = pytest.mark.live

REPO_ROOT = Path(__file__).resolve().parent.parent
BRIEF = REPO_ROOT / "data" / "briefs" / "ecoflow.md"
PIPELINE_TOOLS = ["brand_strategist", "copywriter", "designer", "critic", "project_manager"]
NOTION_KEYS = (
    "NOTION_TOKEN",
    "NOTION_PROJECT_DATABASE_ID",
    "NOTION_TASKS_DATABASE_ID",
    "NOTION_PROJECTS_DATA_SOURCE",
    "NOTION_TASKS_DATA_SOURCE",
)


@pytest.fixture
def local_specialists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv(cfg.CONFIG_PATH_ENV, raising=False)  # live: the developer's real settings
    cfg.load_settings(REPO_ROOT)
    if not os.environ.get("GEMINI_MODEL"):
        pytest.fail("gemini.model is not set in config.yaml")
    monkeypatch.setattr(dev, "STATE_DIR", tmp_path / "dev")
    # Empty values are "set": the specialists' own settings load leaves them empty, so the PM runs text-only.
    child_env = dict(os.environ) | {"IMAGE_BACKEND": "placeholder"} | {key: "" for key in NOTION_KEYS}
    names = list(URL_ENV)
    print(f"\n[live] specialist logs: {tmp_path / 'dev'}")
    try:
        outcomes = dev.start_specialists(names, env=child_env)
        failed = [o for o in outcomes if o.state != "running"]
        if failed:
            for log in sorted((tmp_path / "dev").glob("*.log")):
                print(f"\n----- {log.name} (last 40 lines) -----")
                print("\n".join(log.read_text(errors="replace").splitlines()[-40:]))
            pytest.fail(f"specialists did not start: {[f'{o.name}: {o.detail}' for o in failed]}")
        yield
    finally:
        stopped = dev.stop_specialists(names)
        print(f"\n[live] stopped: {[(o.name, o.state) for o in stopped]}")


def test_director_calls_the_five_specialists_in_order(local_specialists, import_agent, monkeypatch) -> None:
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    for name, env_var in URL_ENV.items():
        monkeypatch.setenv(env_var, local_url(name))
    monkeypatch.setattr(cfg, "load_settings", lambda start=None: {})  # already loaded above
    director = import_agent("creative_director")
    print(f"\n[live] text model={os.environ['GEMINI_MODEL']}  images=placeholder  notion=off")

    async def run() -> tuple[list[str], str]:
        runner = InMemoryRunner(app=director.root_app)
        session = await runner.session_service.create_session(app_name=runner.app_name, user_id="live-test")
        message = types.Content(role="user", parts=[types.Part(text=BRIEF.read_text(encoding="utf-8"))])
        calls: list[str] = []
        final = ""
        async for event in runner.run_async(user_id="live-test", session_id=session.id, new_message=message):
            calls += [c.name for c in event.get_function_calls() or []]
            if event.content and event.content.parts and event.author == "creative_director":
                text = "".join(part.text or "" for part in event.content.parts if not part.thought)
                if text.strip():
                    final = text
        return calls, final

    start = time.perf_counter()
    calls, final = asyncio.run(run())
    print(f"[live] Director run {time.perf_counter() - start:.1f}s; tool calls: {calls}")
    print(final[-3000:])

    specialist_calls = [name for name in calls if name in PIPELINE_TOOLS]
    first_seen = list(dict.fromkeys(specialist_calls))
    assert first_seen == PIPELINE_TOOLS, specialist_calls
    last_critic = max(i for i, name in enumerate(specialist_calls) if name == "critic")
    assert specialist_calls.index("project_manager") > last_critic  # the PM comes after the last review
    assert "get_image_links" in calls
    assert "Project Timeline" in final and "Generated Images" in final
