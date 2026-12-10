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
Deploy the five specialist agents to Cloud Run, one after another, and write their
URLs into config.yaml.

    uv run python deploy/deploy_all_specialists.py                 # all five
    uv run python deploy/deploy_all_specialists.py --only critic   # a subset

`--only` takes CLI, folder or tool names (as `cfoundry dev up`), comma-separated; only
the deployed services' URLs are written back (m6-deploy design D5). Every deploy grants
the Vertex AI service agent read access to the images bucket, so the deployed Critic's
image review can read the images (design D4, [R]); teardown removes it.
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

# Import env_utils from same directory
sys.path.insert(0, str(Path(__file__).parent))
import env_utils
from campaign_foundry.cli._common import AGENT_DIRS
from campaign_foundry.model_check import require_text_model

IMAGE_READER_ROLE = "roles/storage.objectViewer"

# Cloud Run request timeout per service, in seconds (m3-designer design D12, K10).
# The Designer's image calls retry with backoff and can outlast 300 s; 600 s equals
# the Creative Director's A2A client timeout, so a higher value would buy nothing.
DEFAULT_TIMEOUT = 300
SERVICE_TIMEOUTS = {"designer": 600}

# Agent configuration for deployment
AGENTS = [
    {
        "name": "brand-strategist",
        "dir": "brand_strategist",
        "port": 8080,
    },
    {
        "name": "copywriter",
        "dir": "copywriter",
        "port": 8080,
    },
    {
        "name": "designer",
        "dir": "designer",
        "port": 8080,
    },
    {
        "name": "critic",
        "dir": "critic",
        "port": 8080,
    },
    {
        "name": "project-manager",
        "dir": "project_manager",
        "port": 8080,
    },
]


async def run_command_async(
    cmd: list[str], cwd: Path | None = None
) -> tuple[int, str, str]:
    """
    Run a command asynchronously

    Args:
        cmd: Command as list of strings
        cwd: Working directory for command

    Returns:
        Tuple of (returncode, stdout, stderr)
    """
    process = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, cwd=cwd
    )

    try:
        stdout, stderr = await process.communicate()
        return process.returncode, stdout.decode(), stderr.decode()
    except asyncio.CancelledError:
        process.terminate()
        await process.wait()
        raise


