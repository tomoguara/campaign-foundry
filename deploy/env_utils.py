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

"""
Environment utilities for multi-agent deployment
Provides shared functions for loading, validating, and formatting environment variables
"""

import os
from pathlib import Path

from campaign_foundry.config import (
    SETUP_HINT,
    ConfigError,
    find_config_file,
    load_settings,
    update_config_file,
)
from campaign_foundry.model_check import require_text_model

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def load_env_file(start: Path | None = None) -> dict[str, str]:
    """
    Load settings (D6) and return the deploy configuration.

    Fills os.environ from .env (secrets) and config.yaml (settings), never
    overriding variables already set, then resolves the canonical names first
    and the legacy names as fallbacks.

    Args:
        start: Directory to search upwards from for .env and config.yaml
               (default: the project root). $CFOUNDRY_CONFIG overrides config.yaml.

    Returns:
        Dict with environment configuration

    Raises:
        ConfigError: config.yaml is missing, malformed, or has an unknown key
    """
    start = start or PROJECT_ROOT
    if find_config_file(start) is None:
        raise ConfigError(f"config.yaml not found: {SETUP_HINT}")
    load_settings(start)
    try:
        gemini_model = require_text_model()  # K2: no fallback model
    except RuntimeError as exc:
        raise ConfigError(str(exc)) from None

    # Support both naming conventions
    project_id = (
        os.getenv("GOOGLE_CLOUD_PROJECT")
        or os.getenv("GCP_PROJECT_ID")
        or os.getenv("PROJECT_ID")
    )
    # CLOUD_RUN_REGION is the Cloud Run deployment region (must be a real GCP region).
    # GOOGLE_CLOUD_LOCATION may be set to "global" for models only available globally —
    # keep them separate so model routing and Cloud Run region don't conflict.
    region = (
        os.getenv("CLOUD_RUN_REGION")
        or os.getenv("GCP_REGION")
        or os.getenv("LOCATION")
        or "us-central1"
    )

    return {
        "PROJECT_ID": project_id,
        "REGION": region,
        "GOOGLE_API_KEY": os.getenv("GOOGLE_API_KEY"),
        "GEMINI_MODEL": gemini_model,
    }


def validate_required_vars(config: dict[str, str]) -> bool:
    """
    Validate required environment variables are set

    Args:
        config: Dictionary of environment variables

    Returns:
        True if all required variables are present

    Raises:
        ValueError: If any required variable is missing
    """
    required = ["PROJECT_ID", "REGION"]
    missing = [key for key in required if not config.get(key)]

    if missing:
        raise ValueError(
            f"Missing required environment variables: {', '.join(missing)}"
        )

    return True


def format_env_vars_for_orchestrator(agent_urls: dict[str, str]) -> dict[str, str]:
    """
    Format agent URLs as environment variables for orchestrator deployment

    Args:
        agent_urls: Dict mapping agent names to their Cloud Run URLs
                   e.g., {"brand-strategist": "https://...", "copywriter": "https://..."}

    Returns:
        Dict with standardized environment variable names for orchestrator
    """
    return {
        "STRATEGIST_AGENT_URL": agent_urls.get("brand-strategist", ""),
        "COPYWRITER_AGENT_URL": agent_urls.get("copywriter", ""),
        "DESIGNER_AGENT_URL": agent_urls.get("designer", ""),
        "CRITIC_AGENT_URL": agent_urls.get("critic", ""),
        "PM_AGENT_URL": agent_urls.get("project-manager", ""),
    }


def get_agent_name_mapping() -> dict[str, str]:
    """
    Get mapping between service names and environment variable keys

    Returns:
        Dict mapping service names to env var keys
    """
    return {
        "brand-strategist": "STRATEGIST_AGENT_URL",
        "copywriter": "COPYWRITER_AGENT_URL",
        "designer": "DESIGNER_AGENT_URL",
        "critic": "CRITIC_AGENT_URL",
        "project-manager": "PM_AGENT_URL",
    }


def update_config_with_urls(agent_urls: dict[str, str]) -> bool:
    """
    Write the deployed agent URLs into config.yaml in place (D6), keeping every
    comment and other line. Empty URLs are not written.

    Args:
        agent_urls: Dict mapping agent service names to URLs

    Returns:
        True if config.yaml was updated; False if the values must be set by hand
        (the reason and the values are printed)
    """
    values = {k: v for k, v in format_env_vars_for_orchestrator(agent_urls).items() if v}
    if not values:
        return False
    try:
        path = update_config_file(values)
    except ConfigError as exc:
        print(f"⚠️  {exc}")
        return False
    print(f"✓ Updated agent URLs in {path}")
    return True


if __name__ == "__main__":
    # Test the utilities
    print("Testing environment utilities...")

    config = load_env_file()
    print(f"\nLoaded config: {config}")

    try:
        validate_required_vars(config)
        print("✓ All required variables present")
    except ValueError as e:
        print(f"✗ Validation failed: {e}")

    # Test URL formatting
    test_urls = {
        "brand-strategist": "https://brand-strategist-123.us-central1.run.app",
        "copywriter": "https://copywriter-123.us-central1.run.app",
        "designer": "https://designer-123.us-central1.run.app",
        "critic": "https://critic-123.us-central1.run.app",
        "project-manager": "https://project-manager-123.us-central1.run.app",
    }

    env_vars = format_env_vars_for_orchestrator(test_urls)
    print("\nFormatted environment variables:")
    for key, value in env_vars.items():
        print(f"  {key}={value}")
