"""Agents load settings at import (m2-brand-strategist design D6), tested offline.

The loader is patched before each import: an agent passes its own directory as
the search start, so the real loader would find the developer's files.
"""

from __future__ import annotations

import sys
from pathlib import Path

import dotenv
import pytest

from campaign_foundry import config as cfg

AGENTS_ROOT = Path(__file__).resolve().parent.parent / "agents"
AGENTS = ("brand_strategist", "copywriter", "designer", "critic", "project_manager", "creative_director")


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> dict[str, list]:
    seen: dict[str, list] = {"load_settings": [], "load_dotenv": []}
    monkeypatch.setattr(cfg, "load_settings", lambda start=None: seen["load_settings"].append(start) or {})
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *a, **k: seen["load_dotenv"].append(a) or False)
    return seen


@pytest.mark.parametrize("name", AGENTS)
def test_agent_loads_settings_from_its_own_directory(name: str, import_agent, calls) -> None:
    import_agent(name)
    assert calls["load_settings"] == [AGENTS_ROOT / name]
    assert calls["load_dotenv"] == []


def test_agent_falls_back_without_settings_package(
    import_agent, calls, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "campaign_foundry.config", None)  # import raises ImportError
    module = import_agent("brand_strategist")
    assert module.root_agent.name == "brand_strategist"
    assert calls["load_settings"] == []
    assert len(calls["load_dotenv"]) == 1


def test_config_error_is_not_swallowed(import_agent, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(start=None):
        raise cfg.ConfigError("config.yaml: unknown key(s) gcp.projekt")

    monkeypatch.setattr(cfg, "load_settings", broken)
    with pytest.raises(cfg.ConfigError, match="gcp.projekt"):
        import_agent("brand_strategist")
