"""Lock each agent to the root uv.lock's versions (m6-deploy design D2, K25).

Every agent folder is built on its own (a Cloud Run container, or the Director's
Agent Engine package), from its own pyproject.toml. Without a lock, each build
resolves the newest matching versions, which may differ from what the tests ran on.

For each agent this script:
  1. exports the root pins (`uv export --frozen --no-hashes --no-emit-project`);
  2. copies the agent's pyproject.toml into a temporary directory and appends the
     pins as `[tool.uv] constraint-dependencies` (`uv lock` ignores UV_CONSTRAINT);
  3. runs `uv lock` there and copies the resulting uv.lock into the agent folder.

The agent's own pyproject.toml is never edited. Rerun after any dependency change:

    uv run python deploy/lock_agents.py            # all six agents
    uv run python deploy/lock_agents.py critic pm  # a subset (folder names)

tests/test_locks.py fails when an agent's lock drifts from the root lock.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "agents"
AGENT_DIRS = ("brand_strategist", "copywriter", "creative_director", "critic", "designer", "project_manager")
_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*(?:\[[^\]]*\])?)==([^\s;]+)")


def root_pins() -> list[str]:
    """`name==version` for every package in the root lock, one per package name."""
    out = subprocess.run(
        ["uv", "export", "--frozen", "--no-hashes", "--no-emit-project", "--no-header"],
        cwd=ROOT, check=True, capture_output=True, text=True,
    ).stdout
    versions: dict[str, set[str]] = {}
    for line in out.splitlines():
        match = _PIN.match(line.strip())
        if match:
            name = re.sub(r"\[.*\]", "", match.group(1))
            versions.setdefault(name, set()).add(match.group(2))
    # A package locked at two versions (per-platform markers) cannot be one constraint: leave it free.
    return [f"{name}=={next(iter(v))}" for name, v in sorted(versions.items()) if len(v) == 1]


def with_constraints(pyproject_text: str, pins: list[str]) -> str:
    if "[tool.uv]" in pyproject_text:
        raise ValueError("pyproject.toml already has a [tool.uv] table; merge the constraints by hand")
    lines = "".join(f'    "{pin}",\n' for pin in pins)
    return pyproject_text.rstrip() + "\n\n[tool.uv]\nconstraint-dependencies = [\n" + lines + "]\n"


def lock_agent(agent: str, pins: list[str]) -> Path:
    folder = AGENTS / agent
    with tempfile.TemporaryDirectory(prefix=f"lock-{agent}-") as tmp:
        work = Path(tmp)
        (work / "pyproject.toml").write_text(with_constraints((folder / "pyproject.toml").read_text(), pins))
        subprocess.run(["uv", "lock", "--quiet"], cwd=work, check=True)
        shutil.copyfile(work / "uv.lock", folder / "uv.lock")
    return folder / "uv.lock"


def main(argv: list[str] | None = None) -> int:
    names = list(argv if argv is not None else sys.argv[1:]) or list(AGENT_DIRS)
    unknown = [n for n in names if n not in AGENT_DIRS]
    if unknown:
        print(f"unknown agent folder(s): {', '.join(unknown)}; choose from {', '.join(AGENT_DIRS)}", file=sys.stderr)
        return 2
    pins = root_pins()
    print(f"root lock: {len(pins)} pinned packages")
    for agent in names:
        lock = lock_agent(agent, pins)
        print(f"  {agent:<18} {lock.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
