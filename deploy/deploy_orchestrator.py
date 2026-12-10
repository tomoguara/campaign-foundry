# Copyright 2026 Saoussen Chaabnia
# Modifications Copyright 2026 Animesh
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

#!/usr/bin/env python3
"""
Deploy the Creative Director to Vertex AI Agent Engine (m6-deploy).

    # Deploy: update the engine in config.yaml (agent_engine.id) in place, or
    # create one when none is set. --new always creates a new engine.
    uv run python deploy/deploy_orchestrator.py --action deploy [--new]

    # Send data/briefs/ecoflow.md to the deployed Director and stream the reply
    uv run python deploy/deploy_orchestrator.py --action test

    # Delete the engine (typed confirmation)
    uv run python deploy/deploy_orchestrator.py --action cleanup

Before creating or updating, the deploy grants the Reasoning Engine service agent
roles/iam.serviceAccountTokenCreator on the signing service account only, so the
deployed get_image_links can sign links (K24, design D4). Teardown removes it.
The requirements are the Director's locked dependency set (agents/creative_director/
uv.lock, pinned to the root lock by deploy/lock_agents.py; K25, design D2).
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import os
import subprocess
import sys
import time
from pathlib import Path

import vertexai
from vertexai import Client, agent_engines

# Add project root to Python path
project_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(project_root))
sys.path.insert(0, str(Path(__file__).parent))
import env_utils  # noqa: E402  (deploy/ helper; needs the path above)
from campaign_foundry.config import ConfigError, update_config_file  # noqa: E402
from campaign_foundry.model_check import require_text_model  # noqa: E402

# Load settings before the module-level reads below: .env (secrets) and
# config.yaml (settings); variables already set in the shell win (D6).
try:
    env_utils.load_env_file()
except ConfigError as exc:
    print(f"Error: {exc}")
    sys.exit(1)

# CLOUD_RUN_REGION / GCP_REGION: real GCP region for Agent Runtime and Cloud Run.
# GOOGLE_CLOUD_LOCATION may be "global" (for preview model routing) — do NOT use it here.
PROJECT_ID = os.getenv("GOOGLE_CLOUD_PROJECT") or os.getenv("PROJECT_ID", "")
LOCATION = (
    os.getenv("CLOUD_RUN_REGION")
    or os.getenv("GCP_REGION")
    or os.getenv("LOCATION")
    or os.getenv("REGION")
    or "us-central1"
)
STAGING_BUCKET = f"gs://{PROJECT_ID}-agent-staging"
DISPLAY_NAME = "Creative Director"
DIRECTOR_DIR = project_root / "agents" / "creative_director"
TEST_BRIEF = project_root / "data" / "briefs" / "ecoflow.md"

URL_VARS = ("STRATEGIST_AGENT_URL", "COPYWRITER_AGENT_URL", "DESIGNER_AGENT_URL", "CRITIC_AGENT_URL", "PM_AGENT_URL")
# telemetry.* in config.yaml (K5): all four go to Agent Engine; Cloud Run gets none.
TELEMETRY_VARS = (
    "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY",
    "OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED",
    "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
    "ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS",
)
SIGNER_ROLE = "roles/iam.serviceAccountTokenCreator"


class DeployError(Exception):
    """A deploy step failed; the message says what to do."""


def project_number() -> str:
    """The project number (env GOOGLE_CLOUD_PROJECT_NUMBER, else gcloud)."""
    return os.getenv("GOOGLE_CLOUD_PROJECT_NUMBER") or subprocess.check_output(
        ["gcloud", "projects", "describe", PROJECT_ID, "--format=value(projectNumber)"],
        text=True,
    ).strip()


def _link_expiry_hours() -> int:
    """The Director's own validator (get_image_links_tool.py), loaded by path: importing
    the creative_director package would build the whole agent."""
    spec = importlib.util.spec_from_file_location("_links", DIRECTOR_DIR / "get_image_links_tool.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.link_expiry_hours()


def signing_service_account(number: str) -> str:
    """signing_service_account from config.yaml, else the project's default compute SA."""
    return os.getenv("SIGNING_SERVICE_ACCOUNT") or f"{number}-compute@developer.gserviceaccount.com"


