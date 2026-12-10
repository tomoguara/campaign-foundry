"""Multimodal image review tool. Loads image from GCS via Part.from_uri().

m4-critic design D10-D13:
- the image rules are fixed text in the review prompt, split into hard and soft rules;
- a hard-rule breach caps the score at 6, and the status is derived from the score;
- async client with retries (K4, K12); the result is a plain dict (K13);
- placeholder images are skipped only when both keys hold: this process's
  IMAGE_BACKEND is "placeholder" AND the object name starts with "ph-".
"""
import os
from typing import Literal, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

try:
    from .model_check import require_text_model
except ImportError:
    from model_check import require_text_model

APPROVAL_THRESHOLD = 7  # scoring guide: 7-10 APPROVED, 1-6 NEEDS_REVISION
BREACH_SCORE_CAP = 6
REVIEW_TEMPERATURE = 0.2
PLACEHOLDER_PREFIX = "ph-"
PLACEHOLDER_NOTE = "Placeholder image (development backend): content not reviewed."
MIME_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}

# K4: 3 attempts, doubling from 5 s, 120 s per attempt (the agent's retry.py values).
REVIEW_HTTP_OPTIONS = types.HttpOptions(
    retry_options=types.HttpRetryOptions(
        attempts=3,
        exp_base=2,
        initial_delay=5,
        http_status_codes=[429, 500, 503, 504],
    ),
    timeout=120_000,
)

IMAGE_RULES = """Image rules. Check every one of them.

HARD rules. List each breach in rule_violations, naming the object and what is wrong:
- a clearly visible real brand logo or wordmark (for example a fruit logo on a laptop lid,
  a brand name on a power bank, headphones, or a pen);
- the product's name missing from the product, or misspelt (any wrong, extra, or
  look-alike character, such as "ΞcoFlow" for "EcoFlow");
- prominent readable text other than the product's own name on the product: words on
  screens, signs, cards, labels, book covers, or notebooks;
- a recognisable real person (a celebrity or public figure);
- a product different from the one described (another colour, shape, or name).

SOFT rules. These lower the score but are NOT rule violations:
- incidental small text, such as keyboard key legends or fine print;
- small product-detail drift, such as a different cap or handle, when the colour,
  shape, and name match;
- objects that look like real products but carry no visible mark.

If no hard rule is broken, rule_violations is an empty list."""


class _GeminiReview(BaseModel):
    """Internal schema used to force structured JSON output from Gemini."""
    score: int = Field(ge=1, le=10, description="Quality score from 1 to 10")
    approval_status: Literal["APPROVED", "NEEDS_REVISION"]
    what_works: str = Field(description="Specific visual strengths observed in the image")
    issues: str = Field(description="Specific problems identified, or 'None' if approved")
    suggestions: str = Field(description="Concrete improvements if NEEDS_REVISION, or 'None' if approved")
    rule_violations: list[str] = Field(
        default_factory=list,
        description="Each HARD image-rule breach, naming the object and the problem; empty if none",
    )


class ImageReviewResult(BaseModel):
    """Structured result returned to the Critic agent by the review_image tool."""
    status: Literal["success", "error"]
    concept_name: str
    score: Optional[int] = None
    approval_status: Optional[Literal["APPROVED", "NEEDS_REVISION"]] = None
    what_works: Optional[str] = None
    issues: Optional[str] = None
    suggestions: Optional[str] = None
    error: Optional[str] = None


def build_prompt(concept_name: str, campaign_context: str) -> str:
    """The review prompt: the starter criteria plus the fixed image rules (design D10)."""
    return f"""You are reviewing an AI-generated image for an Instagram campaign.

Campaign context: {campaign_context or "(none given)"}
Concept name: {concept_name}

Evaluate this image on:
- Visual quality and composition
- Brand alignment and audience fit
- Instagram platform suitability
- Visual-copy alignment: does the image fit the caption in the campaign context?

{IMAGE_RULES}

Scoring guide:
- 9-10: APPROVED (exceptional)
- 7-8:  APPROVED (good, minor polish only)
- 5-6:  NEEDS_REVISION (has potential but needs improvement)
- 1-4:  NEEDS_REVISION (significant issues)

Suggestions must name the concrete change to the image or its prompt, for example
"show the laptop as an unbranded generic laptop with a plain matte lid", never a
general direction such as "improve brand alignment".
"""


def finalize(review: _GeminiReview) -> dict:
    """Apply the breach cap and derive the status from the score (design D11)."""
    score, issues = review.score, review.issues
    if review.rule_violations:
        score = min(score, BREACH_SCORE_CAP)
        breach = "; ".join(v.strip().rstrip(".") for v in review.rule_violations if v.strip())
        rest = "" if issues.strip().lower() in ("", "none", "none.") else " " + issues.strip()
        issues = f"Rule breach: {breach}.{rest}"
    status = "APPROVED" if score >= APPROVAL_THRESHOLD else "NEEDS_REVISION"
    return {"score": score, "approval_status": status, "what_works": review.what_works,
            "issues": issues, "suggestions": review.suggestions}


