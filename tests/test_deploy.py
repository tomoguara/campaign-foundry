"""Deploy helpers read settings through the loader and write back to config.yaml (D6).

Offline: no gcloud, no deploy. m2-brand-strategist design D9-D10.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from campaign_foundry import config as cfg

REPO_ROOT = Path(__file__).resolve().parent.parent
LEGACY = ("GCP_PROJECT_ID", "PROJECT_ID", "GCP_REGION", "LOCATION", "REGION")

_spec = importlib.util.spec_from_file_location("env_utils", REPO_ROOT / "deploy" / "env_utils.py")
assert _spec and _spec.loader
env_utils = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(env_utils)


@pytest.fixture
def config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in (*cfg.KEY_TO_ENV.values(), *LEGACY):
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / "config.yaml"
    path.write_text((REPO_ROOT / "config.example.yaml").read_text().replace("your-project-id", "proj-1")
                    .replace("region: us-central1", "region: europe-west4"))
    monkeypatch.setenv(cfg.CONFIG_PATH_ENV, str(path))
    return path


def test_load_env_file_uses_canonical_settings(config_file: Path, tmp_path: Path) -> None:
    config = env_utils.load_env_file(tmp_path)
    assert config["PROJECT_ID"] == "proj-1"
    assert config["REGION"] == "europe-west4"
    assert config["GEMINI_MODEL"] == "gemini-3-flash-preview"


def test_load_env_file_keeps_legacy_fallback(
    config_file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_file.write_text("gemini:\n  model: m\n")  # no project in config.yaml
    monkeypatch.setenv("GCP_PROJECT_ID", "legacy-proj")
    assert env_utils.load_env_file(tmp_path)["PROJECT_ID"] == "legacy-proj"


def test_load_env_file_requires_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(cfg.CONFIG_PATH_ENV, raising=False)
    with pytest.raises(cfg.ConfigError, match="config.example.yaml"):
        env_utils.load_env_file(tmp_path)


def test_update_config_with_urls_writes_config_yaml(config_file: Path) -> None:
    urls = {"brand-strategist": "https://bs-uc.a.run.app", "critic": "https://critic-uc.a.run.app"}
    assert env_utils.update_config_with_urls(urls) is True
    env = cfg.read_config(config_file)
    assert env["STRATEGIST_AGENT_URL"] == "https://bs-uc.a.run.app"
    assert env["CRITIC_AGENT_URL"] == "https://critic-uc.a.run.app"
    assert "COPYWRITER_AGENT_URL" not in env  # empty URLs are not written
    assert "# STRATEGIST_AGENT_URL" in config_file.read_text()


def test_update_config_with_urls_reports_manual_values(
    config_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    config_file.write_text("agent_urls: {strategist: ''}\n")
    before = config_file.read_text()
    assert env_utils.update_config_with_urls({"brand-strategist": "https://bs"}) is False
    assert 'agent_urls.strategist: "https://bs"' in capsys.readouterr().out
    assert config_file.read_text() == before


def test_env_utils_no_longer_writes_dotenv() -> None:
    assert not hasattr(env_utils, "update_env_file_with_urls")
    assert not hasattr(env_utils, "save_urls_to_env_file")


# --------------------------------------------------------------------------- #
# m3-designer: per-service timeout (design D12) and IMAGE_BACKEND never deployed (D18, D21)
# --------------------------------------------------------------------------- #


def _load_deploy_script():
    spec = importlib.util.spec_from_file_location(
        "deploy_all_specialists", REPO_ROOT / "deploy" / "deploy_all_specialists.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def deploy_commands(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    """Build every specialist's deploy command without running gcloud."""
    import asyncio

    deploy = _load_deploy_script()
    for name in (*deploy.NOTION_SECRETS, *deploy.NOTION_NAMES):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GCS_IMAGES_BUCKET", "proj-1-campaign-images")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3-flash-preview")
    monkeypatch.setenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image")
    monkeypatch.setenv("IMAGE_BACKEND", "placeholder")
    commands: dict[str, list[str]] = {}

    async def fake_run(cmd, cwd=None):
        commands[cmd[3]] = cmd
        return 1, "", "not run in tests"  # a failed deploy stops before any URL lookup

    monkeypatch.setattr(deploy, "run_command_async", fake_run)
    for agent in deploy.AGENTS:
        assert asyncio.run(deploy.deploy_single_agent(agent, "proj-1", "us-central1")) is None
    return commands


