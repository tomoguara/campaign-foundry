"""Designer contract (m3-designer design D2-D11, D16, D18, D21; spec designer).

Offline tests patch `genai.Client` and `storage.Client`, so they make no cloud call.
The `live` tests write real objects to GCS_IMAGES_BUCKET and delete them afterwards.
They use the configured IMAGE_BACKEND: run them with `image_backend: placeholder`
during development (no billed image calls) and with `gemini` for the final pass.
"""

from __future__ import annotations

import asyncio
import re
import struct
import sys
import time
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from campaign_foundry import config as cfg

REPO_ROOT = Path(__file__).resolve().parent.parent
DESIGNER_DIR = REPO_ROOT / "agents" / "designer"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
STARTER_DESCRIPTION = "Creative visual designer for generating social media image concepts"
LINK_TOOL_PATTERN = r"-[0-9a-f]{8}\.[^.]+$"  # agents/creative_director/get_image_links_tool.py


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(DESIGNER_DIR))
    sys.modules.pop("image_gen_tool", None)
    import image_gen_tool

    yield image_gen_tool
    sys.modules.pop("image_gen_tool", None)


# --------------------------------------------------------------------------- #
# Fakes
# --------------------------------------------------------------------------- #


def png_bytes(width: int, height: int) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + ihdr + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr))


def jpeg_bytes(width: int, height: int) -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x01\x01\x00\x00\x01\x00\x01\x00\x00"
    sof0 = b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, height, width, 1) + b"\x01\x11\x00"
    return b"\xff\xd8" + app0 + sof0 + b"\xff\xd9"


def part(data: bytes | None = None, mime: str = "image/png", text: str | None = None, thought: bool | None = None):
    inline = SimpleNamespace(data=data, mime_type=mime) if data is not None else None
    return SimpleNamespace(inline_data=inline, text=text, thought=thought)


def response(*parts, finish_reason=None, candidates: bool = True, block_reason=None):
    if not candidates:
        return SimpleNamespace(candidates=[], prompt_feedback=SimpleNamespace(block_reason=block_reason))
    candidate = SimpleNamespace(content=SimpleNamespace(parts=list(parts)), finish_reason=finish_reason)
    return SimpleNamespace(candidates=[candidate], prompt_feedback=None)


class FakeGenai:
    """Stands in for genai.Client; records each generate_content call."""

    def __init__(self, result=None, exc: Exception | None = None, delay: float = 0.0):
        self.result, self.exc, self.delay = result, exc, delay
        self.calls: list[dict] = []
        self.clients: list[dict] = []

    def __call__(self, **kwargs):
        self.clients.append(kwargs)
        fake = self

        class _Models:
            async def generate_content(self, **call):
                fake.calls.append(call)
                if fake.delay:
                    await asyncio.sleep(fake.delay)
                if fake.exc:
                    raise fake.exc
                return fake.result

        return SimpleNamespace(aio=SimpleNamespace(models=_Models()))


class FakeStorage:
    """Stands in for google.cloud.storage.Client; records uploads."""

    def __init__(self, exc: Exception | None = None):
        self.exc = exc
        self.uploads: list[dict] = []

    def __call__(self, project=None):
        fake = self

        class _Blob:
            def __init__(self, bucket, name):
                self.bucket, self.name, self.metadata = bucket, name, None

            def upload_from_file(self, fileobj, content_type=None):
                if fake.exc:
                    raise fake.exc
                fake.uploads.append(
                    {"bucket": self.bucket, "name": self.name, "data": fileobj.read(),
                     "content_type": content_type, "metadata": self.metadata}
                )

        return SimpleNamespace(bucket=lambda b: SimpleNamespace(blob=lambda n: _Blob(b, n)))


class FakeToolContext:
    def __init__(self):
        self.saved: list[tuple[str, object]] = []

    async def save_artifact(self, filename, artifact):
        self.saved.append((filename, artifact))


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GCS_IMAGES_BUCKET", "test-bucket")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj-1")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    monkeypatch.setenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image")
    monkeypatch.delenv("IMAGE_BACKEND", raising=False)


