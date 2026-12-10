"""Specialist deploy: --only, the Critic read grant and no telemetry variables.

Offline: gcloud is faked; m6-deploy tasks 3.1-3.3 (design D4, D5).
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
BUCKET = "proj-1-campaign-images"
NUMBER = "123456"


def _load():
    spec = importlib.util.spec_from_file_location(
        "deploy_all_specialists", REPO_ROOT / "deploy" / "deploy_all_specialists.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeGcloud:
    def __init__(self, fail_grant: bool = False, fail_deploy: str = "") -> None:
        self.calls: list[list[str]] = []
        self.fail_grant = fail_grant
        self.fail_deploy = fail_deploy

    async def __call__(self, cmd, cwd=None):
        self.calls.append(cmd)
        if cmd[1:3] == ["run", "deploy"] and cmd[3] == self.fail_deploy:
            return 1, "", "Deployment failed"
        if cmd[1:3] == ["projects", "describe"]:
            return 0, f"{NUMBER}\n", ""
        if cmd[1:4] == ["storage", "buckets", "add-iam-policy-binding"]:
            return (1, "", "PERMISSION_DENIED") if self.fail_grant else (0, "", "")
        if cmd[1:4] == ["run", "services", "describe"]:
            return 0, f"https://{cmd[4]}-uc.a.run.app\n", ""
        if cmd[1:3] == ["iam", "service-accounts"] or "serviceAccountName" in " ".join(cmd):
            return 0, "sa@proj-1.iam.gserviceaccount.com\n", ""
        return 0, "", ""

    def deployed(self) -> list[str]:
        return [c[3] for c in self.calls if c[1:3] == ["run", "deploy"]]

    def bucket_grants(self) -> list[list[str]]:
        return [c for c in self.calls if c[1:4] == ["storage", "buckets", "add-iam-policy-binding"]
                and "--role=roles/storage.objectViewer" in c]


@pytest.fixture
def deploy(monkeypatch: pytest.MonkeyPatch):
    module = _load()
    for name in (*module.NOTION_SECRETS, *module.NOTION_NAMES):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GCS_IMAGES_BUCKET", BUCKET)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3-flash-preview")
    monkeypatch.setattr(module.env_utils, "load_env_file",
                        lambda *a, **k: {"PROJECT_ID": "proj-1", "REGION": "us-central1"})
    monkeypatch.setattr(module.env_utils, "validate_required_vars", lambda config: None)
    written: list[dict[str, str]] = []
    monkeypatch.setattr(module.env_utils, "update_config_with_urls", lambda urls: written.append(urls) or True)
    module.written = written
    return module


def _run(deploy, monkeypatch, argv, gcloud=None):
    gcloud = gcloud or FakeGcloud()
    monkeypatch.setattr(deploy, "run_command_async", gcloud)
    result = asyncio.run(deploy.main_async(argv))
    return gcloud, result


def test_only_critic_deploys_one_and_writes_back_its_url(deploy, monkeypatch) -> None:
    gcloud, _ = _run(deploy, monkeypatch, ["--only", "critic"])
    assert gcloud.deployed() == ["critic"]
    assert deploy.written == [{"critic": "https://critic-uc.a.run.app"}]


@pytest.mark.parametrize("name", ["design", "designer"])
def test_cli_and_folder_names_select_the_designer(deploy, name) -> None:
    assert [a["name"] for a in deploy.select_agents(name)] == ["designer"]


def test_no_only_selects_all_five(deploy) -> None:
    assert deploy.select_agents(None) == deploy.AGENTS


def test_unknown_name_exits_before_gcloud(deploy, monkeypatch, capsys) -> None:
    gcloud = FakeGcloud()
    monkeypatch.setattr(deploy, "run_command_async", gcloud)
    with pytest.raises(SystemExit) as exc:
        asyncio.run(deploy.main_async(["--only", "critc"]))
    assert exc.value.code != 0
    assert "critc" in capsys.readouterr().out
    assert gcloud.calls == []


@pytest.mark.parametrize("argv", [[], ["--only", "copy"]])
def test_critic_read_grant_runs_once_per_deploy(deploy, monkeypatch, capsys, argv) -> None:
    gcloud, _ = _run(deploy, monkeypatch, argv)
    (grant,) = gcloud.bucket_grants()
    assert grant[4] == f"gs://{BUCKET}"
    assert f"--member=serviceAccount:service-{NUMBER}@gcp-sa-aiplatform.iam.gserviceaccount.com" in grant
    assert not [c for c in gcloud.calls if c[1:3] == ["projects", "add-iam-policy-binding"]]
    assert "roles/storage.objectViewer" in capsys.readouterr().out


def test_failed_critic_grant_stops_the_deploy(deploy, monkeypatch) -> None:
    gcloud = FakeGcloud(fail_grant=True)
    monkeypatch.setattr(deploy, "run_command_async", gcloud)
    with pytest.raises(SystemExit) as exc:
        asyncio.run(deploy.main_async(["--only", "critic"]))
    assert exc.value.code == 1
    assert gcloud.deployed() == []
    assert deploy.written == []


def test_no_telemetry_variable_reaches_cloud_run(deploy, monkeypatch) -> None:
    for var in ("OTEL_EXPORTER_OTLP_ENDPOINT", "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY",
                "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT"):
        monkeypatch.setenv(var, "true")
    gcloud, _ = _run(deploy, monkeypatch, [])
    assert len(gcloud.deployed()) == 5
    for cmd in (c for c in gcloud.calls if c[1:3] == ["run", "deploy"]):
        (env_vars,) = [a for a in cmd if a.startswith("--set-env-vars=")]
        assert "OTEL_" not in env_vars and "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY" not in env_vars, cmd[3]


def test_partial_deploy_exits_1_and_keeps_the_deployed_urls(deploy, monkeypatch, capsys) -> None:
    """m6-deploy D14: one failed service makes the whole deploy exit 1."""
    gcloud = FakeGcloud(fail_deploy="project-manager")
    monkeypatch.setattr(deploy, "run_command_async", gcloud)
    with pytest.raises(SystemExit) as exc:
        asyncio.run(deploy.main_async([]))
    assert exc.value.code == 1
    assert set(deploy.written[0]) == {"brand-strategist", "copywriter", "designer", "critic"}
    assert "Not deployed: project-manager" in capsys.readouterr().out
