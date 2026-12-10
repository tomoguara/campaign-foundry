"""Shared test setup: keep the developer's settings out of the test process.

`cfoundry` and the agents load `.env` and `config.yaml` (D6). Run from the repo
root, that would put the developer's real settings, and the Notion secrets, into
`os.environ` for every later test. Each test therefore starts in an empty
directory with `CFOUNDRY_CONFIG` pointing at an empty config, and `os.environ`
is restored afterwards, because `load_settings()` writes it directly.
"""

from __future__ import annotations

import importlib
import os
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

import pytest

from campaign_foundry import config as cfg


@pytest.fixture(autouse=True)
def isolated_settings(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> Iterator[None]:
    saved = dict(os.environ)
    workdir = tmp_path_factory.mktemp("isolated-cwd")
    empty_config = workdir / cfg.CONFIG_FILENAME
    empty_config.write_text("{}\n")
    monkeypatch.setenv(cfg.CONFIG_PATH_ENV, str(empty_config))
    monkeypatch.chdir(workdir)
    yield
    os.environ.clear()
    os.environ.update(saved)


AGENTS_ROOT = Path(__file__).resolve().parent.parent / "agents"


OFFLINE_TEXT_MODEL = "test-text-model"


@pytest.fixture
def import_agent(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> Iterator[Callable[[str], ModuleType]]:
    """Import ``agents/<name>/agent.py`` as a package module; unload it afterwards.

    Agents load settings at import with their own directory as the search start,
    so a test that must not see the developer's files patches
    ``campaign_foundry.config.load_settings`` first.

    Every agent requires GEMINI_MODEL at import (m6-director D3). Offline tests get
    a dummy model name; a test that needs it unset deletes it after this fixture.
    Live tests keep the model from the developer's settings.
    """
    if request.node.get_closest_marker("live") is None:
        monkeypatch.setenv("GEMINI_MODEL", OFFLINE_TEXT_MODEL)
    monkeypatch.syspath_prepend(str(AGENTS_ROOT))
    imported: list[str] = []

    def _import(name: str) -> ModuleType:
        imported.append(name)
        return importlib.import_module(f"{name}.agent")

    yield _import
    for module in list(sys.modules):  # agent packages and bare-name siblings (retry, ...)
        origin = getattr(sys.modules[module], "__file__", None) or ""
        if module.split(".")[0] in imported or origin.startswith(str(AGENTS_ROOT)):
            del sys.modules[module]