@pytest.fixture
def fakes(tool, env, monkeypatch: pytest.MonkeyPatch):
    gen = FakeGenai(result=response(part(png_bytes(928, 1152))))
    store = FakeStorage()
    monkeypatch.setattr(tool.genai, "Client", gen)
    import google.cloud.storage

    monkeypatch.setattr(google.cloud.storage, "Client", store)
    return SimpleNamespace(gen=gen, store=store, ctx=FakeToolContext())


def call(tool, fakes, concept="caption-1-morning-reset", prompt="A bottle on a desk", ratio="4:5"):
    return asyncio.run(tool.generate_image(concept, prompt, ratio, fakes.ctx))


# --------------------------------------------------------------------------- #
# 1.1 Helpers: slug, aspect, image size
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("caption-2-desk-hydration-reset", "caption-2-desk-hydration-reset"),
        ("Caption 2 Desk Reset", "caption-2-desk-reset"),
        ("caption-1/morning/reset", "caption-1-morning-reset"),
        ("  Caption #3: Refill, Not Landfill!  ", "caption-3-refill-not-landfill"),
        ("caption--1___x", "caption-1-x"),
        ("", "image"),
        ("!!!", "image"),
    ],
)
def test_slugify(tool, name: str, slug: str) -> None:
    assert tool.slugify(name) == slug


def test_slugify_caps_length_without_trailing_hyphen(tool) -> None:
    slug = tool.slugify("caption-1-" + "abc-" * 30)
    assert len(slug) <= 60 and not slug.endswith("-")
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug)


def test_unsupported_ratio_makes_no_model_call(tool, fakes) -> None:
    result = call(tool, fakes, ratio="16:9")
    assert result["status"] == "error"
    assert "'1:1' or '4:5'" in result["error"]
    assert fakes.gen.calls == [] and fakes.store.uploads == []


def test_aspect_hints_have_no_pixel_sizes(tool) -> None:
    assert tool.ASPECT_HINTS == {"1:1": "square 1:1", "4:5": "portrait 4:5"}
    source = (DESIGNER_DIR / "image_gen_tool.py").read_text(encoding="utf-8")
    assert "1080" not in source


@pytest.mark.parametrize(("make", "size"), [(png_bytes, (928, 1152)), (jpeg_bytes, (1024, 1024))])
def test_image_size_reads_headers(tool, make, size) -> None:
    assert tool.image_size(make(*size)) == size


def test_image_size_unknown_format(tool) -> None:
    assert tool.image_size(b"GIF89a....") == (None, None)


# --------------------------------------------------------------------------- #
# 2.1 Model call
# --------------------------------------------------------------------------- #


def test_model_call_config(tool, fakes) -> None:
    call(tool, fakes, prompt="A bottle on a desk", ratio="4:5")
    assert fakes.gen.clients == [{"vertexai": True, "project": "proj-1", "location": "global"}]
    (sent,) = fakes.gen.calls
    assert sent["model"] == "gemini-3.1-flash-image"
    assert sent["contents"].startswith("A bottle on a desk")
    assert sent["contents"].endswith("Generate this as a portrait 4:5 image.")
    config = sent["config"]
    assert config.response_modalities == ["IMAGE", "TEXT"]
    assert config.image_config.aspect_ratio == "4:5"
    retry = config.http_options.retry_options
    assert (retry.attempts, retry.exp_base, retry.initial_delay) == (5, 2, 30)
    assert retry.http_status_codes == [429, 500, 503, 504]
    assert config.http_options.timeout == 180_000


def test_square_hint(tool, fakes) -> None:
    call(tool, fakes, ratio="1:1")
    assert fakes.gen.calls[0]["contents"].endswith("Generate this as a square 1:1 image.")
    assert fakes.gen.calls[0]["config"].image_config.aspect_ratio == "1:1"


