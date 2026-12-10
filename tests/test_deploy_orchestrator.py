"""m6-deploy group 2: the orchestrator deploy (design D1, D2, D3, D4 signing, D9).

Offline: Agent Engine, gcloud and the Director's agent module are all faked.
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import tomllib
import types
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from campaign_foundry import config as cfg

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "deploy" / "deploy_orchestrator.py"
NUMBER = "123456"
LEGACY = ("GCP_PROJECT_ID", "PROJECT_ID", "GCP_REGION", "LOCATION", "REGION")


def _env_utils_from(start: Path):
    """env_utils whose load_env_file never searches the developer's folders (no real .env)."""
    spec = importlib.util.spec_from_file_location("env_utils", REPO_ROOT / "deploy" / "env_utils.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    original = module.load_env_file
    module.load_env_file = lambda start_=None: original(start)
    return module


@pytest.fixture
def load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Return a loader: write config.yaml (with optional text replacements), import the script."""

    def _load(*replacements: tuple[str, str]):
        for name in (*cfg.KEY_TO_ENV.values(), *LEGACY):
            monkeypatch.delenv(name, raising=False)
        text = (REPO_ROOT / "config.example.yaml").read_text().replace("your-project-id", "proj-1")
        for old, new in replacements:
            assert old in text, old
            text = text.replace(old, new)
        path = tmp_path / "config.yaml"
        path.write_text(text)
        monkeypatch.setenv(cfg.CONFIG_PATH_ENV, str(path))
        monkeypatch.setenv("GOOGLE_CLOUD_PROJECT_NUMBER", NUMBER)
        monkeypatch.setitem(sys.modules, "env_utils", _env_utils_from(tmp_path))
        monkeypatch.setattr(sys, "path", list(sys.path))  # the script prepends to sys.path
        spec = importlib.util.spec_from_file_location("deploy_orchestrator", SCRIPT)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.CONFIG_PATH = path
        return module

    return _load


# --------------------------------------------------------------------------- #
# 2.1 requirements from the Director's lock (design D2)
# --------------------------------------------------------------------------- #


def test_requirements_are_the_pinned_lock(load) -> None:
    orch = load()
    reqs = orch.director_requirements()
    root = {p["name"]: p["version"] for p in tomllib.loads((REPO_ROOT / "uv.lock").read_text())["package"] if "version" in p}
    assert f"google-genai=={root['google-genai']}" in [r.split(";")[0].strip() for r in reqs]
    assert all("==" in r for r in reqs)
    names = {r.split("==")[0].split("[")[0] for r in reqs}
    assert {"google-adk", "google-cloud-aiplatform", "cloudpickle", "google-cloud-storage"} <= names


# --------------------------------------------------------------------------- #
# 2.2 the Director's environment (design D3)
# --------------------------------------------------------------------------- #


def test_env_forwards_link_lifetime_and_all_four_telemetry_flags(load) -> None:
    orch = load(("expiry_hours: 24", "expiry_hours: 48"))
    env = orch.orchestrator_env(NUMBER)
    assert env["IMAGE_LINK_EXPIRY_HOURS"] == "48"
    assert {var: env[var] for var in orch.TELEMETRY_VARS} == {var: "true" for var in orch.TELEMETRY_VARS}
    assert len(orch.TELEMETRY_VARS) == 4
    assert env["GEMINI_MODEL"] == "gemini-3-flash-preview"


def test_bad_link_lifetime_stops_before_any_call(load) -> None:
    orch = load(("expiry_hours: 24", "expiry_hours: 200"))
    with pytest.raises(orch.DeployError, match=r"image_links\.expiry_hours"):
        orch.orchestrator_env(NUMBER)


def test_signer_defaults_to_the_compute_service_account(load, monkeypatch) -> None:
    orch = load()
    monkeypatch.delenv("SIGNING_SERVICE_ACCOUNT", raising=False)
    assert orch.orchestrator_env(NUMBER)["SIGNING_SERVICE_ACCOUNT"] == f"{NUMBER}-compute@developer.gserviceaccount.com"
    monkeypatch.setenv("SIGNING_SERVICE_ACCOUNT", "signer@proj-1.iam.gserviceaccount.com")
    assert orch.orchestrator_env(NUMBER)["SIGNING_SERVICE_ACCOUNT"] == "signer@proj-1.iam.gserviceaccount.com"


# --------------------------------------------------------------------------- #
# 2.3 / 2.4 update in place, create, and the signing grant (design D1, D4)
# --------------------------------------------------------------------------- #


class FakeEngines:
    """Records calls in order; `existing` is the set of resource names that exist."""

    def __init__(self, calls: list, existing: set[str]) -> None:
        self.calls, self.existing = calls, existing
        self.AdkApp = lambda app, enable_tracing: ("AdkApp", app, enable_tracing)

    def get(self, name):
        self.calls.append(("get", name))
        if name not in self.existing:
            raise RuntimeError(f"404 Not Found: {name}")
        return object()

    def update(self, *, resource_name, **kwargs):
        self.calls.append(("update", resource_name, kwargs))

    def create(self, **kwargs):
        self.calls.append(("create", kwargs))
        return types.SimpleNamespace(resource_name="projects/proj-1/locations/us-central1/reasoningEngines/999")


@pytest.fixture
def deploy_env(load, monkeypatch):
    """Return a loader that wires fakes: (module, calls)."""

    def _wire(engine_id: str = "", existing: tuple[str, ...] = (), grant_rc: int = 0,
              grant_outputs: list[tuple[int, str]] | None = None):
        reps = [("id: \"\"", f"id: \"{engine_id}\"")] if engine_id else []
        orch = load(*reps)
        calls: list = []
        monkeypatch.setattr(orch, "agent_engines", FakeEngines(calls, set(existing)))
        monkeypatch.setattr(orch.vertexai, "init", lambda **kw: None)
        monkeypatch.setattr(orch, "director_requirements", lambda: ["google-genai==1.0.0"])

        def fake_run(cmd, **kw):
            calls.append(("gcloud", cmd))
            if grant_outputs:
                rc, err = grant_outputs.pop(0)
                return CompletedProcess(cmd, rc, "", err)
            return CompletedProcess(cmd, grant_rc, "", "PERMISSION_DENIED" if grant_rc else "")

        monkeypatch.setattr(orch.subprocess, "run", fake_run)
        monkeypatch.setattr(orch.time, "sleep", lambda s: calls.append(("sleep", s)))
        stub = types.ModuleType("creative_director.agent")
        stub.root_app = "ROOT_APP"
        monkeypatch.setitem(sys.modules, "creative_director", types.ModuleType("creative_director"))
        monkeypatch.setitem(sys.modules, "creative_director.agent", stub)
        return orch, calls

    return _wire


def _kinds(calls: list) -> list[str]:
    return [c[0] for c in calls]


def test_engine_id_set_updates_in_place(deploy_env) -> None:
    resource = "projects/proj-1/locations/us-central1/reasoningEngines/42"
    orch, calls = deploy_env(engine_id="42", existing=(resource,))
    before = orch.CONFIG_PATH.read_text()
    assert orch.deploy_orchestrator() == resource
    assert _kinds(calls) == ["get", "gcloud", "update"]
    update = calls[-1]
    assert update[1] == resource
    assert set(update[2]) == {"agent_engine", "display_name", "requirements", "extra_packages", "env_vars"}
    assert update[2]["extra_packages"] == ["creative_director"]
    assert orch.CONFIG_PATH.read_text() == before  # the ID is kept, nothing written


def test_new_forces_create_and_writes_the_new_id(deploy_env) -> None:
    resource = "projects/proj-1/locations/us-central1/reasoningEngines/42"
    orch, calls = deploy_env(engine_id="42", existing=(resource,))
    orch.deploy_orchestrator(new=True)
    assert _kinds(calls) == ["gcloud", "create"]
    assert 'id: "999"' in orch.CONFIG_PATH.read_text()


def test_empty_id_creates(deploy_env) -> None:
    orch, calls = deploy_env()
    orch.deploy_orchestrator()
    assert _kinds(calls) == ["gcloud", "create"]
    assert 'id: "999"' in orch.CONFIG_PATH.read_text()


def test_missing_engine_stops_with_the_new_hint(deploy_env) -> None:
    orch, calls = deploy_env(engine_id="42", existing=())
    with pytest.raises(orch.DeployError, match="--new"):
        orch.deploy_orchestrator()
    assert "create" not in _kinds(calls) and "update" not in _kinds(calls)


def test_signing_grant_is_scoped_to_the_signer(deploy_env) -> None:
    orch, calls = deploy_env()
    orch.deploy_orchestrator()
    grants = [c[1] for c in calls if c[0] == "gcloud"]
    assert grants == [[
        "gcloud", "iam", "service-accounts", "add-iam-policy-binding", f"{NUMBER}-compute@developer.gserviceaccount.com",
        "--project=proj-1", f"--member=serviceAccount:service-{NUMBER}@gcp-sa-aiplatform-re.iam.gserviceaccount.com",
        "--role=roles/iam.serviceAccountTokenCreator", "--condition=None", "--quiet",
    ]]
    assert not any(cmd[1:3] == ["projects", "add-iam-policy-binding"] for cmd in grants)


def test_failed_grant_stops_before_create(deploy_env) -> None:
    orch, calls = deploy_env(grant_rc=1)
    with pytest.raises(orch.DeployError, match="serviceAccountTokenCreator"):
        orch.deploy_orchestrator()
    assert _kinds(calls) == ["gcloud"]


MISSING = (1, "ERROR: (gcloud.iam.service-accounts.add-iam-policy-binding) INVALID_ARGUMENT: Service account "
              f"service-{NUMBER}@gcp-sa-aiplatform-re.iam.gserviceaccount.com does not exist.")


def test_first_create_grants_right_after_the_engine_exists(deploy_env) -> None:
    """Owner D12: the service agent appears with the project's first engine."""
    orch, calls = deploy_env(grant_outputs=[MISSING, MISSING, (0, "")])
    assert orch.deploy_orchestrator().endswith("/999")
    assert _kinds(calls) == ["gcloud", "create", "gcloud", "sleep", "gcloud"]
    assert 'id: "999"' in orch.CONFIG_PATH.read_text()


def test_grant_still_failing_after_create_names_the_command(deploy_env) -> None:
    orch, calls = deploy_env(grant_outputs=[MISSING] * 8)
    with pytest.raises(orch.DeployError, match="add-iam-policy-binding .*gcp-sa-aiplatform-re"):
        orch.deploy_orchestrator()
    assert _kinds(calls).count("gcloud") == 8 and "create" in _kinds(calls)
    assert 'id: "999"' in orch.CONFIG_PATH.read_text()  # the engine exists, so its ID is kept


def test_missing_service_agent_on_update_stops_before_update(deploy_env) -> None:
    resource = "projects/proj-1/locations/us-central1/reasoningEngines/42"
    orch, calls = deploy_env(engine_id="42", existing=(resource,), grant_outputs=[MISSING])
    with pytest.raises(orch.DeployError, match="does not exist"):
        orch.deploy_orchestrator()
    assert "update" not in _kinds(calls)


def test_main_returns_1_on_a_deploy_error(deploy_env, capsys) -> None:
    orch, _ = deploy_env(grant_rc=1)
    assert orch.main(["--action", "deploy"]) == 1
    assert "❌" in capsys.readouterr().out


# --------------------------------------------------------------------------- #
# 2.5 leftovers (design D9)
# --------------------------------------------------------------------------- #


def test_test_action_sends_the_canonical_brief(load, monkeypatch) -> None:
    orch = load()
    sent: list[str] = []

    class Remote:
        async def async_create_session(self, user_id):
            return {"id": "s1"}

        async def async_stream_query(self, user_id, session_id, message):
            sent.append(message)
            yield {"content": {"parts": [{"text": "done"}]}}

    monkeypatch.setattr(orch.vertexai, "init", lambda **kw: None)
    monkeypatch.setattr(orch.agent_engines, "get", lambda name: Remote())
    asyncio.run(orch.test_deployed_agent("projects/p/locations/l/reasoningEngines/1"))
    assert sent == [(REPO_ROOT / "data" / "briefs" / "ecoflow.md").read_text(encoding="utf-8")]


def test_starter_leftovers_are_gone() -> None:
    text = SCRIPT.read_text()
    for leftover in ("GreenBrew", "Single-stage", "two-stage"):
        assert leftover not in text
    assert "def main(argv" in text