def reasoning_engine_agent(number: str) -> str:
    """The identity Agent Engine runs as by default (explore doc §5)."""
    return f"service-{number}@gcp-sa-aiplatform-re.iam.gserviceaccount.com"


def orchestrator_env(number: str) -> dict[str, str]:
    """The deployed Director's environment (design D3). Raises DeployError on a bad setting."""
    try:
        hours = _link_expiry_hours()
    except ValueError as exc:
        raise DeployError(str(exc)) from None
    env = {var: os.getenv(var, "") for var in URL_VARS}
    env.update({
        "GEMINI_MODEL": require_text_model(),  # K2: no fallback model
        # Agent Runtime sets GOOGLE_CLOUD_LOCATION to the deployment region, but preview
        # models need "global": override it so the Director can reach its model.
        "GOOGLE_CLOUD_LOCATION": os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
        "GOOGLE_GENAI_USE_VERTEXAI": "true",
        "IMAGE_LINK_EXPIRY_HOURS": str(hours),
        "SIGNING_SERVICE_ACCOUNT": signing_service_account(number),
    })
    # config.example.yaml ships all four as true; an unset flag keeps that default.
    env.update({var: os.getenv(var) or "true" for var in TELEMETRY_VARS})
    return env


def director_requirements() -> list[str]:
    """The Director's locked dependency set, every line pinned (design D2)."""
    lock = DIRECTOR_DIR / "uv.lock"
    if not lock.exists():
        raise DeployError(f"{lock} is missing: run `uv run python deploy/lock_agents.py`")
    out = subprocess.run(
        ["uv", "export", "--frozen", "--no-hashes", "--no-emit-project", "--no-header", "--no-dev"],
        cwd=DIRECTOR_DIR, check=True, capture_output=True, text=True,
    ).stdout
    reqs = [line.strip() for line in out.splitlines() if line.strip() and not line.lstrip().startswith(("#", "-"))]
    unpinned = [r for r in reqs if "==" not in r]
    if unpinned:
        raise DeployError(f"unpinned requirements in the Director's lock: {unpinned}")
    return reqs


class ServiceAgentMissing(DeployError):
    """The Reasoning Engine service agent does not exist yet: Google creates it with the
    project's first Agent Engine (design D4, owner D12)."""


def grant_command(number: str) -> list[str]:
    signer = signing_service_account(number)
    return [
        "gcloud", "iam", "service-accounts", "add-iam-policy-binding", signer,
        f"--project={PROJECT_ID}", f"--member=serviceAccount:{reasoning_engine_agent(number)}",
        f"--role={SIGNER_ROLE}", "--condition=None", "--quiet",
    ]


def grant_signing(number: str, run=None) -> None:
    """K24: let Agent Engine sign as the signing SA, on that SA only (design D4).

    Raises ServiceAgentMissing when the service agent does not exist yet, else DeployError.
    """
    signer = signing_service_account(number)
    member = f"serviceAccount:{reasoning_engine_agent(number)}"
    print(f"\n🔑 Granting {SIGNER_ROLE} on {signer} to {member}")
    run = run or subprocess.run  # looked up at call time, so tests can patch it
    result = run(grant_command(number), capture_output=True, text=True)
    if result.returncode != 0:
        error = result.stderr.strip()
        if reasoning_engine_agent(number) in error and "does not exist" in error:
            raise ServiceAgentMissing(f"{reasoning_engine_agent(number)} does not exist yet")
        raise DeployError(f"could not grant {SIGNER_ROLE} on {signer} to {member}:\n{error}")
    print("   ✓ granted (idempotent)")