# --------------------------------------------------------------------------- #
# 2.2 Part selection and missing images
# --------------------------------------------------------------------------- #


def test_skips_thought_and_empty_parts(tool, fakes) -> None:
    fakes.gen.result = response(
        part(text="thinking", thought=True),
        part(png_bytes(10, 10), thought=True),
        part(b""),
        part(jpeg_bytes(1024, 1024), mime="image/jpeg"),
    )
    result = call(tool, fakes)
    assert result["status"] == "success"
    assert result["mime_type"] == "image/jpeg" and result["gcs_uri"].endswith(".jpg")
    assert (result["width"], result["height"]) == (1024, 1024)


def test_safety_finish_reason_named(tool, fakes) -> None:
    from google.genai import types

    fakes.gen.result = response(finish_reason=types.FinishReason.SAFETY)
    result = call(tool, fakes)
    assert result["status"] == "error" and "SAFETY" in result["error"]
    assert fakes.store.uploads == []
    assert len(fakes.gen.calls) == 1  # no in-tool retry of the same prompt


def test_prompt_block_reason_named(tool, fakes) -> None:
    from google.genai import types

    fakes.gen.result = response(candidates=False, block_reason=types.BlockedReason.SAFETY)
    result = call(tool, fakes)
    assert result["status"] == "error" and "blocked" in result["error"] and "SAFETY" in result["error"]


def test_no_candidates_without_reason(tool, fakes) -> None:
    fakes.gen.result = response(candidates=False)
    result = call(tool, fakes)
    assert result == {"status": "error", "error": "Gemini returned no image and no candidates"}


def test_text_only_reply_quoted(tool, fakes) -> None:
    fakes.gen.result = response(part(text="I can't draw that. " + "x" * 400))
    result = call(tool, fakes)
    assert result["status"] == "error" and "I can't draw that." in result["error"]
    assert len(result["error"]) < 300


# --------------------------------------------------------------------------- #
# 2.3-2.4 Upload and result
# --------------------------------------------------------------------------- #


def test_upload_name_type_metadata(tool, fakes) -> None:
    long_prompt = "p" * 800
    result = call(tool, fakes, concept="Caption 1: Morning Reset!", prompt=long_prompt)
    (up,) = fakes.store.uploads
    assert up["bucket"] == "test-bucket"
    assert re.fullmatch(r"campaign-images/caption-1-morning-reset-[0-9a-f]{8}\.png", up["name"])
    assert re.sub(LINK_TOOL_PATTERN, "", up["name"].rsplit("/", 1)[1]) == "caption-1-morning-reset"
    assert up["content_type"] == "image/png"
    assert up["metadata"] == {
        "model": "gemini-3.1-flash-image",
        "aspect_ratio": "4:5",
        "concept_name": "caption-1-morning-reset",
        "prompt": "p" * 500,
    }
    assert result["gcs_uri"] == f"gs://test-bucket/{up['name']}"
    assert result["concept_name"] == "caption-1-morning-reset"


def test_upload_runs_in_a_thread(tool, fakes, monkeypatch: pytest.MonkeyPatch) -> None:
    used = []
    real = asyncio.to_thread

    async def spy(func, *args, **kwargs):
        used.append(func.__name__)
        return await real(func, *args, **kwargs)

    monkeypatch.setattr(tool.asyncio, "to_thread", spy)
    call(tool, fakes)
    assert used == ["_upload"]


def test_success_result_fields_and_no_bytes(tool, fakes) -> None:
    result = call(tool, fakes, prompt="q" * 2000)
    assert set(result) == {"status", "gcs_uri", "concept_name", "aspect_ratio", "mime_type", "width", "height"}
    assert result["status"] == "success" and result["aspect_ratio"] == "4:5"
    assert (result["width"], result["height"]) == (928, 1152)
    assert not any(isinstance(v, (bytes, bytearray)) for v in result.values())
    assert all(len(v) <= 500 for v in result.values() if isinstance(v, str))


