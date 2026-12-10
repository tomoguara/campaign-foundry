"""Offline tests for the config.yaml -> environment loader (proposed D6)."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest
import yaml

from campaign_foundry import config as cfg

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start every test with none of the mapped variables set."""
    for name in (*cfg.KEY_TO_ENV.values(), cfg.CONFIG_PATH_ENV, "NOTION_TOKEN"):
        monkeypatch.delenv(name, raising=False)


def write(path: Path, text: str) -> Path:
    path.write_text(text)
    return path


def test_example_maps_every_key_and_nothing_else() -> None:
    data = yaml.safe_load((REPO_ROOT / "config.example.yaml").read_text())
    assert set(cfg._flatten(data)) == set(cfg.KEY_TO_ENV)


def test_example_has_no_port_or_host_or_secret() -> None:
    text = (REPO_ROOT / "config.example.yaml").read_text()
    assert not re.search(r"^\s*(port|host|public_port|public_host)\s*:", text, re.M | re.I)
    secrets = {"NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID"}
    assert not secrets & set(cfg.KEY_TO_ENV.values())


def test_notion_data_source_names_load(tmp_path: Path) -> None:
    """m5-project-manager D9: the two names are settings; the secrets are not."""
    text = "notion:\n  projects_data_source: Projects\n  tasks_data_source: Tasks\n"
    assert cfg.read_config(write(tmp_path / "config.yaml", text)) == {
        "NOTION_PROJECTS_DATA_SOURCE": "Projects",
        "NOTION_TASKS_DATA_SOURCE": "Tasks",
    }


def test_example_ships_notion_names() -> None:
    data = yaml.safe_load((REPO_ROOT / "config.example.yaml").read_text())
    assert data["notion"] == {"projects_data_source": "Projects", "tasks_data_source": "Tasks"}


def test_image_link_expiry_hours_loads(tmp_path: Path) -> None:
    """m6-director design D4: the link lifetime is a setting."""
    text = "image_links:\n  expiry_hours: 48\n"
    assert cfg.read_config(write(tmp_path / "config.yaml", text)) == {"IMAGE_LINK_EXPIRY_HOURS": "48"}


def test_example_ships_image_link_expiry_24_with_range() -> None:
    text = (REPO_ROOT / "config.example.yaml").read_text()
    data = yaml.safe_load(text)
    assert data["image_links"] == {"expiry_hours": 24}
    (line,) = [l for l in text.splitlines() if l.strip().startswith("expiry_hours:")]
    assert "IMAGE_LINK_EXPIRY_HOURS" in line and "1-168" in line


def test_export_prints_image_link_expiry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tmp_path / "config.yaml", "image_links:\n  expiry_hours: 48\n")
    monkeypatch.chdir(tmp_path)
    assert cfg._main(["--export"]) == 0
    assert capsys.readouterr().out == "export IMAGE_LINK_EXPIRY_HOURS=48\n"


def test_env_example_holds_only_secrets() -> None:
    text = (REPO_ROOT / ".env.example").read_text()
    names = set(re.findall(r"^\s*([A-Z_][A-Z0-9_]*)\s*=", text, re.M))
    assert names == {"NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID"}


def test_env_example_lists_every_setting_variable() -> None:
    # Every setting is listed (commented out) with its config.yaml key, so the
    # template names every variable the code reads (m6 D26).
    text = (REPO_ROOT / ".env.example").read_text()
    listed = dict(re.findall(r"^#\s*([A-Z_][A-Z0-9_]*)=.*\[([a-z_.]+)\]", text, re.M))
    assert listed == {env: key for key, env in cfg.KEY_TO_ENV.items()}


def test_read_config_converts_values(tmp_path: Path) -> None:
    path = write(
        tmp_path / "config.yaml",
        "gcp:\n  project: p-1\n  project_number: 123\n"
        "gemini:\n  use_vertexai: true\n"
        "telemetry:\n  enabled: false\n"
        "agent_urls:\n  critic: ''\n"
        "port_base: 9101\n",
    )
    assert cfg.read_config(path) == {
        "GOOGLE_CLOUD_PROJECT": "p-1",
        "GOOGLE_CLOUD_PROJECT_NUMBER": "123",
        "GOOGLE_GENAI_USE_VERTEXAI": "true",
        "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY": "false",
        "CFOUNDRY_PORT_BASE": "9101",
    }  # empty critic URL is "not set", so the D2 local fallback applies