def test_designer_gets_600s_timeout_others_300(deploy_commands: dict[str, list[str]]) -> None:
    assert set(deploy_commands) == {"brand-strategist", "copywriter", "designer", "critic", "project-manager"}
    for name, cmd in deploy_commands.items():
        timeouts = [arg for arg in cmd if arg.startswith("--timeout=")]
        assert timeouts == (["--timeout=600"] if name == "designer" else ["--timeout=300"]), name


def test_image_backend_is_never_deployed(deploy_commands: dict[str, list[str]]) -> None:
    for name, cmd in deploy_commands.items():
        (env_vars,) = [arg for arg in cmd if arg.startswith("--set-env-vars=")]
        assert "IMAGE_BACKEND" not in env_vars, name
    designer_env = next(a for a in deploy_commands["designer"] if a.startswith("--set-env-vars="))
    assert "GEMINI_IMAGE_MODEL=gemini-3.1-flash-image" in designer_env


def test_deployed_critic_always_reviews(deploy_commands: dict[str, list[str]]) -> None:
    """m4-critic D13, D22: no IMAGE_BACKEND reaches the Critic, so it never skips a review."""
    critic_env = next(a for a in deploy_commands["critic"] if a.startswith("--set-env-vars="))
    assert "IMAGE_BACKEND" not in critic_env
    assert "GCS_IMAGES_BUCKET=proj-1-campaign-images" in critic_env  # still passed (D22)


# --------------------------------------------------------------------------- #
# m5-project-manager: Notion secrets all or none (K18) and the names (design D18)
# --------------------------------------------------------------------------- #

FAKE_SECRETS = {
    "NOTION_TOKEN": "ntn_fake_token_value_do_not_print",
    "NOTION_PROJECT_DATABASE_ID": "11111111111141118111111111111111",
    "NOTION_TASKS_DATABASE_ID": "22222222222242228222222222222222",
}


def _deploy_pm(monkeypatch: pytest.MonkeyPatch, env: dict[str, str]) -> tuple[dict[str, list[str]], list[list[str]]]:
    """Build every deploy command with ``env`` set; return them and every gcloud call made."""
    import asyncio

    deploy = _load_deploy_script()
    for name in (*deploy.NOTION_SECRETS, *deploy.NOTION_NAMES):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3-flash-preview")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    deploys: dict[str, list[str]] = {}
    calls: list[list[str]] = []

    async def fake_run(cmd, cwd=None):
        calls.append(cmd)
        if cmd[:3] == ["gcloud", "run", "deploy"]:
            deploys[cmd[3]] = cmd
            return 1, "", "not run in tests"
        return 0, "123456789", ""

    async def fake_add_version(secret_id, value, project_id):
        calls.append(["add-version", secret_id])
        return 0, "", ""

    monkeypatch.setattr(deploy, "run_command_async", fake_run)
    monkeypatch.setattr(deploy, "_add_secret_version", fake_add_version)
    for agent in deploy.AGENTS:
        asyncio.run(deploy.deploy_single_agent(agent, "proj-1", "us-central1"))
    return deploys, calls


def _flag(cmd: list[str], prefix: str) -> str:
    return next((arg for arg in cmd if arg.startswith(prefix)), "")


def test_all_three_notion_secrets_are_stored_and_referenced(monkeypatch, capsys) -> None:
    deploys, calls = _deploy_pm(monkeypatch, FAKE_SECRETS)
    secrets = _flag(deploys["project-manager"], "--set-secrets=")
    for env_var, secret_id in (("NOTION_TOKEN", "notion-token"),
                               ("NOTION_PROJECT_DATABASE_ID", "notion-project-db-id"),
                               ("NOTION_TASKS_DATABASE_ID", "notion-tasks-db-id")):
        assert f"{env_var}={secret_id}:latest" in secrets
    assert [c[1] for c in calls if c[0] == "add-version"] == ["notion-token", "notion-project-db-id", "notion-tasks-db-id"]
    assert not any(_flag(cmd, "--set-secrets=") for name, cmd in deploys.items() if name != "project-manager")
    out = capsys.readouterr().out
    assert not [v for v in FAKE_SECRETS.values() if v in out]