def grant_signing_after_create(number: str, run=None, sleep=None, attempts: int = 7, delay: float = 10.0) -> None:
    """Owner D12: the first create made the service agent; grant now, waiting for it to appear.

    Raises DeployError with the exact command if it still fails (the engine already exists).
    """
    sleep = sleep or time.sleep
    for attempt in range(1, attempts + 1):
        try:
            grant_signing(number, run=run)
            return
        except ServiceAgentMissing:
            if attempt == attempts:
                break
            print(f"   service agent not visible yet; retrying in {delay:.0f}s ({attempt}/{attempts - 1})")
            sleep(delay)
    raise DeployError(
        "the engine was created, but the signing grant failed because the Reasoning Engine service agent "
        "is still not visible. Deployed image links stay unsigned until you run:\n  " + " ".join(grant_command(number))
    )


def _engine_exists(resource_name: str) -> bool:
    try:
        agent_engines.get(resource_name)
    except Exception as exc:  # google.api_core NotFound, or a 404 wrapped by the SDK
        if "NotFound" in type(exc).__name__ or "404" in str(exc) or "not found" in str(exc).lower():
            return False
        raise
    return True


def deploy_orchestrator(auto_deploy_specialists: bool = False, new: bool = False):
    """Create or update the Director's Agent Engine (design D1). Returns the resource name."""
    if auto_deploy_specialists:
        from deploy_all_specialists import deploy_all_agents

        print("\n⏳ Deploying all 5 specialist agents to Cloud Run first...")
        agent_urls = asyncio.run(deploy_all_agents(PROJECT_ID, LOCATION))
        if not agent_urls:
            raise DeployError("the specialist deploy returned no URLs; cannot deploy the Director without them")
        os.environ.update(env_utils.format_env_vars_for_orchestrator(agent_urls))

    number = project_number()
    env_vars = orchestrator_env(number)
    requirements = director_requirements()
    engine_id = os.getenv("AGENT_ENGINE_ID", "")
    resource_name = os.getenv("AGENT_ENGINE_RESOURCE_NAME") or (
        f"projects/{PROJECT_ID}/locations/{LOCATION}/reasoningEngines/{engine_id}" if engine_id else ""
    )
    update = bool(engine_id) and not new

    print("\n" + "=" * 70)
    print(f"{'UPDATING' if update else 'CREATING'}: Creative Director on Agent Engine")
    print("=" * 70)
    print(f"  Project: {PROJECT_ID}   Location: {LOCATION}   Staging: {STAGING_BUCKET}")
    print(f"  Requirements: {len(requirements)} pinned packages (agents/creative_director/uv.lock)")
    for var in URL_VARS:
        print(f"  {var}={env_vars[var] or '(not set)'}")
    print(f"  IMAGE_LINK_EXPIRY_HOURS={env_vars['IMAGE_LINK_EXPIRY_HOURS']}")
    print(f"  SIGNING_SERVICE_ACCOUNT={env_vars['SIGNING_SERVICE_ACCOUNT']}")

    vertexai.init(project=PROJECT_ID, location=LOCATION, staging_bucket=STAGING_BUCKET)
    if update and not _engine_exists(resource_name):
        raise DeployError(
            f"agent_engine.id in config.yaml names an engine that does not exist ({resource_name}). "
            "Rerun with --new to create a new one."
        )
    deferred_grant = False
    try:
        grant_signing(number)
    except ServiceAgentMissing:
        if update:
            raise
        # The project's first Agent Engine creates the service agent: grant right after it (owner D12).
        deferred_grant = True
        print("   The Reasoning Engine service agent does not exist yet (first Agent Engine in this project);")
        print("   it is created with the engine, so the grant runs right after the create.")

    sys.path.insert(0, str(project_root / "agents"))
    from creative_director.agent import root_app  # App object with compaction config

    kwargs = {
        "agent_engine": agent_engines.AdkApp(app=root_app, enable_tracing=True),
        "display_name": DISPLAY_NAME,
        "requirements": requirements,
        # extra_packages resolves relative to the working directory: run from agents/.
        "extra_packages": ["creative_director"],
        "env_vars": env_vars,
    }
    os.chdir(project_root / "agents")
    if update:
        print(f"\n⏳ Updating {resource_name} in place (the ID is kept)...")
        agent_engines.update(resource_name=resource_name, **kwargs)
        print(f"\n✅ Updated: {resource_name}")
        return resource_name

    print("\n⏳ Creating a new Agent Engine...")
    created = agent_engines.create(**kwargs)
    resource_name = created.resource_name
    engine_id = resource_name.split("/")[-1]
    print(f"\n✅ Created: {resource_name}")
    try:
        path = update_config_file({"AGENT_ENGINE_RESOURCE_NAME": resource_name, "AGENT_ENGINE_ID": engine_id})
        print(f"✓ Updated {path} with the Agent Engine resource name and ID")
    except ConfigError as exc:
        print(f"⚠️  {exc}")
        print(f'Set these in config.yaml under agent_engine:\n  resource_name: "{resource_name}"\n  id: "{engine_id}"')
    if deferred_grant:
        grant_signing_after_create(number)
    print(f"\nView in Cloud Console: https://console.cloud.google.com/vertex-ai/reasoning-engines?project={PROJECT_ID}")
    return resource_name


