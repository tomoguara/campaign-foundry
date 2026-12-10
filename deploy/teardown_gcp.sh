#!/bin/bash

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

# Teardown script for AI Creative Studio
# Deletes the Cloud Run services and the Agent Engine resource, and removes the deploy grants
#
# Usage: bash deploy/teardown_gcp.sh [--dry-run] [--include-bucket]
#   --dry-run         print what would be deleted, then exit without deleting or asking
#   --include-bucket  also delete the images bucket (kept by default, with its images)
#
# Settings (D6): secrets from .env, settings from config.yaml via the export
# bridge. Variables already set in the shell win (--keep-set).

set -e

DRY_RUN=false
INCLUDE_BUCKET=false
for arg in "$@"; do
    case "$arg" in
        --dry-run) DRY_RUN=true ;;
        --include-bucket) INCLUDE_BUCKET=true ;;
        -h|--help) sed -n '18,27p' "$0"; exit 0 ;;
        *) echo "Unknown option: $arg (use --dry-run, --include-bucket or --help)" >&2; exit 2 ;;
    esac
done

# Color codes
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"

# Secrets: .env, if present
ENV_FILE="$ROOT_DIR/.env"
if [ -f "$ENV_FILE" ]; then
    set -a
    source "$ENV_FILE"
    set +a
fi

# Settings: config.yaml through the export bridge; already-set variables win.
# A missing or invalid config.yaml stops the teardown before anything is deleted.
if ! CFG_EXPORTS="$(cd "$ROOT_DIR" && uv run python -m campaign_foundry.config --export --keep-set)"; then
    echo -e "${RED}Error: cannot read config.yaml (see the message above); nothing was deleted${NC}" >&2
    exit 1
fi
eval "$CFG_EXPORTS"

# K1: canonical names first, legacy names as fallbacks
PROJECT_ID="${GOOGLE_CLOUD_PROJECT:-${GCP_PROJECT_ID:-${PROJECT_ID:-}}}"
REGION="${CLOUD_RUN_REGION:-${GCP_REGION:-${LOCATION:-us-central1}}}"
AGENT_ENGINE_RESOURCE_NAME="${AGENT_ENGINE_RESOURCE_NAME:-}"

echo -e "${RED}=== AI Creative Studio — GCP Teardown ===${NC}\n"

# Prompt for project ID if not set (never in a dry run)
if [ -z "$PROJECT_ID" ] && [ "$DRY_RUN" != true ]; then
    echo -e "${YELLOW}Enter your GCP Project ID:${NC}"
    read -r PROJECT_ID
fi

if [ -z "$PROJECT_ID" ]; then
    echo -e "${RED}Error: Project ID is required (gcp.project in config.yaml)${NC}"
    exit 1
fi

IMAGES_BUCKET="${GCS_IMAGES_BUCKET:-${PROJECT_ID}-campaign-images}"
IMAGES_BUCKET="${IMAGES_BUCKET#gs://}"
BUCKETS="gs://${PROJECT_ID}-agent-staging gs://run-sources-${PROJECT_ID}-${REGION}"
if [ "$INCLUDE_BUCKET" = true ]; then
    BUCKETS="gs://${IMAGES_BUCKET} $BUCKETS"
fi

# The two grants the deploys add (m6-deploy D4): [Q] on the signing SA, [R] on the bucket.
# The project number comes from config.yaml if set; gcloud is asked only in a real run.
PROJECT_NUMBER="${GOOGLE_CLOUD_PROJECT_NUMBER:-}"
NUMBER_SHOWN="${PROJECT_NUMBER:-<project number>}"
signer() { echo "${SIGNING_SERVICE_ACCOUNT:-$1-compute@developer.gserviceaccount.com}"; }
re_agent() { echo "service-$1@gcp-sa-aiplatform-re.iam.gserviceaccount.com"; }
vertex_agent() { echo "service-$1@gcp-sa-aiplatform.iam.gserviceaccount.com"; }

echo -e "Project: $PROJECT_ID   Region: $REGION\n"
echo -e "${YELLOW}The following resources will be deleted:${NC}"
echo -e "  Cloud Run services: brand-strategist, copywriter, designer, critic, project-manager"
echo -e "  Artifact Registry: cloud-run-source-deploy ($REGION)"
echo -e "  GCS buckets: ${BUCKETS// /, }"
if [ "$INCLUDE_BUCKET" = true ]; then
    echo -e "  Images bucket: gs://${IMAGES_BUCKET} deleted, with its images (--include-bucket)"
