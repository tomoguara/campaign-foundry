"""teardown_gcp.sh resolves settings (D6 bridge, K1) and supports --dry-run, offline.

The script is copied into a temp tree so it cannot source the developer's .env,
`uv` is a shim that runs this venv's Python, and PATH has no gcloud: no cloud
call is possible. m2-brand-strategist design D12.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from campaign_foundry.config import KEY_TO_ENV

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT = REPO_ROOT / "deploy" / "teardown_gcp.sh"
BASH = shutil.which("bash") or "/bin/bash"
# Every variable config.yaml can set, plus the legacy names: the script lets shell values win,
# so a developer's exported settings (e.g. after `eval "$(… config --export)"`) must not leak in.
SCRUB = (
    *KEY_TO_ENV.values(),
    "GCP_PROJECT_ID", "PROJECT_ID", "GCP_REGION", "LOCATION", "REGION",
)


def run_teardown(tmp_path: Path, config_text: str | None, *args: str, stdin: str | None = None, **extra_env: str):
    (tmp_path / "deploy").mkdir(exist_ok=True)
    script = tmp_path / "deploy" / "teardown_gcp.sh"
    shutil.copy(SCRIPT, script)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    shim = bin_dir / "uv"  # `uv run python -m ...` -> this venv's python -m ...
    shim.write_text(f'#!/bin/sh\nshift; shift; exec "{sys.executable}" "$@"\n')
    shim.chmod(0o755)
    for tool in ("dirname", "sed", "grep", "tail"):
        if path := shutil.which(tool):
            (bin_dir / tool).symlink_to(path)

    env = {k: v for k, v in os.environ.items() if k not in SCRUB}
    env["PATH"] = str(bin_dir)
    config = tmp_path / "config.yaml"
    if config_text is not None:
        config.write_text(config_text)
    env["CFOUNDRY_CONFIG"] = str(config)
    env.update(extra_env)
    return subprocess.run(
        [BASH, str(script), *args], env=env, capture_output=True, text=True, timeout=60,
        **({"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}),
    )


CONFIG = (
    "gcp:\n  project: proj-1\n"
    "cloud_run:\n  region: europe-west4\n"
    "gcs:\n  images_bucket: gs://my-own-bucket\n"
    "agent_engine:\n  resource_name: projects/proj-1/locations/europe-west4/reasoningEngines/9\n"
)


def test_dry_run_resolves_canonical_settings(tmp_path: Path) -> None:
    result = run_teardown(tmp_path, CONFIG, "--dry-run")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    assert "Project: proj-1" in out and "Region: europe-west4" in out
    assert "Images bucket: gs://my-own-bucket kept" in out  # prefix stripped, configured name used
    assert "proj-1-campaign-images" not in out
    assert "reasoningEngines/9" in out
    assert "Dry run: nothing was deleted" in out
    assert "Continue?" not in out and "Enter your GCP Project ID" not in out


def test_dry_run_shell_value_wins(tmp_path: Path) -> None:
    result = run_teardown(tmp_path, CONFIG, "--dry-run", GOOGLE_CLOUD_PROJECT="from-shell")
    assert result.returncode == 0, result.stderr
    assert "Project: from-shell" in result.stdout


def test_dry_run_legacy_name_fallback(tmp_path: Path) -> None:
    result = run_teardown(tmp_path, "gemini:\n  model: m\n", "--dry-run", GCP_PROJECT_ID="legacy-proj")
    assert result.returncode == 0, result.stderr
    assert "Project: legacy-proj" in result.stdout
    assert "Images bucket: gs://legacy-proj-campaign-images kept" in result.stdout  # convention when no bucket is set


@pytest.mark.parametrize("config_text", [None, "gcp:\n  projekt: typo\n"])
def test_bad_config_stops_before_anything(tmp_path: Path, config_text: str | None) -> None:
    result = run_teardown(tmp_path, config_text)  # not a dry run
    assert result.returncode != 0
    assert "nothing was deleted" in result.stderr
    assert "will be deleted" not in result.stdout


def test_unknown_option_is_rejected(tmp_path: Path) -> None:
    result = run_teardown(tmp_path, CONFIG, "--yes")
    assert result.returncode == 2


# --------------------------------------------------------------------------- #
# m6-deploy tasks 5.1-5.2: the bucket is kept by default; both grants are removed
# --------------------------------------------------------------------------- #

NUMBERED = CONFIG.replace("gcp:\n  project: proj-1\n", "gcp:\n  project: proj-1\n  project_number: \"123456\"\n")


def _buckets_line(out: str) -> str:
    (line,) = [line for line in out.splitlines() if line.strip().startswith("GCS buckets:")]
    return line


def test_dry_run_keeps_the_images_bucket_by_default(tmp_path: Path) -> None:
    result = run_teardown(tmp_path, CONFIG, "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "Images bucket: gs://my-own-bucket kept" in result.stdout
    buckets = _buckets_line(result.stdout)
    assert "my-own-bucket" not in buckets
    assert "gs://proj-1-agent-staging" in buckets and "gs://run-sources-proj-1-europe-west4" in buckets


def test_dry_run_with_include_bucket_lists_it_for_deletion(tmp_path: Path) -> None:
    result = run_teardown(tmp_path, CONFIG, "--dry-run", "--include-bucket")
    assert result.returncode == 0, result.stderr
    assert "gs://my-own-bucket" in _buckets_line(result.stdout)
    assert "Images bucket: gs://my-own-bucket deleted" in result.stdout
    assert "proj-1-campaign-images" not in result.stdout


def test_dry_run_lists_both_bindings_to_remove(tmp_path: Path) -> None:
    result = run_teardown(tmp_path, NUMBERED, "--dry-run", SIGNING_SERVICE_ACCOUNT="signer@proj-1.iam.gserviceaccount.com")
    assert result.returncode == 0, result.stderr
    out = result.stdout
    section = out[out.index("IAM bindings (would remove):"):]
    assert ("roles/iam.serviceAccountTokenCreator on signer@proj-1.iam.gserviceaccount.com "
            "for service-123456@gcp-sa-aiplatform-re.iam.gserviceaccount.com") in section
    assert ("roles/storage.objectViewer on gs://my-own-bucket "
            "for service-123456@gcp-sa-aiplatform.iam.gserviceaccount.com") in section


STUB_GCLOUD = """#!/bin/sh
echo "$*" >> "$GCLOUD_LOG"
case "$*" in
  *remove-iam-policy-binding*) echo "ERROR: Policy binding with the specified principal, role, and condition not found!" >&2; exit 1 ;;
  "storage buckets describe"*) exit 0 ;;
  *describe*) exit 1 ;;
