"""Live smoke tests: the configured Gemini text and image models answer on Vertex AI.

These call paid APIs, so they are skipped by default. Run them explicitly:

    uv run pytest -m live -s        # -s shows the model reply and the image path

Settings come from config.yaml (+ .env) through campaign_foundry.config, and the
client is built with no arguments, so this also proves that the environment
variables the agents read are filled correctly.
"""

from __future__ import annotations

import mimetypes
import os
from pathlib import Path

import pytest
from google import genai
from google.genai import types

from campaign_foundry.config import load_settings

pytestmark = pytest.mark.live

REPO_ROOT = Path(__file__).resolve().parent.parent
REQUIRED = ("GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION", "GEMINI_MODEL", "GEMINI_IMAGE_MODEL")


@pytest.fixture(scope="module")
def client() -> genai.Client:
    load_settings(REPO_ROOT)
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        pytest.fail(f"not set (fill config.yaml): {', '.join(missing)}")
    if os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").lower() not in ("1", "true"):
        pytest.fail("GOOGLE_GENAI_USE_VERTEXAI must be true (gemini.use_vertexai in config.yaml)")
    # No arguments: project, location and Vertex mode come from the environment,
    # exactly as they do for the agents.
    return genai.Client()


def test_text_model_answers(client: genai.Client) -> None:
    model = os.environ["GEMINI_MODEL"]
    response = client.models.generate_content(
        model=model, contents="Reply with the single word: ready"
    )
    text = (response.text or "").strip()
    print(f"\ntext model {model} -> {text!r}")
    assert text, f"{model} returned no text"


def test_image_model_returns_image(client: genai.Client, tmp_path: Path) -> None:
    model = os.environ["GEMINI_IMAGE_MODEL"]
    response = client.models.generate_content(
        model=model,
        contents="A single green apple on a white table. Square 1:1 image.",
        config=types.GenerateContentConfig(response_modalities=["IMAGE", "TEXT"]),
    )
    parts = response.parts or []
    images = [
        (p.inline_data.data, p.inline_data.mime_type or "")
        for p in parts
        if p.inline_data and p.inline_data.data
    ]
    assert images, f"{model} returned no image (finish reason: {_finish_reason(response)})"

    data, mime_type = images[0]
    extension = mimetypes.guess_extension(mime_type) or ".bin"
    path = tmp_path / f"m1-smoke{extension}"
    path.write_bytes(data)
    print(f"\nimage model {model} -> {len(data)} bytes, {mime_type}, saved to {path}")
    assert mime_type.startswith("image/")


def _finish_reason(response: types.GenerateContentResponse) -> str:
    if response.candidates:
        return str(response.candidates[0].finish_reason)
    feedback = response.prompt_feedback
    return f"no candidates; prompt feedback: {feedback}" if feedback else "no candidates"
