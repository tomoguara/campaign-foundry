"""m6-deploy design D2 (K25): what is deployed is what was tested.

- The Director's pyproject.toml declares every package it imports, plus the packages the
  Agent Engine runtime needs, because the deploy's requirements come from its lock.
- Each agent's uv.lock agrees with the root uv.lock on every package they share.
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "agents"
DIRECTOR = AGENTS / "creative_director"
AGENT_DIRS = ("brand_strategist", "copywriter", "creative_director", "critic", "designer", "project_manager")

# Import prefix → distribution. Longest prefix wins.
IMPORT_TO_DIST = {
    "google.adk": "google-adk",
    "google.genai": "google-genai",
    "google.cloud.storage": "google-cloud-storage",
    "google.auth": "google-auth",
    "google.oauth2": "google-auth",
    "dotenv": "python-dotenv",
}
# Not imported by the Director's code, but needed on Agent Engine (deploy_orchestrator.py).
RUNTIME_REQUIRED = ("google-cloud-aiplatform", "cloudpickle", "pydantic")
# The local-only settings import is guarded with try/except: the deployed package has no
# campaign_foundry (settings-and-deploy "Agents run without the settings package").
OPTIONAL_LOCAL = ("campaign_foundry",)


def _dist_name(requirement: str) -> str:
    """'google-adk[a2a]==1.31.1' → 'google-adk' (normalised)."""
    name = re.split(r"[\[<>=!~; ]", requirement.strip(), maxsplit=1)[0]
    return re.sub(r"[-_.]+", "-", name).lower()


def declared(pyproject: Path) -> set[str]:
    return {_dist_name(r) for r in tomllib.loads(pyproject.read_text())["project"]["dependencies"]}


def third_party_imports(folder: Path) -> set[str]:
    """Every absolute import in the folder's modules, as a dotted name, minus stdlib and siblings."""
    siblings = {p.stem for p in folder.glob("*.py")}
    found: set[str] = set()
    for path in folder.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found |= {f"{node.module}.{alias.name}" for alias in node.names}
    top = lambda name: name.split(".")[0]  # noqa: E731
    return {
        name for name in found
        if top(name) not in sys.stdlib_module_names and top(name) not in siblings and top(name) not in OPTIONAL_LOCAL
    }


def dist_for(module: str) -> str | None:
    matches = [prefix for prefix in IMPORT_TO_DIST if module == prefix or module.startswith(prefix + ".")]
    return IMPORT_TO_DIST[max(matches, key=len)] if matches else None


def undeclared_imports(folder: Path, pyproject: Path) -> list[str]:
    deps = declared(pyproject)
    problems = []
    for module in sorted(third_party_imports(folder)):
        dist = dist_for(module)
        if dist is None:
            problems.append(f"{module}: no entry in IMPORT_TO_DIST")
        elif dist not in deps:
            problems.append(f"{module}: {dist} is not declared")
    return problems


def test_director_declares_its_imports() -> None:
    assert undeclared_imports(DIRECTOR, DIRECTOR / "pyproject.toml") == []


def test_director_declares_the_agent_engine_runtime() -> None:
    missing = [d for d in RUNTIME_REQUIRED if d not in declared(DIRECTOR / "pyproject.toml")]
    assert missing == []


def test_undeclared_import_is_named(tmp_path: Path) -> None:
    pyproject = DIRECTOR / "pyproject.toml"
    trimmed = tmp_path / "pyproject.toml"
    trimmed.write_text(pyproject.read_text().replace('    "google-cloud-storage>=2.10.0",\n', ""))
    problems = undeclared_imports(DIRECTOR, trimmed)
    assert any("google-cloud-storage is not declared" in p for p in problems), problems


def lock_versions(lock: Path) -> dict[str, str]:
    return {p["name"]: p["version"] for p in tomllib.loads(lock.read_text())["package"] if "version" in p}


def lock_mismatches(agent: str, agent_lock: Path, root_lock: Path) -> list[str]:
    root = lock_versions(root_lock)
    return [
        f"{agent}: {name} {version} (root {root[name]})"
        for name, version in sorted(lock_versions(agent_lock).items())
        if name in root and root[name] != version
    ]


@pytest.mark.parametrize("agent", AGENT_DIRS)
def test_agent_locks_match_root(agent: str) -> None:
    lock = AGENTS / agent / "uv.lock"
    assert lock.exists(), f"{agent}: no uv.lock (run: uv run python deploy/lock_agents.py)"
    assert lock_mismatches(agent, lock, ROOT / "uv.lock") == []


def test_doctored_lock_is_named(tmp_path: Path) -> None:
    lock = AGENTS / "critic" / "uv.lock"
    if not lock.exists():
        pytest.skip("critic lock not generated yet")
    version = lock_versions(lock)["google-genai"]
    doctored = tmp_path / "uv.lock"
    text = lock.read_text()
    doctored.write_text(text.replace(f'name = "google-genai"\nversion = "{version}"', 'name = "google-genai"\nversion = "0.0.1"', 1))
    assert lock_mismatches("critic", doctored, ROOT / "uv.lock") == [f"critic: google-genai 0.0.1 (root {version})"]


SPECIALIST_DIRS = ("brand_strategist", "copywriter", "critic", "designer", "project_manager")


@pytest.mark.parametrize("agent", SPECIALIST_DIRS)
def test_dockerfile_installs_from_the_lock(agent: str) -> None:
    text = (AGENTS / agent / "Dockerfile").read_text()
    assert re.search(r"^COPY pyproject\.toml uv\.lock \./$", text, re.M), "the lock is not copied before uv sync"
    assert "RUN uv sync --frozen --no-install-project --no-dev" in text
    assert 'CMD ["uv", "run", "--frozen", "python", "agent.py"]' in text  # no re-resolve at start-up
    assert re.search(r"uv sync(?! --frozen)", text) is None


# m6-deploy D11: run as the A2A server, each specialist's INFO lines reach the log;
# the setup precedes the module's first logger.info (several run at import time).
@pytest.mark.parametrize("agent", ["brand_strategist", "copywriter", "designer", "critic", "project_manager"])
def test_specialist_logs_info_when_served(agent: str) -> None:
    src = (AGENTS / agent / "agent.py").read_text()
    setup = src.index('    logging.getLogger("ai_creative_studio").setLevel(logging.INFO)')
    guard = src.rindex('if __name__ == "__main__":', 0, setup)
    assert src.index(f'logger = logging.getLogger("ai_creative_studio.{agent}")') < guard
    assert setup < src.index("logger.info(")
    assert "level=logging.WARNING" in src[guard:setup]  # third-party loggers stay quiet


# m6-deploy D13: `COPY . .` must never ship a local venv (wrong architecture), ADK session data or secrets.
@pytest.mark.parametrize("agent", ["brand_strategist", "copywriter", "designer", "critic", "project_manager"])
def test_dockerignore_keeps_local_files_out(agent: str) -> None:
    ignored = {line.strip() for line in (AGENTS / agent / ".dockerignore").read_text().splitlines()}
    assert {".venv/", ".adk/", "__pycache__/", ".env", ".env.*"} <= ignored
