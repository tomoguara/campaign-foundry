"""
Run a campaign through the deployed Creative Director on Agent Engine.

    uv run run_campaign.py                       # sends data/briefs/ecoflow.md
    uv run run_campaign.py "Instagram launch for a reusable coffee cup, budget $1,000"

Settings come from config.yaml (and the shell / .env), like every other entry point;
`agent_engine.id` must be set (deploy the Director first). The user ID is
CFOUNDRY_USER_ID (default cfoundry-user). `cfoundry run` does the same with follow-ups.
"""

import asyncio
import os
import sys
from pathlib import Path

from campaign_foundry.cli import _remote
from campaign_foundry.config import load_settings

# Canonical sample brief (D4, project_context.md §3.7); shared with `cfoundry run -f`.
DEFAULT_BRIEF = Path(__file__).resolve().parent / "data" / "briefs" / "ecoflow.md"
USER_ID_ENV, DEFAULT_USER_ID = "CFOUNDRY_USER_ID", "cfoundry-user"


async def run(brief: str) -> None:
    engine = _remote.connect()
    user_id = os.environ.get(USER_ID_ENV) or DEFAULT_USER_ID
    session_id = await _remote.create_session(engine, user_id)
    print(f"session: {session_id}", flush=True)
    await _remote.remote_turn(engine, user_id, session_id, brief, lambda line: print(line, flush=True))


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    load_settings(Path(__file__).resolve().parent)
    brief = argv[0] if argv else DEFAULT_BRIEF.read_text(encoding="utf-8")
    try:
        asyncio.run(run(brief))
    except _remote.RemoteConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ninterrupted: the run may continue on Agent Engine (and keep spending) until it finishes", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