async def _add_secret_version(
    secret_id: str, value: str, project_id: str
) -> tuple[int, str, str]:
    """Add a version to an existing Secret Manager secret, passing the value via stdin."""
    process = await asyncio.create_subprocess_exec(
        "gcloud", "secrets", "versions", "add", secret_id,
        "--data-file=-",
        f"--project={project_id}",
        "--quiet",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await process.communicate(input=value.encode())
        return process.returncode, stdout.decode(), stderr.decode()
    except asyncio.CancelledError:
        process.terminate()
        await process.wait()
        raise


# The three Notion secrets and their Secret Manager IDs: stored all or none (K18,
# m5-project-manager D18), the same rule the agent applies.
NOTION_SECRETS = {
    "NOTION_TOKEN": "notion-token",
    "NOTION_PROJECT_DATABASE_ID": "notion-project-db-id",
    "NOTION_TASKS_DATABASE_ID": "notion-tasks-db-id",
}
# The two data source names: plain settings, forwarded to project-manager only (D18).
NOTION_NAMES = ("NOTION_PROJECTS_DATA_SOURCE", "NOTION_TASKS_DATA_SOURCE")


def missing_notion_secrets() -> list[str]:
    """The Notion secret variables that are not set (names only, never values)."""
    return [name for name in NOTION_SECRETS if not os.getenv(name)]


async def setup_notion_secrets(project_id: str) -> dict[str, str]:
    """
    Store Notion credentials in Secret Manager, only when all three are set (K18).
    Creates each secret if it doesn't exist, then adds a new version.

    Returns:
        {ENV_VAR_NAME: "secret-id:latest"} for --set-secrets,
        or empty dict if any Notion credential is missing.
    """
    if missing_notion_secrets():
        return {}

    credentials = {env_var: (secret_id, os.environ[env_var]) for env_var, secret_id in NOTION_SECRETS.items()}

    secret_refs = {}
    for env_var, (secret_id, value) in credentials.items():
        # Create secret (idempotent - ALREADY_EXISTS is not an error)
        await run_command_async([
            "gcloud", "secrets", "create", secret_id,
            f"--project={project_id}",
            "--replication-policy=automatic",
            "--quiet",
        ])
        # Add new version with the credential value
        returncode, _, stderr = await _add_secret_version(secret_id, value, project_id)
        if returncode == 0:
            secret_refs[env_var] = f"{secret_id}:latest"
            print(f"   ✓ {secret_id} stored in Secret Manager")
        else:
            print(f"   Warning: Could not store {secret_id}: {stderr.strip()}")

    return secret_refs


async def grant_pm_secret_access(project_id: str, secret_refs: dict[str, str]) -> None:
    """
    Grant the Project Manager Cloud Run service account
    roles/secretmanager.secretAccessor on each Notion secret.
    Uses the default Compute Engine SA (Cloud Run default).
    """
    if not secret_refs:
        return

    _, project_number, _ = await run_command_async([
        "gcloud", "projects", "describe", project_id,
        "--format=value(projectNumber)",
    ])
    sa_email = f"{project_number.strip()}-compute@developer.gserviceaccount.com"
    print(f"   Granting Secret Manager access to {sa_email}...")

    for _, secret_path in secret_refs.items():
        secret_id = secret_path.split(":")[0]
        returncode, _, stderr = await run_command_async([
            "gcloud", "secrets", "add-iam-policy-binding", secret_id,
            f"--member=serviceAccount:{sa_email}",
            "--role=roles/secretmanager.secretAccessor",
            f"--project={project_id}",
            "--quiet",
        ])
        if returncode == 0:
            print(f"   ✓ Access granted to {secret_id}")
        else:
            print(f"   Warning: Could not grant access to {secret_id}: {stderr.strip()}")


async def deploy_single_agent(
    agent_config: dict, project_id: str, region: str
) -> str | None:
    """
    Deploy a single agent to Cloud Run

    Args:
        agent_config: Agent configuration dict
        project_id: GCP project ID
        region: GCP region

    Returns:
        Agent URL or None if deployment failed
    """
    name = agent_config["name"]
    agent_dir = agent_config["dir"]

    print(f"🚀 Deploying {name}...")

    # Build Cloud Run deployment command
    agent_path = Path(__file__).parent.parent / "agents" / agent_dir

    # Build environment variables
    # GOOGLE_CLOUD_LOCATION controls model routing - may be "global" for preview
    # models. Read from env rather than using the Cloud Run deployment region.
    gemini_model = require_text_model()  # K2: checked at load_env_file too
    model_location = os.getenv("GOOGLE_CLOUD_LOCATION", "global")
    env_vars = (
        f"GOOGLE_GENAI_USE_VERTEXAI=true,"
        f"GOOGLE_CLOUD_PROJECT={project_id},"
        f"GOOGLE_CLOUD_LOCATION={model_location},"
        f"GEMINI_MODEL={gemini_model}"
    )

    # Add GCS bucket for image generation/review agents
    gcs_bucket = os.getenv("GCS_IMAGES_BUCKET", "")
    if gcs_bucket and name in ("designer", "critic"):
        print(f"   Adding GCS_IMAGES_BUCKET to {name}...")
        env_vars += f",GCS_IMAGES_BUCKET={gcs_bucket}"

    # Pass image model override to designer
    gemini_image_model = os.getenv("GEMINI_IMAGE_MODEL", "")
    if gemini_image_model and name == "designer":
        env_vars += f",GEMINI_IMAGE_MODEL={gemini_image_model}"

    # Store Notion credentials in Secret Manager for project-manager: all three or none (K18)
    secret_refs: dict[str, str] = {}
    if name == "project-manager":
        missing = missing_notion_secrets()
        if not missing:
            print(f"   Storing Notion credentials in Secret Manager...")
            secret_refs = await setup_notion_secrets(project_id)
            if secret_refs:
                # Grant SA access before deploy so the service starts cleanly
                await grant_pm_secret_access(project_id, secret_refs)
        elif len(missing) == len(NOTION_SECRETS):
            print(f"   Notion not configured - {name} will work without Notion integration")
        else:
            print(
                f"   Warning: Notion partly configured, missing {', '.join(missing)}"
                f" - no Notion secret stored; {name} will work without Notion integration"
            )
        # The data source names are plain settings (not secrets), for this service only
        for env_name in NOTION_NAMES:
            if os.getenv(env_name):
                env_vars += f",{env_name}={os.environ[env_name]}"

    cmd = [
        "gcloud",
        "run",
        "deploy",
        name,
        "--source=.",
        "--port=8080",
        "--platform=managed",
        f"--region={region}",
        f"--project={project_id}",
        "--allow-unauthenticated",  # Allow public access to agent cards
        f"--set-env-vars={env_vars}",
        "--memory=1Gi",
        "--cpu=1",
        f"--timeout={SERVICE_TIMEOUTS.get(name, DEFAULT_TIMEOUT)}",
        "--max-instances=10",
        "--min-instances=0",
        "--quiet",
    ]
    if secret_refs:
        secrets_flag = ",".join(f"{k}={v}" for k, v in secret_refs.items())
        cmd.append(f"--set-secrets={secrets_flag}")

    # Run deployment
    try:
        returncode, stdout, stderr = await run_command_async(cmd, cwd=agent_path)
    except Exception as e:
        print(f"❌ Failed to deploy {name}: {e}")
        return None

    if returncode != 0:
        print(f"❌ Failed to deploy {name}")
        print(f"   Error: {stderr}")
        return None

    print(f"✓ {name} deployed successfully")

    # Get service URL
    url = await get_service_url(name, project_id, region)

    if url:
        # Update A2A configuration
        await update_agent_a2a_config(name, url, project_id, region)

    # Grant Designer SA write access to the GCS images bucket
    if name == "designer" and url and os.getenv("GCS_IMAGES_BUCKET"):
        await grant_designer_gcs_access(name, project_id, region)

    return url


async def get_service_url(
    service_name: str, project_id: str, region: str
) -> str | None:
    """
    Get Cloud Run service URL after deployment

    Args:
        service_name: Name of the Cloud Run service
        project_id: GCP project ID
        region: GCP region

    Returns:
        Service URL or None if not found
    """
    cmd = [
        "gcloud",
        "run",
        "services",
        "describe",
        service_name,
        "--platform=managed",
        f"--region={region}",
        f"--project={project_id}",
        "--format=value(status.url)",
    ]

    returncode, stdout, stderr = await run_command_async(cmd)

    if returncode != 0:
        print(f"   Warning: Could not get URL for {service_name}")
        return None

    url = stdout.strip()
    print(f"   URL: {url}")
    return url


async def update_agent_a2a_config(
    service_name: str, url: str, project_id: str, region: str
) -> None:
    """
    Update deployed agent with A2A configuration (PUBLIC_HOST, PORT, PROTOCOL).
    Notion credentials are handled via Secret Manager at deploy time, not here.

    Args:
        service_name: Name of the Cloud Run service
        url: Service URL
        project_id: GCP project ID
        region: GCP region
    """
    # Extract PUBLIC_HOST from URL (remove https:// and trailing path)
    public_host = url.replace("https://", "").replace("http://", "").split("/")[0]

    print(f"   Updating A2A config for {service_name}...")

    # Build environment variables update
    env_vars_update = f"PUBLIC_HOST={public_host},PUBLIC_PORT=443,PROTOCOL=https"

    cmd = [
        "gcloud",
        "run",
        "services",
        "update",
        service_name,
        "--platform=managed",
        f"--region={region}",
        f"--project={project_id}",
        f"--update-env-vars={env_vars_update}",
        "--quiet",
    ]

    returncode, stdout, stderr = await run_command_async(cmd)

    if returncode == 0:
        print(f"   ✓ A2A config updated for {service_name}")
    else:
        print(f"   Warning: Could not update A2A config for {service_name}: {stderr}")


async def grant_designer_gcs_access(
    service_name: str, project_id: str, region: str
) -> None:
    """
    Grant the Designer Cloud Run service account storage.objectCreator on GCS bucket.
    Called automatically after designer deployment when GCS_IMAGES_BUCKET is set.
    """
    bucket = os.getenv("GCS_IMAGES_BUCKET")
    if not bucket:
        return

    print(f"   Granting GCS write access to {service_name} service account...")

    # Retrieve the service account email used by the Cloud Run service
    _, sa_email, _ = await run_command_async([
        "gcloud", "run", "services", "describe", service_name,
        "--platform=managed",
        f"--region={region}",
        f"--project={project_id}",
        "--format=value(spec.template.spec.serviceAccountName)",
    ])
    sa_email = sa_email.strip()

    # Fall back to compute default SA if no custom SA is configured
    if not sa_email:
        _, project_number, _ = await run_command_async([
            "gcloud", "projects", "describe", project_id,
            "--format=value(projectNumber)",
        ])
        sa_email = f"{project_number.strip()}-compute@developer.gserviceaccount.com"

    returncode, _, stderr = await run_command_async([
        "gcloud", "storage", "buckets", "add-iam-policy-binding",
        f"gs://{bucket}",
        f"--member=serviceAccount:{sa_email}",
        "--role=roles/storage.objectCreator",
        f"--project={project_id}",
    ])

    if returncode == 0:
        print(f"   ✓ GCS access granted to {sa_email}")
    else:
        print(f"   Warning: Could not grant GCS access: {stderr.strip()}")


def select_agents(only: str | None) -> list[dict]:
    """The AGENTS entries named by --only (CLI, folder or tool names), in pipeline order.

    Raises ValueError naming an unknown name. No name means all five.
    """
    import typer

    from campaign_foundry.cli.dev import resolve_names

    try:
        names = resolve_names(only)
    except typer.BadParameter as exc:
        raise ValueError(exc.message) from None
    dirs = {AGENT_DIRS[name] for name in names}
    return [agent for agent in AGENTS if agent["dir"] in dirs]


def vertex_service_agent(project_number: str) -> str:
    """The identity Gemini reads gs:// URIs as (m4-critic D24)."""
    return f"service-{project_number}@gcp-sa-aiplatform.iam.gserviceaccount.com"


async def grant_critic_image_read(project_id: str) -> None:
    """[R]: the Vertex AI service agent may read the images bucket (bucket only).

    Raises RuntimeError when the grant fails, so nothing is deployed without it.
    """
    bucket = (os.getenv("GCS_IMAGES_BUCKET") or "").removeprefix("gs://")
    if not bucket:
        print("   Warning: gcs.images_bucket is not set; the deployed Critic cannot read images")
        return
    returncode, project_number, stderr = await run_command_async([
        "gcloud", "projects", "describe", project_id, "--format=value(projectNumber)",
    ])
    if returncode != 0 or not project_number.strip():
        raise RuntimeError(f"could not read the project number of {project_id}: {stderr.strip()}")
    member = f"serviceAccount:{vertex_service_agent(project_number.strip())}"
    print(f"🔑 Granting {IMAGE_READER_ROLE} on gs://{bucket} to {member}")
    returncode, _, stderr = await run_command_async([
        "gcloud", "storage", "buckets", "add-iam-policy-binding", f"gs://{bucket}",
        f"--member={member}", f"--role={IMAGE_READER_ROLE}", f"--project={project_id}",
    ])
    if returncode != 0:
        raise RuntimeError(f"could not grant {IMAGE_READER_ROLE} on gs://{bucket} to {member}: {stderr.strip()}")
    print("   ✓ granted (idempotent)\n")


async def deploy_all_agents(project_id: str, region: str, agents: list[dict] | None = None) -> dict[str, str]:
    """
    Deploy the agents sequentially and collect their URLs (all five by default).
    Sequential deployment avoids Cloud Build polling quota (60 req/min/user).
    """
    agents = AGENTS if agents is None else agents
    print("\n" + "=" * 70)
    print("Deploying all specialist agents to Cloud Run (sequential)")
    print("=" * 70 + "\n")

    # Pre-create the Artifact Registry repository
    print("⏳ Pre-creating Artifact Registry repository...")
    _, _, ar_err = await run_command_async([
        "gcloud", "artifacts", "repositories", "create", "cloud-run-source-deploy",
        "--repository-format=docker",
        f"--location={region}",
        f"--project={project_id}",
        "--quiet",
    ])
    if ar_err and "ALREADY_EXISTS" not in ar_err:
        print(f"   Warning: {ar_err.strip()}")
    else:
        print("   ✓ Artifact Registry repository ready\n")

    await grant_critic_image_read(project_id)

    agent_urls = {}
    failed = []

    for i, agent in enumerate(agents, 1):
        print(f"[{i}/{len(agents)}] ", end="", flush=True)
        try:
            url = await deploy_single_agent(agent, project_id, region)
            if url:
                agent_urls[agent["name"]] = url
            else:
                failed.append(agent["name"])
        except Exception as e:
            print(f"⚠️  {agent['name']} raised an error: {e}")
            failed.append(agent["name"])

    print("\n" + "=" * 70)
    print(f"Deployment complete: {len(agent_urls)}/{len(agents)} agents deployed")
    print("=" * 70)

    if agent_urls:
        print("\nDeployed:")
        for name, url in agent_urls.items():
            print(f"  ✓ {name}: {url}")

    if failed:
        print("\nFailed (re-run to retry):")
        for name in failed:
            print(f"  ❌ {name}")

    print()
    return agent_urls


async def main_async(argv: list[str] | None = None):
    """Async main function"""
    parser = argparse.ArgumentParser(description="Deploy the specialist agents to Cloud Run")
    parser.add_argument("--only", help="Comma-separated specialists to deploy (CLI, folder or tool names)")
    args = parser.parse_args([] if argv is None else argv)
    try:
        agents = select_agents(args.only)
    except ValueError as exc:
        print(f"Error: {exc}")
        sys.exit(2)

    print("Multi-Agent Cloud Run Deployment\n")

    # Load settings: .env (secrets) and config.yaml (settings), shell wins (D6)
    try:
        config = env_utils.load_env_file()
    except env_utils.ConfigError as e:
        print(f"Error: {e}")
        sys.exit(1)

    try:
        env_utils.validate_required_vars(config)
    except ValueError as e:
        print(f"Error: {e}")
        print("\nPlease set these in config.yaml:")
        print("  gcp.project       - Your Google Cloud project ID")
        print("  cloud_run.region  - Deployment region (default: us-central1)")
        sys.exit(1)

    project_id = config["PROJECT_ID"]
    region = config["REGION"]

    print(f"Project: {project_id}")
    print(f"Region: {region}\n")

    # Check if gcloud is installed
    try:
        returncode, _, _ = await run_command_async(["gcloud", "version"])
        if returncode != 0:
            raise FileNotFoundError
    except FileNotFoundError:
        print("Error: gcloud CLI not found")
        print("Please install from: https://cloud.google.com/sdk/docs/install")
        sys.exit(1)

    # Deploy all agents
    try:
        agent_urls = await deploy_all_agents(project_id, region, agents)

        if not agent_urls:
            print("\n❌ No agents were deployed successfully")
            sys.exit(1)

        # Write the Cloud Run URLs into config.yaml in place (comments kept)
        written = env_utils.update_config_with_urls(agent_urls)

        if written:
            print("\n  URLs written to config.yaml (agent_urls)")
        missing = [agent["name"] for agent in agents if agent["name"] not in agent_urls]
        if missing:
            # m6-deploy D14: a partial deploy is a failure; the deployed URLs are still written above.
            print(f"\n❌ Not deployed: {', '.join(missing)} (re-run with --only to retry)")
            sys.exit(1)
        print("\n✓ All specialist agents are ready!")

        return agent_urls

    except Exception as e:
        print(f"\n❌ Error during deployment: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


def main(argv: list[str] | None = None):
    """Main entry point"""
    try:
        return asyncio.run(main_async(sys.argv[1:] if argv is None else argv))
    except KeyboardInterrupt:
        print("\n\nDeployment interrupted. Already-deployed agents were not affected.")
        print("Re-run the script to deploy the remaining agents.")
        sys.exit(1)


if __name__ == "__main__":
    main()
