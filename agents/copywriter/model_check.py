"""The text model is required: no hardcoded fallback (K2/K14, m6-director design D3).

The canonical copy lives in src/campaign_foundry/; byte-identical copies sit in each
agents/<name>/ folder, because the agent containers and the Agent Engine package
cannot import campaign_foundry. tests/test_model_required.py keeps the copies equal.
Standard library only.
"""

import os

MODEL_ENV = "GEMINI_MODEL"
MODEL_SETTING = "gemini.model"
MISSING_MODEL_MESSAGE = (
    f"no text model configured: set {MODEL_SETTING} in config.yaml "
    f"(or export {MODEL_ENV}), e.g. gemini-3-flash-preview"
)


def require_text_model() -> str:
    """Return GEMINI_MODEL, or raise RuntimeError naming gemini.model / GEMINI_MODEL."""
    model = (os.environ.get(MODEL_ENV) or "").strip()
    if not model:
        raise RuntimeError(MISSING_MODEL_MESSAGE)
    return model