def test_calls_in_one_step_run_concurrently(tool, fakes) -> None:
    fakes.gen.delay = 0.3

    async def three():
        return await asyncio.gather(*(tool.generate_image(f"caption-{n}-x", "p", "4:5", fakes.ctx) for n in (1, 2, 3)))

    start = time.perf_counter()
    results = asyncio.run(three())
    assert [r["status"] for r in results] == ["success"] * 3
    assert time.perf_counter() - start < 0.8


# --------------------------------------------------------------------------- #
# 2.5 Recovery hints
# --------------------------------------------------------------------------- #


def test_unset_bucket(tool, fakes, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GCS_IMAGES_BUCKET")
    result = call(tool, fakes)
    assert result["status"] == "error" and "gcs.images_bucket" in result["error"]
    assert fakes.gen.calls == []


def _api_error(code: int, message: str):
    from google.genai import errors

    return errors.APIError(code, {"error": {"code": code, "message": message, "status": "X"}})


@pytest.mark.parametrize(
    ("where", "make_exc", "expected"),
    [
        ("store", lambda: __import__("google.api_core.exceptions").api_core.exceptions.NotFound("no bucket"),
         ["bucket 'test-bucket' not found", "gcs.images_bucket", "no gs:// prefix"]),
        ("store", lambda: __import__("google.api_core.exceptions").api_core.exceptions.Forbidden("denied"),
         ["roles/storage.objectCreator"]),
        ("gen", lambda: _api_error(404, "Publisher model not found"),
         ["gemini-3.1-flash-image", "gemini.image_model", "gcp.location"]),
        ("gen", lambda: _api_error(400, "image_config.aspect_ratio is not supported"),
         ["rejected image_config", "may not support it"]),
        ("gen", lambda: _api_error(429, "Resource exhausted"), ["429", "image quota exhausted", "try again"]),
        ("gen", lambda: RuntimeError("boom"), ["RuntimeError: boom"]),
    ],
)
def test_errors_map_to_hints(tool, fakes, where, make_exc, expected) -> None:
    if where == "store":
        fakes.store.exc = make_exc()
    else:
        fakes.gen.exc = make_exc()
    result = call(tool, fakes)
    assert result["status"] == "error"
    for phrase in expected:
        assert phrase in result["error"], (phrase, result["error"])


# --------------------------------------------------------------------------- #
# 2.7 Image backend (design D18)
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(("ratio", "size"), [("4:5", (928, 1152)), ("1:1", (1024, 1024))])
def test_placeholder_backend(tool, fakes, monkeypatch: pytest.MonkeyPatch, ratio, size) -> None:
    monkeypatch.setenv("IMAGE_BACKEND", "placeholder")
    result = call(tool, fakes, ratio=ratio)
    assert fakes.gen.clients == [] and fakes.gen.calls == []
    (up,) = fakes.store.uploads
    assert tool.image_size(up["data"]) == size
    assert up["metadata"]["model"] == "placeholder" and up["content_type"] == "image/png"
    assert result["status"] == "success" and (result["width"], result["height"]) == size
    # m4-critic D17: the object is marked ph-, the returned concept name is not.
    assert re.fullmatch(r"campaign-images/ph-caption-1-morning-reset-[0-9a-f]{8}\.png", up["name"]), up["name"]
    assert result["concept_name"] == "caption-1-morning-reset"
    assert up["metadata"]["concept_name"] == "caption-1-morning-reset"
    assert re.sub(LINK_TOOL_PATTERN, "", up["name"].rsplit("/", 1)[1]) == "ph-caption-1-morning-reset"


def test_placeholder_images_differ(tool, fakes, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IMAGE_BACKEND", "placeholder")
    call(tool, fakes)
    call(tool, fakes)
    first, second = (u["data"] for u in fakes.store.uploads)
    assert first != second


def test_unknown_backend(tool, fakes, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IMAGE_BACKEND", "watercolor")
    result = call(tool, fakes)
    assert result["status"] == "error"
    assert "'gemini' or 'placeholder'" in result["error"]
    assert fakes.gen.calls == [] and fakes.store.uploads == []


# --------------------------------------------------------------------------- #
# 3.1 Artifact save outside A2A (K9, design D11)
# --------------------------------------------------------------------------- #


def test_artifact_saved_when_flag_true(tool, fakes) -> None:
    assert tool.SAVE_ARTIFACTS is True
    call(tool, fakes)
    assert [name for name, _ in fakes.ctx.saved] == ["caption-1-morning-reset.png"]


def test_artifact_skipped_when_flag_false(tool, fakes, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tool, "SAVE_ARTIFACTS", False)
    result = call(tool, fakes)
    assert result["status"] == "success" and fakes.ctx.saved == []


def test_missing_artifact_service_is_skipped(tool, fakes) -> None:
    async def no_service(filename, artifact):
        raise ValueError("Artifact service is not initialized.")

    fakes.ctx.save_artifact = no_service
    assert call(tool, fakes)["status"] == "success"


def test_main_turns_artifacts_off_before_to_a2a() -> None:
    source = (DESIGNER_DIR / "agent.py").read_text(encoding="utf-8")
    main = source[source.index('if __name__ == "__main__":'):]
    flag = main.index("SAVE_ARTIFACTS = False")
    assert flag < main.index("to_a2a(root_agent")


# --------------------------------------------------------------------------- #
# 4.1 Agent wiring and instruction (design D4-D7, D14)
# --------------------------------------------------------------------------- #


@pytest.fixture
def designer(import_agent, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(cfg, "load_settings", lambda start=None: {})  # offline: no developer files
    return import_agent("designer")


def test_one_function_tool_wrapping_generate_image(designer) -> None:
    from google.adk.tools import FunctionTool

    agent = designer.root_agent
    assert agent.name == "designer"
    assert len(agent.tools) == 1 and isinstance(agent.tools[0], FunctionTool)
    assert agent.tools[0].func is designer.generate_image


def test_agent_keeps_starter_description_and_config(designer) -> None:
    agent = designer.root_agent
    assert agent.description == STARTER_DESCRIPTION
    assert agent.instruction == designer.SYSTEM_INSTRUCTION
    assert agent.generate_content_config is designer.GENERATE_CONTENT_CONFIG


def test_instruction_states_the_contract(designer) -> None:
    text = designer.SYSTEM_INSTRUCTION
    for phrase in (
        'REVISION (round N of 2)',
        "RETITLED CAPTIONS",
        "regenerate all images",
        "repeat its current block unchanged, including its gcs_uri",
        '"4:5" (portrait)',
        "Image format",
        "call `generate_image` for every caption in one step",
        "rewrite that caption's prompt once",
        "Generated: ERROR",
        "caption-<N>-<slug>",
        '**For Caption [N]: "[Title]"**',
        "- Concept name:",
        "4:5 portrait (928x1152)",
        # m6-director D14 (replaces m4-critic D17's "describe as unbranded" wording)
        "the only logo, brand name, or wordmark allowed in an image is the\n  product's own name",
        "No electronic devices anywhere in the scene: no laptops, computer screens, phones,",  # D15
        "whatever the prompt says",
        'Never write "logo", "brand", "emblem", or any brand name other than the\n  product\'s own in an image prompt',
        'legibly on it in a plain sans-serif font, with the name written as the brief writes it',  # D26
        "never only in its spelled-out form",
        "every prompt that shows the product includes\nboth the name and that sentence",
        'spells the name letter by letter, for example "The name on the\nbottle is spelled exactly E-c-o-F-l-o-w."',
        "Product look: before writing any prompt, write one short description of the product",
        'the name "<product name>" printed clearly and\nlegibly on it',
        "word for word, in every image prompt that\nshows the product",
        "reuse the description from your current prompts",
        "Screens and devices in the scene show no readable text",
        "No recognisable real people",
        "Write nothing before the first block",
        "Write in English",
        "You design visuals only",
    ):
        assert phrase in text, phrase


def test_instruction_names_no_other_agent_or_display_size(designer) -> None:
    text = designer.SYSTEM_INSTRUCTION
    for absent in ("Brand Strategist", "Copywriter", "1080", "conversation history above"):
        assert absent not in text, absent


# --------------------------------------------------------------------------- #
# 4.3 Captions fixture: real Copywriter output on data/briefs/ecoflow.md
# --------------------------------------------------------------------------- #


def test_captions_fixture_is_valid_copywriter_output() -> None:
    from campaign_foundry.captions import check_captions as caption_format_problems

    text = (FIXTURES / "ecoflow-captions.md").read_text(encoding="utf-8")
    assert caption_format_problems(text) == []


# --------------------------------------------------------------------------- #
# Live tests (tasks 7.1-7.2, design D16, D21). They use the configured
# IMAGE_BACKEND; with `placeholder` only the text model is billed.
# --------------------------------------------------------------------------- #

BLOCK_HEAD = re.compile(r'^\*\*For Caption (\d+): "(.+)"\*\*[ \t]*$', re.MULTILINE)
BLOCK_LINES = ("Concept:", "- Concept name:", "- Prompt:", "- Generated:", "- Style:", "- Colors:", "- Mood:", "- Format:")


def _live_settings(monkeypatch: pytest.MonkeyPatch) -> tuple[str, str]:
    import os

    monkeypatch.delenv(cfg.CONFIG_PATH_ENV, raising=False)  # live: the developer's real settings
    cfg.load_settings(REPO_ROOT)
    backend = (os.environ.get("IMAGE_BACKEND") or "gemini").strip().lower()
    expected_model = "placeholder" if backend == "placeholder" else os.environ.get(
        "GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image"
    )
    print(f"\n[live] IMAGE_BACKEND={backend}  image model={expected_model}  "
          f"text model={os.environ.get('GEMINI_MODEL')}  bucket={os.environ.get('GCS_IMAGES_BUCKET')}")
    return backend, expected_model


def _blob(gcs_uri: str):
    from google.cloud import storage

    bucket, name = gcs_uri.removeprefix("gs://").split("/", 1)
    return storage.Client().bucket(bucket).blob(name)


def _delete(uris) -> None:
    for uri in set(uris):
        blob = _blob(uri)
        if blob.exists():
            blob.delete()
        assert not blob.exists(), uri


@pytest.mark.live
def test_live_tool_square_and_portrait(tool, monkeypatch: pytest.MonkeyPatch) -> None:
    _, expected_model = _live_settings(monkeypatch)
    prompt = "A reusable stainless-steel water bottle on a light oak desk by a window, soft morning light."
    results = {}

    async def run():
        for ratio, name in (("1:1", "test-square"), ("4:5", "test-portrait")):
            results[ratio] = await tool.generate_image(name, prompt, ratio, FakeToolContext())

    start = time.perf_counter()
    asyncio.run(run())
    print(f"[live] two images in {time.perf_counter() - start:.1f}s: {results}")
    uris = [r["gcs_uri"] for r in results.values() if r.get("status") == "success"]
    try:
        assert all(r["status"] == "success" for r in results.values()), results
        for ratio, target in (("1:1", 1.0), ("4:5", 0.8)):
            result = results[ratio]
            blob = _blob(result["gcs_uri"])
            blob.reload()
            width, height = tool.image_size(blob.download_as_bytes())
            assert (width, height) == (result["width"], result["height"])
            assert abs(width / height - target) < 0.02, (ratio, width, height)
            assert blob.content_type == result["mime_type"]
            assert blob.metadata["model"] == expected_model
            assert blob.metadata["aspect_ratio"] == ratio
            assert blob.metadata["concept_name"] == result["concept_name"]
            assert blob.metadata["prompt"] == prompt
    finally:
        _delete(uris)


def _ask_designer(agent, text: str) -> tuple[str, list[str]]:
    """Run the agent once; return its final text and every gcs_uri its tool calls returned."""
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    async def run():
        runner = InMemoryRunner(agent=agent, app_name="designer-live-test")
        session = await runner.session_service.create_session(app_name="designer-live-test", user_id="test")
        message = types.Content(role="user", parts=[types.Part(text=text)])
        final, uris = "", []
        async for event in runner.run_async(user_id="test", session_id=session.id, new_message=message):
            for response in event.get_function_responses() or []:
                uri = (response.response or {}).get("gcs_uri")
                if uri:
                    uris.append(uri)
            if event.is_final_response() and event.content and event.content.parts:
                final = "".join(part.text or "" for part in event.content.parts)
        return final, uris

    return asyncio.run(run())


def _key_strategic_insights(research: str) -> str:
    return research[research.index("**Key Strategic Insights:**"):].strip()


@pytest.mark.live
def test_live_agent_one_block_per_caption(import_agent, monkeypatch: pytest.MonkeyPatch) -> None:
    from campaign_foundry.captions import TITLE

    backend, expected_model = _live_settings(monkeypatch)
    prefix = "ph-" if backend == "placeholder" else ""  # m4-critic D17
    designer = import_agent("designer")
    brief = (REPO_ROOT / "data" / "briefs" / "ecoflow.md").read_text(encoding="utf-8")
    captions = (FIXTURES / "ecoflow-captions.md").read_text(encoding="utf-8")
    research = (FIXTURES / "ecoflow-research.md").read_text(encoding="utf-8")
    request = (f"{brief.strip()}\n\nINSTAGRAM CAPTIONS:\n\n{captions.strip()}\n\n"
               f"KEY STRATEGIC INSIGHTS:\n\n{_key_strategic_insights(research)}\n")
    titles = [f"{m.group(2)} ({m.group(3)})" for m in TITLE.finditer(captions)]
    prompts = []

    start = time.perf_counter()
    text, tool_uris = _ask_designer(designer.root_agent, request)
    print(f"[live] agent run {time.perf_counter() - start:.1f}s, {len(tool_uris)} image(s)\n{text}")
    try:
        text = text.strip()
        heads = list(BLOCK_HEAD.finditer(text))
        assert [int(m.group(1)) for m in heads] == [1, 2, 3], text[:300]
        assert heads[0].start() == 0, text[:200]
        assert [m.group(2) for m in heads] == titles
        for i, head in enumerate(heads):
            body = text[head.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
            lines = [line.strip() for line in body.splitlines() if line.strip()]
            starts = [next(j for j, line in enumerate(lines) if line.startswith(p)) for p in BLOCK_LINES]
            assert starts == sorted(starts), (i + 1, lines)
            value = {p: lines[j][len(p):].strip() for p, j in zip(BLOCK_LINES, starts)}
            name = value["- Concept name:"]
            prompts.append(value["- Prompt:"])
            assert re.fullmatch(rf"caption-{i + 1}-[a-z0-9]+(-[a-z0-9]+)*", name), name
            uri = value["- Generated:"]
            assert uri.startswith("gs://") and f"/campaign-images/{prefix}{name}-" in uri, uri
            blob = _blob(uri)
            assert blob.exists(), uri
            blob.reload()
            assert blob.metadata["model"] == expected_model
            width, height = designer.image_gen_tool.image_size(blob.download_as_bytes())
            assert value["- Format:"].startswith("4:5 portrait") and f"({width}x{height})" in value["- Format:"], (
                value["- Format:"], width, height)
        # Design D23: the product name in every prompt, and one shared product description.
        from difflib import SequenceMatcher

        assert all("EcoFlow" in prompt for prompt in prompts), prompts
        assert all("E-c-o-F-l-o-w" in prompt for prompt in prompts), prompts  # m4-critic D26
        for other in prompts[1:]:
            match = SequenceMatcher(None, prompts[0], other, autojunk=False).find_longest_match()
            assert match.size >= 40, (prompts[0], other)
    finally:
        _delete(tool_uris)
