"""Gemini native image generation tool. Generates an image, uploads it to GCS, returns its URI.

m3-designer design D3, D6, D8-D11, D18; spec `designer`.
"""
import asyncio
import hashlib
import io
import os
import re
import struct
import uuid
import zlib

from google import genai
from google.adk.tools import ToolContext
from google.genai import types

# K9 (design D11): `to_a2a` keeps every saved artifact in memory (InMemoryArtifactService),
# so `agent.py`'s `__main__` sets this to False before serving A2A. `adk web` and
# in-process runners import the module without running `__main__` and keep the preview.
SAVE_ARTIFACTS = True

BACKENDS = ("gemini", "placeholder")  # IMAGE_BACKEND (design D18); gemini when unset

# Prompt hint per aspect ratio (design D6). No pixel sizes: the model decides them (K11).
ASPECT_HINTS = {"1:1": "square 1:1", "4:5": "portrait 4:5"}

# The sizes gemini-3.1-flash-image returned in the explore probe (2026-12-05);
# the placeholder backend uses them so both backends report the same shapes.
PLACEHOLDER_SIZES = {"1:1": (1024, 1024), "4:5": (928, 1152)}
PLACEHOLDER_PREFIX = "ph-"  # blob-name marker for placeholder images (m4-critic D17)

SLUG_MAX = 60
PROMPT_METADATA_MAX = 500

# Image-model call (design D8): DSQ quota recovers slowly, so back off from 30 s.
IMAGE_HTTP_OPTIONS = types.HttpOptions(
    retry_options=types.HttpRetryOptions(
        attempts=5, exp_base=2, initial_delay=30, http_status_codes=[429, 500, 503, 504]
    ),
    timeout=180_000,
)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def slugify(name: str) -> str:
    """Lowercase; only a-z, 0-9 and single hyphens; trimmed; at most 60 characters (design D3)."""
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    slug = slug[:SLUG_MAX].rstrip("-")
    return slug or "image"