@pytest.mark.parametrize(
    "text",
    [
        "gcp:\n  projekt: typo\n",  # typo
        "notion:\n  token: abc\n",  # secret in the wrong file
        "port: 8082\n",  # forbidden per-process setting
    ],
)
def test_unknown_keys_are_rejected(tmp_path: Path, text: str) -> None:
    with pytest.raises(cfg.ConfigError, match="unknown key"):
        cfg.read_config(write(tmp_path / "config.yaml", text))


def test_invalid_yaml_is_reported(tmp_path: Path) -> None:
    with pytest.raises(cfg.ConfigError, match="invalid YAML"):
        cfg.read_config(write(tmp_path / "config.yaml", "gcp: [unclosed\n"))


def test_precedence_shell_over_dotenv_over_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(tmp_path / "config.yaml", "gcp:\n  project: from-config\n  location: global\n"
          "gemini:\n  model: config-model\n")
    write(tmp_path / ".env", "GEMINI_MODEL=dotenv-model\nNOTION_TOKEN=secret\n")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "from-shell")
    nested = tmp_path / "agents" / "critic"
    nested.mkdir(parents=True)

    applied = cfg.load_settings(nested)  # files are found by walking upwards

    assert os.environ["GOOGLE_CLOUD_PROJECT"] == "from-shell"
    assert os.environ["GEMINI_MODEL"] == "dotenv-model"
    assert os.environ["GOOGLE_CLOUD_LOCATION"] == "global"
    assert os.environ["NOTION_TOKEN"] == "secret"
    assert applied == {"GOOGLE_CLOUD_LOCATION": "global"}  # secrets are never returned
    for name in ("GEMINI_MODEL", "GOOGLE_CLOUD_LOCATION", "NOTION_TOKEN"):
        monkeypatch.delenv(name)  # load_settings wrote os.environ directly


def test_missing_files_are_a_no_op(tmp_path: Path) -> None:
    assert cfg.load_settings(tmp_path) == {}
    assert "GOOGLE_CLOUD_PROJECT" not in os.environ


def test_explicit_path_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = write(tmp_path / "elsewhere.yaml", "cloud_run:\n  region: us-central1\n")
    monkeypatch.setenv(cfg.CONFIG_PATH_ENV, str(path))
    assert cfg.find_config_file(Path("/")) == path
    monkeypatch.setenv(cfg.CONFIG_PATH_ENV, str(tmp_path / "missing.yaml"))
    with pytest.raises(cfg.ConfigError):
        cfg.find_config_file()


def test_export_quotes_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tmp_path / "config.yaml", "gemini:\n  model: \"odd name; rm -rf x\"\n")
    write(tmp_path / ".env", "NOTION_TOKEN=secret\n")
    monkeypatch.chdir(tmp_path)
    assert cfg._main(["--export"]) == 0
    out = capsys.readouterr().out
    assert out == "export GEMINI_MODEL='odd name; rm -rf x'\n"
    assert "secret" not in out


# --- Export bridge: --keep-set (m2-brand-strategist design D11) ---


def test_plain_export_overrides_shell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tmp_path / "config.yaml", "gemini:\n  model: config-model\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_MODEL", "shell-model")
    assert cfg._main(["--export"]) == 0
    assert capsys.readouterr().out == "export GEMINI_MODEL=config-model\n"


def test_keep_set_skips_variables_already_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tmp_path / "config.yaml", "gemini:\n  model: config-model\ncloud_run:\n  region: us-central1\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_MODEL", "shell-model")
    assert cfg._main(["--export", "--keep-set"]) == 0
    assert capsys.readouterr().out == "export CLOUD_RUN_REGION=us-central1\n"


def test_keep_set_treats_empty_as_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write(tmp_path / "config.yaml", "gemini:\n  model: config-model\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_MODEL", "")
    assert cfg._main(["--export", "--keep-set"]) == 0
    assert capsys.readouterr().out == "export GEMINI_MODEL=config-model\n"


def test_keep_set_requires_export() -> None:
    with pytest.raises(SystemExit) as exc:
        cfg._main(["--keep-set"])
    assert exc.value.code == 2


