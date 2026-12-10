"""K2/K14: the text model is required everywhere (m6-director design D3, task 1.1)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from campaign_foundry import config as cfg
from campaign_foundry import model_check

REPO_ROOT = Path(__file__).resolve().parent.parent
CANONICAL = REPO_ROOT / "src" / "campaign_foundry" / "model_check.py"
AGENTS = ("brand_strategist", "copywriter", "creative_director", "critic", "designer", "project_manager")


@pytest.mark.parametrize("name", AGENTS)
def test_agent_copy_is_identical_to_the_canonical_helper(name: str) -> None:
    copy = REPO_ROOT / "agents" / name / "model_check.py"
    assert copy.read_bytes() == CANONICAL.read_bytes(), f"{copy} differs from {CANONICAL}: copy it again"


@pytest.mark.parametrize("value", [None, "", "  "])
def test_helper_rejects_a_missing_model(value: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    if value is None:
        monkeypatch.delenv("GEMINI_MODEL", raising=False)
    else:
        monkeypatch.setenv("GEMINI_MODEL", value)
    with pytest.raises(RuntimeError, match=r"gemini\.model.*config\.yaml.*GEMINI_MODEL"):
        model_check.require_text_model()


def test_helper_returns_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3-flash-preview")
    assert model_check.require_text_model() == "gemini-3-flash-preview"


@pytest.mark.parametrize("name", AGENTS)
def test_agent_import_without_a_model_fails(name: str, import_agent, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cfg, "load_settings", lambda start=None: {})  # offline: no developer files
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    with pytest.raises(RuntimeError, match=r"gemini\.model"):
        import_agent(name)


def test_no_hardcoded_fallback_model_outside_comments() -> None:
    out = subprocess.run(
        ["grep", "-rn", "--include=*.py", "gemini-2.5-flash", "agents", "deploy", "src"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=False,
    ).stdout
    code_lines = [line for line in out.splitlines() if not line.split(":", 2)[2].lstrip().startswith("#")]
    assert code_lines == []