def image_size(data: bytes) -> tuple[int | None, int | None]:
    """Width and height from a PNG IHDR or a JPEG SOF header; (None, None) if unknown."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        width, height = struct.unpack(">II", data[16:24])
        return width, height
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:  # no length field
                i += 2
                continue
            (length,) = struct.unpack(">H", data[i + 2 : i + 4])
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                height, width = struct.unpack(">HH", data[i + 5 : i + 9])
                return width, height
            i += 2 + length
    return None, None


def placeholder_png(width: int, height: int, seed: str) -> bytes:
    """A solid-colour PNG; the colour comes from `seed`, so different images differ."""
    rgb = hashlib.sha256(seed.encode("utf-8")).digest()[:3]
    row = b"\x00" + rgb * width  # filter byte 0, then RGB pixels
    raw = row * height

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def _enum_name(value) -> str:
    return getattr(value, "name", None) or str(value)


def extract_image(response) -> tuple[bytes | None, str | None, str | None]:
    """Return (data, mime_type, None) for the first non-thought image part, else (None, None, reason)."""
    candidates = getattr(response, "candidates", None) or []
    if not candidates:
        feedback = getattr(response, "prompt_feedback", None)
        block = getattr(feedback, "block_reason", None)
        if block:
            return None, None, f"Gemini returned no image: the prompt was blocked ({_enum_name(block)})"
        return None, None, "Gemini returned no image and no candidates"

    candidate = candidates[0]
    parts = (candidate.content.parts if candidate.content else None) or []
    text = ""
    for part in parts:
        if getattr(part, "thought", None):
            continue
        inline = getattr(part, "inline_data", None)
        if inline is not None and inline.data:
            return inline.data, inline.mime_type or "image/png", None
        if not text and getattr(part, "text", None):
            text = part.text.strip()

    reasons = []
    finish = getattr(candidate, "finish_reason", None)
    if finish is not None:
        reasons.append(f"finish reason {_enum_name(finish)}")
    if text:
        reasons.append(f"model said: {text[:200]!r}")
    detail = "; ".join(reasons) if reasons else "no image data in the response"
    return None, None, f"Gemini returned no image ({detail})"


def error_hint(exc: Exception, bucket: str, model: str, location: str) -> str:
    """Map a failure to a message that says what to fix (design D9)."""
    from google.api_core import exceptions as gexc

    raw = str(exc)[:300]
    if isinstance(exc, gexc.NotFound):
        return (
            f"bucket '{bucket}' not found; create it or fix gcs.images_bucket in config.yaml "
            f"(bucket name only, no gs:// prefix). Detail: {raw}"
        )
    if isinstance(exc, gexc.Forbidden):
        return (
            f"no write access to bucket '{bucket}'; grant the caller roles/storage.objectCreator. "
            f"Detail: {raw}"
        )
    if isinstance(exc, genai.errors.APIError):
        code = getattr(exc, "code", None)
        if code == 404:
            return (
                f"image model '{model}' not found at location '{location}'; check gemini.image_model "
                f"and gcp.location (global) in config.yaml. Detail: {raw}"
            )
        if code == 400 and ("image_config" in raw.lower() or "aspect" in raw.lower()):
            return (
                f"the image model '{model}' rejected image_config (aspect ratio); this image model may "
                f"not support it. Detail: {raw}"
            )
        if code == 429:
            return f"429: image quota exhausted after retries; try again in a few minutes. Detail: {raw}"
    return f"{type(exc).__name__}: {raw}"


def _upload(project_id: str | None, bucket_name: str, blob_name: str, data: bytes, mime_type: str,
            metadata: dict[str, str]) -> None:
    from google.cloud import storage

    blob = storage.Client(project=project_id).bucket(bucket_name).blob(blob_name)
    blob.metadata = metadata
    blob.upload_from_file(io.BytesIO(data), content_type=mime_type)


async def _generate_with_gemini(prompt: str, aspect_ratio: str, model: str, project_id: str | None,
                                location: str) -> tuple[bytes | None, str | None, str | None]:
    client = genai.Client(vertexai=True, project=project_id, location=location)
    response = await client.aio.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_modalities=["IMAGE", "TEXT"],
            image_config=types.ImageConfig(aspect_ratio=aspect_ratio),
            http_options=IMAGE_HTTP_OPTIONS,
        ),
    )
    return extract_image(response)


# --------------------------------------------------------------------------- #
# The tool
# --------------------------------------------------------------------------- #


async def generate_image(
    concept_name: str,
    image_prompt: str,
    aspect_ratio: str,
    tool_context: ToolContext,
) -> dict:
    """
    Generate one image with Gemini native image generation and store it in Cloud Storage.

    Call it once per caption; several calls in one step run at the same time.

    Args:
        concept_name: "caption-<N>-<short-theme-slug>", e.g. "caption-2-desk-hydration-reset".
            Unsafe characters are replaced; the name actually used is returned.
        image_prompt: The full image prompt: subject, setting, lighting, angle, style.
        aspect_ratio: "4:5" (portrait, the default) or "1:1" (square). No other value is accepted.

    Returns:
        {"status": "success", "gcs_uri": "gs://...", "concept_name": "...", "aspect_ratio": "4:5",
         "mime_type": "image/png", "width": 928, "height": 1152}
        or {"status": "error", "error": "<what went wrong and what to fix>"}
    """
    backend = (os.environ.get("IMAGE_BACKEND") or "gemini").strip().lower()
    if backend not in BACKENDS:
        return {"status": "error", "error": f"IMAGE_BACKEND must be 'gemini' or 'placeholder', not '{backend}'"}
    if aspect_ratio not in ASPECT_HINTS:
        return {"status": "error", "error": f"aspect_ratio must be '1:1' or '4:5', not '{aspect_ratio}'"}

    bucket_name = os.environ.get("GCS_IMAGES_BUCKET")
    if not bucket_name:
        return {"status": "error", "error": "GCS_IMAGES_BUCKET is not set; set gcs.images_bucket in config.yaml"}

    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT")
    location = os.environ.get("GOOGLE_CLOUD_LOCATION", "global")
    # A dedicated image-capable model, separate from the text GEMINI_MODEL.
    # gemini-3.1-flash-image does NOT support function calling, so it cannot be
    # an ADK agent's model - calling it directly here is fine.
    image_model = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image")

    slug = slugify(concept_name)
    prompt_with_aspect = f"{image_prompt}\n\nGenerate this as a {ASPECT_HINTS[aspect_ratio]} image."
    suffix = uuid.uuid4().hex[:8]

    try:
        if backend == "placeholder":
            width, height = PLACEHOLDER_SIZES[aspect_ratio]
            image_bytes = placeholder_png(width, height, f"{slug}-{suffix}")
            mime_type = "image/png"
            model_label = "placeholder"
        else:
            image_bytes, mime_type, reason = await _generate_with_gemini(
                prompt_with_aspect, aspect_ratio, image_model, project_id, location
            )
            if image_bytes is None:
                return {"status": "error", "error": reason}
            model_label = image_model

        ext = "jpg" if "jpeg" in mime_type else "png"
        # Placeholder objects are named ph-... (m4-critic D17): with the Critic's own
        # IMAGE_BACKEND, the prefix is the second key that lets it skip the review.
        # concept_name stays unprefixed: caption-<N>-... is the join key.
        prefix = PLACEHOLDER_PREFIX if backend == "placeholder" else ""
        blob_name = f"campaign-images/{prefix}{slug}-{suffix}.{ext}"
        metadata = {
            "model": model_label,
            "aspect_ratio": aspect_ratio,
            "concept_name": slug,
            "prompt": image_prompt[:PROMPT_METADATA_MAX],
        }
        await asyncio.to_thread(_upload, project_id, bucket_name, blob_name, image_bytes, mime_type, metadata)
        gcs_uri = f"gs://{bucket_name}/{blob_name}"
        width, height = image_size(image_bytes)

        # Inline preview in `adk web` (design D11). The upload came first, so the bucket
        # holds every image; a missing artifact service raises ValueError and is skipped.
        if SAVE_ARTIFACTS and tool_context is not None:
            try:
                artifact = types.Part.from_bytes(data=image_bytes, mime_type=mime_type)
                await tool_context.save_artifact(f"{slug}.{ext}", artifact)
            except ValueError:
                pass

        return {
            "status": "success",
            "gcs_uri": gcs_uri,
            "concept_name": slug,
            "aspect_ratio": aspect_ratio,
            "mime_type": mime_type,
            "width": width,
            "height": height,
        }

    except Exception as e:  # noqa: BLE001 - every failure becomes a hinted error result
        return {"status": "error", "error": error_hint(e, bucket_name, image_model, location)}

