"""m6-cli: `cfoundry setup signing` and `--check` (design D8). gcloud, the signer and sleep are faked."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner

from campaign_foundry import config as cfg
from campaign_foundry.cli import app, setup
from campaign_foundry.config import KEY_TO_ENV

runner = CliRunner()

CONFIG = 'gcp:\n  project: proj-1\n  project_number: ""\nsigning_service_account: ""\n'
COMPUTE = "123456-compute@developer.gserviceaccount.com"
USER = "dev@example.com"


class FakeGcloud:
    def __init__(self, account: str = USER, bound: bool = False) -> None:
        self.account = account
        self.bound = bound
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        self.calls.append(args)
        out = ""
        if args[:3] == ["config", "get-value", "account"]:
            out = self.account
        elif args[:2] == ["projects", "describe"]:
            out = "123456"
        elif "get-iam-policy" in args:
            members = [setup.member_for(self.account)] if self.bound else []
            out = json.dumps({"bindings": [{"role": setup.ROLE, "members": members}]})
        elif "add-iam-policy-binding" in args:
            self.bound = True
        return subprocess.CompletedProcess(args, 0, out, "")

    def grants(self) -> list[list[str]]:
        return [c for c in self.calls if "add-iam-policy-binding" in c]


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    for name in KEY_TO_ENV.values():
        monkeypatch.delenv(name, raising=False)
    config = tmp_path / "config.yaml"
    config.write_text(CONFIG)
    monkeypatch.setenv(cfg.CONFIG_PATH_ENV, str(config))
    monkeypatch.chdir(tmp_path)
    gcloud = FakeGcloud()
    signs: list[str] = []
    outcomes: list[Exception | None] = []

    def sign(service_account: str) -> None:
        signs.append(service_account)
        outcome = outcomes.pop(0) if outcomes else None
        if outcome is not None:
            raise outcome

    sleeps: list[float] = []
    monkeypatch.setattr(setup, "run_gcloud", gcloud)
    monkeypatch.setattr(setup, "sign_test", sign)
    monkeypatch.setattr(setup, "sleep", sleeps.append)
    return gcloud, config, signs, outcomes, sleeps


def test_first_setup_grants_on_the_service_account_only(env) -> None:
    gcloud, config, signs, _, _ = env
    result = runner.invoke(app, ["setup", "signing"])
    assert result.exit_code == 0, result.output
    (grant,) = gcloud.grants()
    assert grant[:4] == ["iam", "service-accounts", "add-iam-policy-binding", COMPUTE]
    assert f"--member=user:{USER}" in grant and f"--role={setup.ROLE}" in grant
    assert not any(c[0] == "projects" and "add-iam-policy-binding" in c for c in gcloud.calls)  # no project grant
    text = config.read_text()
    assert f'signing_service_account: "{COMPUTE}"' in text or f"signing_service_account: {COMPUTE}" in text
    assert "123456" in text  # the looked-up project number is written too
    assert signs == [COMPUTE]
    assert "works" in result.output


def test_service_account_login_is_a_service_account_member(env) -> None:
    gcloud, *_ = env
    gcloud.account = "ci@proj-1.iam.gserviceaccount.com"
    result = runner.invoke(app, ["setup", "signing"])
    assert result.exit_code == 0, result.output
    assert "--member=serviceAccount:ci@proj-1.iam.gserviceaccount.com" in gcloud.grants()[0]


def test_configured_account_is_used(env, monkeypatch: pytest.MonkeyPatch) -> None:
    gcloud, _, signs, _, _ = env
    monkeypatch.setenv("SIGNING_SERVICE_ACCOUNT", "signer@proj-1.iam.gserviceaccount.com")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT_NUMBER", "123456")
    result = runner.invoke(app, ["setup", "signing"])
    assert result.exit_code == 0, result.output
    assert gcloud.grants()[0][3] == "signer@proj-1.iam.gserviceaccount.com"
    assert not any(c[:2] == ["projects", "describe"] for c in gcloud.calls)


def test_sign_retries_until_it_works(env) -> None:
    _, _, signs, outcomes, sleeps = env
    outcomes.extend([PermissionError("403 denied"), PermissionError("403 denied")])
    result = runner.invoke(app, ["setup", "signing"])
    assert result.exit_code == 0, result.output
    assert len(signs) == 3 and sleeps == [10.0, 10.0]


def test_sign_keeps_failing_exits_1_and_keeps_the_setup(env) -> None:
    gcloud, config, signs, outcomes, sleeps = env
    outcomes.extend([PermissionError("403 denied")] * 50)
    result = runner.invoke(app, ["setup", "signing"])
    assert result.exit_code == 1
    assert "cfoundry setup signing --check" in result.output
    assert len(signs) == 13 and sum(sleeps) == 120.0  # every 10 s for 2 minutes
    assert gcloud.bound and COMPUTE in config.read_text()


def test_check_reports_and_changes_nothing(env) -> None:
    gcloud, config, _, outcomes, _ = env
    before = config.read_bytes()
    outcomes.append(PermissionError("403 denied"))
    result = runner.invoke(app, ["setup", "signing", "--check"])
    assert result.exit_code == 1
    assert "missing" in result.output and "fails" in result.output
    assert gcloud.grants() == []
    assert config.read_bytes() == before


def test_check_passes_when_ready(env) -> None:
    gcloud, *_ = env
    gcloud.bound = True
    result = runner.invoke(app, ["setup", "signing", "--check"])
    assert result.exit_code == 0, result.output
    assert f"{setup.ROLE} for user:{USER}: yes" in result.output and "works" in result.output


@pytest.mark.parametrize("args", [["setup", "signing"], ["setup", "signing", "--check"]], ids=" ".join)
def test_setup_prints_no_secret(args: list[str], env, monkeypatch: pytest.MonkeyPatch) -> None:
    from test_cli_infra import SENTINELS, assert_no_sentinel

    for name, value in SENTINELS.items():
        monkeypatch.setenv(name, value)
    result = runner.invoke(app, args)
    assert_no_sentinel(result.output)