esac
exit 0
"""


def test_missing_bindings_are_reported_and_teardown_continues(tmp_path: Path) -> None:
    config = NUMBERED.replace("agent_engine:\n  resource_name: projects/proj-1/locations/europe-west4/reasoningEngines/9\n", "")
    (tmp_path / "bin").mkdir()
    gcloud = tmp_path / "bin" / "gcloud"
    gcloud.write_text(STUB_GCLOUD)
    gcloud.chmod(0o755)
    log = tmp_path / "gcloud.log"
    result = run_teardown(tmp_path, config, stdin="yes\n", GCLOUD_LOG=str(log))
    assert result.returncode == 0, result.stdout + result.stderr
    out = result.stdout
    assert out.count("Not found (already removed)") == 2
    assert "Teardown Complete" in out and "Images bucket: gs://my-own-bucket kept" in out
    calls = log.read_text().splitlines()
    removes = [c for c in calls if "remove-iam-policy-binding" in c]
    assert len(removes) == 2
    assert any("gs://my-own-bucket" in c and "service-123456@gcp-sa-aiplatform.iam" in c for c in removes)
    assert any("123456-compute@developer.gserviceaccount.com" in c and "gcp-sa-aiplatform-re" in c for c in removes)
    deleted = [c for c in calls if c.startswith("storage rm -r")]
    assert deleted == ["storage rm -r gs://proj-1-agent-staging --quiet",
                       "storage rm -r gs://run-sources-proj-1-europe-west4 --quiet"]  # the images bucket stays
    assert not any("add-iam-policy-binding" in c for c in calls)
