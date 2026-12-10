"""Image links tool: generates signed HTTPS URLs for GCS images.

The lifetime is the image_links.expiry_hours setting (IMAGE_LINK_EXPIRY_HOURS),
default 24, allowed 1-168 (m6-director design D4). 168 h (7 days) is the V4
signed-URL maximum.
"""
import logging
import os
import re
from datetime import timedelta

EXPIRY_ENV = "IMAGE_LINK_EXPIRY_HOURS"
EXPIRY_SETTING = "image_links.expiry_hours"
DEFAULT_EXPIRY_HOURS = 24
MAX_EXPIRY_HOURS = 168


def link_expiry_hours() -> int:
    """Return the link lifetime in hours; raise ValueError naming the setting if invalid."""
    raw = (os.environ.get(EXPIRY_ENV) or "").strip()
    if not raw:
        return DEFAULT_EXPIRY_HOURS
    try:
        hours = int(raw)
    except ValueError:
        hours = 0
    if not 1 <= hours <= MAX_EXPIRY_HOURS:
        raise ValueError(
            f"{EXPIRY_SETTING} in config.yaml ({EXPIRY_ENV}) must be a whole number of hours "
            f"from 1 to {MAX_EXPIRY_HOURS}, got {raw!r}"
        )
    return hours


UNSIGNED_NOTE = "links are not signed: run cfoundry setup signing"
PROJECT_NUMBER_ENV = "GOOGLE_CLOUD_PROJECT_NUMBER"
logger = logging.getLogger("ai_creative_studio.creative_director")


def default_signing_account() -> str | None:
    """`<project number>-compute@developer.gserviceaccount.com`, or None without a project number."""
    number = (os.environ.get(PROJECT_NUMBER_ENV) or "").strip()
    return f"{number}-compute@developer.gserviceaccount.com" if number else None


def signing_account(credentials) -> str | None:
    """The service account to sign as (m6-cli design D9).

    1. SIGNING_SERVICE_ACCOUNT (signing_service_account in config.yaml);
    2. the credentials' own service account (Cloud Run, Agent Engine); "default" is
       resolved from the metadata server;
    3. locally, with user credentials: the project's default compute service account.
    """
    sa_email = os.environ.get("SIGNING_SERVICE_ACCOUNT") or getattr(credentials, "service_account_email", None)
    if sa_email == "default":
        import urllib.request

        req = urllib.request.Request(
            "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/email",
            headers={"Metadata-Flavor": "Google"},
        )
        sa_email = urllib.request.urlopen(req, timeout=2).read().decode()
    return sa_email or default_signing_account()


def _parse(uri: str) -> tuple[str, str, str]:
    """gs://bucket/path -> (bucket, path, concept name)."""
    bucket_name, blob_path = uri[len("gs://"):].split("/", 1)
    filename = blob_path.rsplit("/", 1)[-1]
    return bucket_name, blob_path, re.sub(r"-[0-9a-f]{8}\.[^.]+$", "", filename)


def get_image_links(gcs_uris: list[str]) -> dict:
    """
    Generate signed HTTPS links for GCS images so they can be opened in any browser.

    Call this once with all collected gcs_uri values before delivering the final campaign summary.

    Args:
        gcs_uris: List of GCS URIs (gs://bucket/path) from the Designer

    Returns:
        {"status": "success", "links": [{"concept": "...", "url": "https://..."}],
         "signed": true, "expires_in_hours": N}; when the links cannot be signed,
        "signed" is false, "note" names the fix, and there is no "expires_in_hours".
        Or {"status": "error", "error": "..."}.
    """
    try:
        expiry_hours = link_expiry_hours()
    except ValueError as e:
        return {"status": "error", "error": str(e)}
    try:
        parsed = [_parse(uri) for uri in gcs_uris]
    except ValueError:
        return {"status": "error", "error": "every URI must look like gs://bucket/path"}

    unsigned = [
        {"concept": concept, "url": f"https://storage.googleapis.com/{bucket}/{path}"}
        for bucket, path, concept in parsed
    ]
    try:
        links = _signed_links(parsed, expiry_hours)
    except Exception as e:  # m6-cli D23: a signing failure never fails the campaign
        logger.warning("Image links not signed: %s", str(e).splitlines()[0] if str(e) else type(e).__name__)
        links = None
    if links is None:
        return {"status": "success", "links": unsigned, "signed": False, "note": UNSIGNED_NOTE}
    return {"status": "success", "links": links, "signed": True, "expires_in_hours": expiry_hours}


def _signed_links(parsed: list[tuple[str, str, str]], expiry_hours: int) -> list[dict] | None:
    """Signed links through the IAM signBlob API; None when there is no account to sign as."""
    from google.cloud import storage as gcs
    import google.auth
    from google.auth import iam as google_auth_iam
    from google.auth.transport import requests as google_auth_requests
    from google.oauth2 import service_account as sa_module

    credentials, _ = google.auth.default()
    sa_email = signing_account(credentials)
    if not sa_email:
        return None
    # IAM Sign Blob works for every credential type (Cloud Run, Agent Engine, user ADC
    # with the token-creator grant). No private key is needed.
    request = google_auth_requests.Request()
    credentials.refresh(request)
    signer = google_auth_iam.Signer(request=request, credentials=credentials, service_account_email=sa_email)
    sign_credentials = sa_module.Credentials(
        signer=signer, service_account_email=sa_email, token_uri="https://oauth2.googleapis.com/token"
    )
    client = gcs.Client(project=os.environ.get("GOOGLE_CLOUD_PROJECT"))
    return [
        {
            "concept": concept,
            "url": client.bucket(bucket).blob(path).generate_signed_url(
                version="v4", expiration=timedelta(hours=expiry_hours), method="GET", credentials=sign_credentials
            ),
        }
        for bucket, path, concept in parsed
    ]