@pytest.mark.parametrize("dropped", list(FAKE_SECRETS))
def test_two_notion_secrets_store_none_and_name_the_missing_one(monkeypatch, capsys, dropped) -> None:
    deploys, calls = _deploy_pm(monkeypatch, {k: v for k, v in FAKE_SECRETS.items() if k != dropped})
    assert _flag(deploys["project-manager"], "--set-secrets=") == ""
    assert not [c for c in calls if c[0] == "add-version" or c[:3] == ["gcloud", "secrets", "create"]]
    out = capsys.readouterr().out
    assert f"Notion partly configured, missing {dropped}" in out
    assert not [v for v in FAKE_SECRETS.values() if v in out]


def test_no_notion_secrets_is_not_a_warning(monkeypatch, capsys) -> None:
    deploys, _ = _deploy_pm(monkeypatch, {})
    assert _flag(deploys["project-manager"], "--set-secrets=") == ""
    assert "Notion not configured" in capsys.readouterr().out


def test_data_source_names_go_to_the_project_manager_only(monkeypatch) -> None:
    names = {"NOTION_PROJECTS_DATA_SOURCE": "Projects", "NOTION_TASKS_DATA_SOURCE": "Tasks"}
    deploys, _ = _deploy_pm(monkeypatch, {**FAKE_SECRETS, **names})
    pm_env = _flag(deploys["project-manager"], "--set-env-vars=")
    assert "NOTION_PROJECTS_DATA_SOURCE=Projects" in pm_env and "NOTION_TASKS_DATA_SOURCE=Tasks" in pm_env
    for name, cmd in deploys.items():
        env = _flag(cmd, "--set-env-vars=")
        assert not [v for v in FAKE_SECRETS.values() if v in env], name  # secrets never as plain env vars
        if name != "project-manager":
            assert "NOTION_" not in env, name


# --------------------------------------------------------------------------- #
# m6-director: no fallback model in the deploy scripts (K2, design D3, task 1.3)
# --------------------------------------------------------------------------- #


@pytest.fixture
def config_without_model(config_file: Path) -> Path:
    lines = [line for line in config_file.read_text().splitlines() if not line.strip().startswith("model:")]
    config_file.write_text("\n".join(lines) + "\n")
    return config_file


def _env_utils_from(start: Path):
    """A fresh env_utils whose load_env_file never searches the developer's folders."""
    spec = importlib.util.spec_from_file_location("env_utils", REPO_ROOT / "deploy" / "env_utils.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    original = module.load_env_file
    module.load_env_file = lambda start_=None: original(start)
    return module


def test_load_env_file_requires_the_model(config_without_model: Path, tmp_path: Path) -> None:
    with pytest.raises(cfg.ConfigError, match=r"gemini\.model.*GEMINI_MODEL"):
        env_utils.load_env_file(tmp_path)


def test_load_env_file_returns_the_configured_model(config_file: Path, tmp_path: Path) -> None:
    assert env_utils.load_env_file(tmp_path)["GEMINI_MODEL"] == "gemini-3-flash-preview"


def test_deploy_all_specialists_stops_before_gcloud_without_a_model(
    config_without_model: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    import asyncio
    import sys

    monkeypatch.setitem(sys.modules, "env_utils", _env_utils_from(tmp_path))
    deploy = _load_deploy_script()
    calls: list[list[str]] = []

    async def fake_run(cmd, cwd=None):
        calls.append(cmd)
        return 0, "", ""

    monkeypatch.setattr(deploy, "run_command_async", fake_run)
    with pytest.raises(SystemExit) as exc:
        asyncio.run(deploy.main_async())
    assert exc.value.code == 1
    assert calls == []
    assert "gemini.model" in capsys.readouterr().out


def test_deploy_orchestrator_stops_before_gcloud_without_a_model(
    config_without_model: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    import subprocess
    import sys

    monkeypatch.setitem(sys.modules, "env_utils", _env_utils_from(tmp_path))
    calls: list[list[str]] = []
    monkeypatch.setattr(subprocess, "check_output", lambda cmd, **kw: calls.append(cmd) or "1")
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: calls.append(cmd))
    spec = importlib.util.spec_from_file_location("deploy_orchestrator", REPO_ROOT / "deploy" / "deploy_orchestrator.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setattr(sys, "path", list(sys.path))  # the script prepends to sys.path
    with pytest.raises(SystemExit) as exc:
        spec.loader.exec_module(module)
    assert exc.value.code == 1
    assert calls == []
    assert "gemini.model" in capsys.readouterr().out
