"""Guard for tests/conftest.py: tests never see the developer's settings files."""

from __future__ import annotations

import os
from pathlib import Path

from campaign_foundry import config as cfg

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_settings_loading_sees_no_developer_files() -> None:
    assert Path.cwd().resolve() != REPO_ROOT
    assert not Path.cwd().resolve().is_relative_to(REPO_ROOT)
    assert cfg.load_settings() == {}  # cwd lookup finds only the empty config
    config_path = cfg.find_config_file()
    assert config_path is not None and not config_path.resolve().is_relative_to(REPO_ROOT)


def test_environment_is_restored_between_tests_part1() -> None:
    os.environ["CFOUNDRY_ISOLATION_PROBE"] = "leaked"


def test_environment_is_restored_between_tests_part2() -> None:
    assert "CFOUNDRY_ISOLATION_PROBE" not in os.environ