else
    echo -e "  Images bucket: gs://${IMAGES_BUCKET} kept, with its images (add --include-bucket to delete it)"
fi
echo -e "  IAM bindings (would remove):"
echo -e "    roles/iam.serviceAccountTokenCreator on $(signer "$NUMBER_SHOWN") for $(re_agent "$NUMBER_SHOWN")"
echo -e "    roles/storage.objectViewer on gs://${IMAGES_BUCKET} for $(vertex_agent "$NUMBER_SHOWN")"
echo -e "  Secret Manager secrets: notion-token, notion-project-db-id, notion-tasks-db-id (if they exist)"
if [ -n "$AGENT_ENGINE_RESOURCE_NAME" ]; then
    echo -e "  Agent Engine: $AGENT_ENGINE_RESOURCE_NAME"
else
    echo -e "  Agent Engine: (AGENT_ENGINE_RESOURCE_NAME not set — will be skipped)"
fi

if [ "$DRY_RUN" = true ]; then
    echo -e "\n${GREEN}Dry run: nothing was deleted${NC}"
    exit 0
fi

# Validate gcloud
if ! command -v gcloud &>/dev/null; then
    echo -e "${RED}Error: gcloud CLI is not installed${NC}"
    exit 1
fi

echo -e "\n${RED}This action cannot be undone!${NC}"
echo -e "${YELLOW}Continue? (yes/no):${NC}"
read -r CONFIRM

if [ "$CONFIRM" != "yes" ]; then
    echo -e "${GREEN}Teardown cancelled${NC}"
    exit 0
fi

gcloud config set project "$PROJECT_ID" --quiet

# ─── Remove the deploy grants (before the bucket can go) ─────────────────────
echo -e "\n${YELLOW}Removing the deploy IAM bindings...${NC}"

if [ -z "$PROJECT_NUMBER" ]; then
    PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)' 2>/dev/null || true)"
fi

# remove_binding <label> <gcloud args...>: "not found" means already removed; never stops teardown.
remove_binding() {
    local label="$1"; shift
    local out
    if out="$(gcloud "$@" --quiet 2>&1)"; then
        echo -e "  ${GREEN}✓ Removed: $label${NC}"
    elif echo "$out" | grep -qi "not found\|does not exist\|NOT_FOUND"; then
        echo -e "  ${YELLOW}Not found (already removed): $label${NC}"
    else
        echo -e "  ${YELLOW}Warning: could not remove $label: $(echo "$out" | tail -n 1)${NC}"
    fi
}

if [ -z "$PROJECT_NUMBER" ]; then
    echo -e "  ${YELLOW}Warning: project number unknown (set gcp.project_number) — bindings NOT removed${NC}"
else
    remove_binding "roles/iam.serviceAccountTokenCreator on $(signer "$PROJECT_NUMBER")" \
        iam service-accounts remove-iam-policy-binding "$(signer "$PROJECT_NUMBER")" \
        --project="$PROJECT_ID" \
        --member="serviceAccount:$(re_agent "$PROJECT_NUMBER")" \
        --role=roles/iam.serviceAccountTokenCreator
    remove_binding "roles/storage.objectViewer on gs://${IMAGES_BUCKET}" \
        storage buckets remove-iam-policy-binding "gs://${IMAGES_BUCKET}" \
        --project="$PROJECT_ID" \
        --member="serviceAccount:$(vertex_agent "$PROJECT_NUMBER")" \
        --role=roles/storage.objectViewer
fi

# ─── Delete Cloud Run services ────────────────────────────────────────────────
echo -e "\n${YELLOW}Deleting Cloud Run services...${NC}"

for SVC in brand-strategist copywriter designer critic project-manager; do
    if gcloud run services describe "$SVC" \
        --region="$REGION" \
        --project="$PROJECT_ID" &>/dev/null; then
        gcloud run services delete "$SVC" \
            --region="$REGION" \
            --project="$PROJECT_ID" \
            --quiet
        echo -e "  ${GREEN}✓ Deleted: $SVC${NC}"
    else
        echo -e "  ${YELLOW}Not found, skipping: $SVC${NC}"
    fi
done

# ─── Delete Agent Engine ───────────────────────────────────────────────────────
echo -e "\n${YELLOW}Deleting Agent Engine...${NC}"