@pytest.mark.parametrize("text", [None, "gcp:\n  projekt: typo\n"])
def test_export_failure_prints_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], text: str | None
) -> None:
    if text is not None:
        write(tmp_path / "config.yaml", text)
    monkeypatch.chdir(tmp_path)
    assert cfg._main(["--export", "--keep-set"]) == 1
    assert capsys.readouterr().out == ""


# --- config.yaml write-back (m2-brand-strategist design D9) ---

WRITE_BACK = {
    "STRATEGIST_AGENT_URL": "https://brand-strategist-abc-uc.a.run.app",
    "PM_AGENT_URL": "https://project-manager-abc-uc.a.run.app",
    "AGENT_ENGINE_ID": "1234567890",
    "AGENT_ENGINE_RESOURCE_NAME": "projects/p/locations/us-central1/reasoningEngines/1234567890",
}


def example_copy(tmp_path: Path) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text((REPO_ROOT / "config.example.yaml").read_text())
    return path


def test_update_config_file_writes_values_and_keeps_everything_else(tmp_path: Path) -> None:
    path = example_copy(tmp_path)
    before = path.read_text().splitlines()

    cfg.update_config_file(WRITE_BACK, path)

    after = path.read_text().splitlines()
    assert len(after) == len(before)
    changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
    assert len(changed) == len(WRITE_BACK)
    for i in changed:  # each target line keeps its key, indentation and comment
        old_head, old_comment = before[i].split(":", 1)[0], before[i].split("#", 1)[1]
        assert after[i].startswith(old_head + ":")
        assert after[i].endswith("#" + old_comment)
    env = cfg.read_config(path)
    for name, value in WRITE_BACK.items():
        assert env[name] == value
    assert env["GEMINI_MODEL"] == "gemini-3-flash-preview"  # untouched settings still load


def test_update_config_file_keeps_comment_column_when_value_fits(tmp_path: Path) -> None:
    path = write(tmp_path / "config.yaml", 'agent_engine:\n  id: ""             # AGENT_ENGINE_ID\n')
    cfg.update_config_file({"AGENT_ENGINE_ID": "42"}, path)
    assert path.read_text() == 'agent_engine:\n  id: "42"           # AGENT_ENGINE_ID\n'


def test_update_config_file_top_level_and_quoting(tmp_path: Path) -> None:
    path = write(tmp_path / "config.yaml", "port_base: 8081  # CFOUNDRY_PORT_BASE\ngcp:\n  project: 'p # 1'\n")
    cfg.update_config_file({"CFOUNDRY_PORT_BASE": "9101", "GOOGLE_CLOUD_PROJECT": 'q "2"'}, path)
    assert cfg.read_config(path) == {"CFOUNDRY_PORT_BASE": "9101", "GOOGLE_CLOUD_PROJECT": 'q "2"'}
    assert path.read_text().startswith('port_base: "9101"  # CFOUNDRY_PORT_BASE\n')


def test_update_config_file_rejects_unknown_variable(tmp_path: Path) -> None:
    path = example_copy(tmp_path)
    before = path.read_text()
    with pytest.raises(cfg.ConfigError, match="NOTION_TOKEN"):
        cfg.update_config_file({"NOTION_TOKEN": "secret"}, path)
    assert path.read_text() == before


@pytest.mark.parametrize(
    "text",
    [
        "agent_urls: {strategist: ''}\n",  # flow style
        "gcp:\n  project: p\n",  # key line missing
        "agent_urls:\n  strategist: |\n    x\n",  # block scalar
    ],
)
def test_update_config_file_is_all_or_nothing(tmp_path: Path, text: str) -> None:
    path = write(tmp_path / "config.yaml", text + "agent_engine:\n  id: ''\n")
    before = path.read_text()
    with pytest.raises(cfg.ConfigError, match=r"Set by hand:\n  agent_urls.strategist: \"https://s\""):
        cfg.update_config_file({"AGENT_ENGINE_ID": "1", "STRATEGIST_AGENT_URL": "https://s"}, path)
    assert path.read_text() == before
    assert not list(tmp_path.glob(".config.yaml.tmp"))


def test_update_config_file_missing_file_points_to_setup(tmp_path: Path) -> None:
    with pytest.raises(cfg.ConfigError, match="config.example.yaml"):
        cfg.update_config_file({"AGENT_ENGINE_ID": "1"}, tmp_path / "config.yaml")