def is_placeholder(gcs_uri: str) -> bool:
    """Both keys (design D13): this process's IMAGE_BACKEND and the ph- object name."""
    backend = (os.environ.get("IMAGE_BACKEND") or "").strip().lower()
    return backend == "placeholder" and gcs_uri.rsplit("/", 1)[-1].startswith(PLACEHOLDER_PREFIX)


def error_hint(exc: Exception, gcs_uri: str) -> str:
    """Map a failure to a message that names the likely cause (design D12)."""
    raw = str(exc)[:300]
    if isinstance(exc, ValidationError) or isinstance(exc, ValueError) and "JSON" in raw:
        return f"invalid answer from the review model: {raw}"
    if isinstance(exc, genai.errors.APIError):
        code = getattr(exc, "code", None)
        if code == 429:
            return f"429: review quota exhausted after retries; try again in a few minutes. Detail: {raw}"
        if code == 404 or "NOT_FOUND" in raw:
            return f"image {gcs_uri} not found; it may have been deleted or the URI is stale. Detail: {raw}"
        if code == 403 or "PERMISSION_DENIED" in raw:
            return (f"no read access to {gcs_uri} for Vertex AI; check the bucket grant "
                    f"(roles/storage.objectViewer). Detail: {raw}")
        if code == 400:
            return f"unsupported or unreadable image at {gcs_uri}. Detail: {raw}"
    return f"{type(exc).__name__}: {raw}"


def _error(concept_name: str, message: str) -> dict:
    return ImageReviewResult(status="error", concept_name=concept_name, error=message).model_dump(exclude_none=True)


async def review_image(gcs_uri: str, concept_name: str, campaign_context: str) -> dict:
    """
    Review an image stored in GCS using Gemini multimodal.

    Vertex AI fetches the image from GCS server-side - no GCS credentials needed
    on the Critic container.

    Args:
        gcs_uri: GCS URI of the image (gs://bucket/path.png)
        concept_name: Name/label for this image concept
        campaign_context: Brief describing the campaign, brand voice, target audience

    Returns:
        A dict with status "success", concept_name, score (1-10), approval_status
        (APPROVED/NEEDS_REVISION), what_works, issues, and suggestions. A placeholder
        image returns status "success" with no score and what_works saying its content
        was not reviewed. On error, status="error" and error contains the message.
    """
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT")
    location = os.environ.get("GOOGLE_CLOUD_LOCATION", "global")
    try:
        model = require_text_model()  # K14: no fallback model; an error result, not a raise
    except RuntimeError as exc:
        return _error(concept_name, str(exc))

    gcs_uri = (gcs_uri or "").strip()
    if not gcs_uri.startswith("gs://"):
        return _error(concept_name, f"a gs:// URI is required (gs://bucket/path.png), got {gcs_uri[:80]!r}")
    ext = gcs_uri.rsplit("/", 1)[-1].rsplit(".", 1)[-1].lower() if "." in gcs_uri.rsplit("/", 1)[-1] else ""
    mime_type = MIME_TYPES.get(ext)
    if mime_type is None:
        return _error(concept_name, f"unsupported image type {ext or '(none)'!r} in {gcs_uri}; "
                                    f"expected one of {sorted(MIME_TYPES)}")
    if is_placeholder(gcs_uri):
        return ImageReviewResult(status="success", concept_name=concept_name,
                                 what_works=PLACEHOLDER_NOTE).model_dump(exclude_none=True)

    try:
        client = genai.Client(vertexai=True, project=project_id, location=location)

        # TODO 1 (done): Vertex AI fetches the image server-side - no GCS credentials here.
        image_part = types.Part.from_uri(file_uri=gcs_uri, mime_type=mime_type)
        prompt = build_prompt(concept_name, campaign_context)

        # TODO 2 (done): forced JSON, low temperature, retries (K4, K12).
        response = await client.aio.models.generate_content(
            model=model,
            contents=[image_part, prompt],
            config=types.GenerateContentConfig(
                response_schema=_GeminiReview,
                response_mime_type="application/json",
                temperature=REVIEW_TEMPERATURE,
                http_options=REVIEW_HTTP_OPTIONS,
            ),
        )

        # TODO 3 (done): parse, then cap and derive the status (design D11).
        if not response.text:
            raise ValueError("empty answer, no JSON")
        review = _GeminiReview.model_validate_json(response.text)
        return ImageReviewResult(status="success", concept_name=concept_name,
                                 **finalize(review)).model_dump(exclude_none=True)

    except Exception as e:
        return _error(concept_name, error_hint(e, gcs_uri))