if [ -z "$AGENT_ENGINE_RESOURCE_NAME" ]; then
    echo -e "  ${YELLOW}AGENT_ENGINE_RESOURCE_NAME not set — skipping Agent Engine deletion${NC}"
else
    # The project's own environment (uv), which has vertexai; the system python3
    # may not, and the delete would then be skipped silently.
    (cd "$ROOT_DIR" && TEARDOWN_PROJECT="$PROJECT_ID" TEARDOWN_REGION="$REGION" uv run python - <<'PYEOF'
import os, sys
try:
    import vertexai
except ImportError:
    print("  Warning: vertexai not installed in the project environment (run: uv sync) — Agent Engine NOT deleted")
    sys.exit(0)

env = os.environ.get
# K1: the shell's resolved values (they include a project typed at the prompt),
# then canonical names, then legacy names
project  = env("TEARDOWN_PROJECT") or env("GOOGLE_CLOUD_PROJECT") or env("GCP_PROJECT_ID") or env("PROJECT_ID", "")
location = env("TEARDOWN_REGION") or env("CLOUD_RUN_REGION") or env("GCP_REGION") or env("LOCATION", "us-central1")
resource = os.environ.get("AGENT_ENGINE_RESOURCE_NAME", "")

if not resource:
    print("  AGENT_ENGINE_RESOURCE_NAME not set — skipping")
    sys.exit(0)

try:
    client = vertexai.Client(project=project, location=location)
    client.agent_engines.delete(name=resource, force=True)
    print(f"  ✓ Agent Engine deleted: {resource}")
except Exception as e:
    print(f"  Warning: could not delete Agent Engine: {e}")
    print(f"  Delete manually: https://console.cloud.google.com/vertex-ai/reasoning-engines?project={project}")
PYEOF
    )
fi

# ─── Delete Artifact Registry repository ─────────────────────────────────────
echo -e "\n${YELLOW}Deleting Artifact Registry repository...${NC}"

if gcloud artifacts repositories describe cloud-run-source-deploy \
    --location="$REGION" \
    --project="$PROJECT_ID" &>/dev/null; then
    gcloud artifacts repositories delete cloud-run-source-deploy \
        --location="$REGION" \
        --project="$PROJECT_ID" \
        --quiet
    echo -e "  ${GREEN}✓ Deleted: cloud-run-source-deploy${NC}"
else
    echo -e "  ${YELLOW}Not found, skipping: cloud-run-source-deploy${NC}"
fi

# ─── Delete GCS buckets ───────────────────────────────────────────────────────
echo -e "\n${YELLOW}Deleting GCS buckets...${NC}"

for BUCKET in $BUCKETS; do
    if gcloud storage buckets describe "$BUCKET" --project="$PROJECT_ID" &>/dev/null; then
        gcloud storage rm -r "$BUCKET" --quiet
        echo -e "  ${GREEN}✓ Deleted: $BUCKET${NC}"
    else
        echo -e "  ${YELLOW}Not found, skipping: $BUCKET${NC}"
    fi
done

# ─── Delete Secret Manager secrets ───────────────────────────────────────────
echo -e "\n${YELLOW}Deleting Secret Manager secrets (Notion credentials)...${NC}"

for SECRET in notion-token notion-project-db-id notion-tasks-db-id; do
    if gcloud secrets describe "$SECRET" --project="$PROJECT_ID" &>/dev/null; then
        gcloud secrets delete "$SECRET" --project="$PROJECT_ID" --quiet
        echo -e "  ${GREEN}✓ Deleted: $SECRET${NC}"
    else
        echo -e "  ${YELLOW}Not found, skipping: $SECRET${NC}"
    fi
done

# ─── Summary ──────────────────────────────────────────────────────────────────
echo -e "\n${GREEN}=== Teardown Complete ===${NC}"
if [ "$INCLUDE_BUCKET" = true ]; then
    echo -e "Images bucket: gs://${IMAGES_BUCKET} deleted"
else
    echo -e "Images bucket: gs://${IMAGES_BUCKET} kept (delete it with --include-bucket)"
fi
echo -e "\nVerify everything is removed:"
echo -e "  gcloud run services list --region=$REGION"
echo -e "  gcloud storage buckets list --project=$PROJECT_ID"
echo -e "  https://console.cloud.google.com/vertex-ai/reasoning-engines?project=$PROJECT_ID"
