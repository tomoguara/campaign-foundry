"""Local port defaults follow the D2 registry (m2-copywriter design D10).

Each specialist's ``__main__`` block reads ``PORT`` with a code default. Agents on
the D2 scheme default to ``CFOUNDRY_PORT_BASE`` (8081) + their pipeline position,
so ``uv run python agents/<agent>/agent.py`` without ``PORT`` lands on the port
the registry and ``cfoundry --local-specialists`` expect. The source is read,
because ``__main__`` does not run on import. Add each agent here as its milestone
moves it off the starter's 8080 (designer M3, critic M4, project_manager M5).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from campaign_foundry.cli._common import AGENT_DIRS, DEFAULT_PORT_BASE, PIPELINE_ORDER

AGENTS_ROOT = Path(__file__).resolve().parent.parent / "agents"
ON_D2_SCHEME = ("strategist", "copy", "design", "critic", "pm")
PORT_DEFAULT = re.compile(r'os\.getenv\("PORT",\s*"(\d+)"\)')


@pytest.mark.parametrize("name", ON_D2_SCHEME)
def test_port_default_matches_registry(name: str) -> None:
    source = (AGENTS_ROOT / AGENT_DIRS[name] / "agent.py").read_text(encoding="utf-8")
    defaults = PORT_DEFAULT.findall(source)
    assert len(defaults) == 1, f"expected one PORT default in {AGENT_DIRS[name]}/agent.py, found {defaults}"
    assert int(defaults[0]) == DEFAULT_PORT_BASE + PIPELINE_ORDER.index(name)