# =============================================================================
# TESTING
# =============================================================================


async def test_deployed_agent(resource_name: str) -> None:
    """Send the canonical brief (D4) to the deployed Director and print the reply."""
    vertexai.init(project=PROJECT_ID, location=LOCATION, staging_bucket=STAGING_BUCKET)
    remote_app = agent_engines.get(resource_name)
    print(f"✓ Connected to: {resource_name}")
    session = await remote_app.async_create_session(user_id="test_user")
    print(f"✓ Created session: {session['id']}")
    brief = TEST_BRIEF.read_text(encoding="utf-8")
    async for event in remote_app.async_stream_query(user_id="test_user", session_id=session["id"], message=brief):
        for part in event.get("content", {}).get("parts", []):
            if part.get("text") and not part.get("thought"):
                print(part["text"], end="", flush=True)
            elif part.get("function_call"):
                print(f"\n→ {part['function_call'].get('name')}")
    print("\n✓ Test complete")


# =============================================================================
# CLEANUP
# =============================================================================


def cleanup_agent_engine(resource_name: str) -> None:
    """Delete the deployed Agent Engine resource (typed confirmation)."""
    print(f"\n⚠️  This will DELETE {resource_name}")
    if input("Type yes to delete: ").lower() != "yes":
        print("Cancelled.")
        return
    Client(project=PROJECT_ID, location=LOCATION).agent_engines.delete(name=resource_name, force=True)
    print(f"✓ Deleted: {resource_name}")
    print('Clear agent_engine.resource_name and agent_engine.id in config.yaml (set them to "").')


# =============================================================================
# CLI
# =============================================================================


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deploy the Creative Director to Agent Engine")
    parser.add_argument("--action", choices=["deploy", "test", "cleanup"], default="deploy")
    parser.add_argument("--resource_name", type=str, help="For test/cleanup; defaults to agent_engine.resource_name")
    parser.add_argument("--new", action="store_true", help="Create a new engine even when agent_engine.id is set")
    parser.add_argument(
        "--auto-deploy-specialists", action="store_true",
        help="Deploy all five specialists to Cloud Run before the Director",
    )
    args = parser.parse_args(argv)

    if args.action == "deploy":
        try:
            deploy_orchestrator(auto_deploy_specialists=args.auto_deploy_specialists, new=args.new)
        except DeployError as exc:
            print(f"\n❌ {exc}")
            return 1
        return 0

    resource_name = args.resource_name or os.getenv("AGENT_ENGINE_RESOURCE_NAME")
    if not resource_name:
        print(f"ERROR: --resource_name required for {args.action}, or set agent_engine.resource_name in config.yaml")
        return 1
    if args.action == "test":
        asyncio.run(test_deployed_agent(resource_name))
    else:
        cleanup_agent_engine(resource_name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
