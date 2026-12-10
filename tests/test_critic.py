"""Critic contract (m4-critic design D2-D21; spec critic).

Offline tests patch `genai.Client`, so they make no cloud call. The `live` tests call
the text model with real images: the committed fixtures in tests/fixtures/images/,
uploaded once to GCS_IMAGES_BUCKET under campaign-images/fixture-* (design D20). They
generate no image.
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
from campaign_foundry.captions import check_captions

REPO_ROOT = Path(__file__).resolve().parent.parent
CRITIC_DIR = REPO_ROOT / "agents" / "critic"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
IMAGES = FIXTURES / "images"
STARTER_DESCRIPTION = "Creative critic for reviewing campaign materials and providing constructive feedback"
BLOCK_HEAD = re.compile(r'^\*\*For Caption (\d+): "(.+)"\*\*[ \t]*$', re.MULTILINE)


def read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Fixtures (tasks 1.1, 1.3, design D20)
# --------------------------------------------------------------------------- #

FIXTURE_IMAGES = (
    "strong-1-readiness-ecosystem.png",
    "strong-2-cognitive-performance.png",
    "strong-3-deskscape-utility.png",
    "breach-2-apple-logo-misspelt.png",
    "breach-3-anker-misspelt.png",
)


@pytest.mark.parametrize("name", FIXTURE_IMAGES)
def test_fixture_images_are_portrait_pngs(name: str) -> None:
    data = (IMAGES / name).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", data[16:24]) == (928, 1152)


def test_strong_captions_meet_the_contract() -> None:
    assert check_captions(read("ecoflow-captions.md")) == []


def test_weak_captions_break_the_contract() -> None:
    problems = check_captions(read("weak-captions.md"))
    for expected in ("expected 3 caption titles, found 2",
                     "caption 1: expected one 'CTA:' line", "caption 2: expected one 'CTA:' line",
                     "caption 1: 2 hashtags", "caption 2: 2 hashtags"):
        assert any(expected in p for p in problems), (expected, problems)


def test_design_fixture_has_three_strong_blocks() -> None:
    text = read("ecoflow-design.md")
    heads = list(BLOCK_HEAD.finditer(text))
    assert [int(m.group(1)) for m in heads] == [1, 2, 3]
    names = re.findall(r"^- Concept name: (\S+)$", text, re.MULTILINE)
    assert [n.split("-")[:2] for n in names] == [["caption", "1"], ["caption", "2"], ["caption", "3"]]
    uris = re.findall(r"^- Generated: (\S+)$", text, re.MULTILINE)
    assert uris == [f"gs://{{bucket}}/campaign-images/fixture-{n}" for n in FIXTURE_IMAGES[:3]]
    assert re.findall(r"^- Format: (.+)$", text, re.MULTILINE) == ["4:5 portrait (928x1152)"] * 3


# --------------------------------------------------------------------------- #
# Verdict parser (task 2.1, design D18)
# --------------------------------------------------------------------------- #

from campaign_foundry.verdict import (  # noqa: E402
    VerdictFormatError,
    caption_numbers,
    parse_verdict,
    rule_problems,
)

STRONG_VERDICT = read("verdicts/strong.md")
WEAK_VERDICT = read("verdicts/weak.md")


def test_strong_golden_verdict() -> None:
    v = parse_verdict(STRONG_VERDICT)
    assert (v.posts.score, v.posts.status) == (8, "APPROVED")
    assert (v.visuals.score, v.visuals.status) == (8, "APPROVED")
    assert v.all_approved and v.overall_score == 8
    assert v.visuals.issues == () and v.priority_revisions == ()
    assert caption_numbers(v.posts.suggestions) == {2}
    assert rule_problems(v) == []


def test_weak_golden_verdict() -> None:
    v = parse_verdict(WEAK_VERDICT)
    assert (v.posts.score, v.posts.status) == (3, "NEEDS_REVISION")
    assert v.posts.issues[0].startswith("All captions:")
    assert len(v.posts.issues) == 3 and caption_numbers(v.posts.issues) == {1, 2}
    assert not v.all_approved and v.overall_score == 2
    assert v.priority_revisions == ("All captions: add the missing third caption and a CTA line to each caption.",)
    assert rule_problems(v) == []


def test_not_reviewed_visuals() -> None:
    text = (STRONG_VERDICT.replace("- Score: 8/10\n- Status: APPROVED\n- What Works: Caption 1",
                                   "- Score: N/A\n- Status: NOT_REVIEWED\n- What Works: Caption 1"))
    v = parse_verdict(text)
    assert v.visuals.score is None and v.visuals.status == "NOT_REVIEWED"
    assert rule_problems(v) == []


def test_continuation_lines_join_the_field() -> None:
    text = STRONG_VERDICT.replace("may read as jargon", "may read as\n  jargon")
    assert "may read as jargon" in parse_verdict(text).posts.issues[0]


@pytest.mark.parametrize(
    ("mutate", "field"),
    [
        (lambda s: s.replace("**VISUALS REVIEW:**\n", ""), "VISUALS REVIEW"),
        (lambda s: s.replace("- Status: APPROVED\n- What Works: Caption 1", "- Status: NEEDS REVISION\n- What Works: Caption 1"), "VISUALS Status"),
        (lambda s: s.replace("- Score: 8/10\n- Status: APPROVED\n- What Works: All", "- Score: 11/10\n- Status: APPROVED\n- What Works: All"), "POSTS Score"),
        (lambda s: s.replace("- Score: 8/10\n- Status: APPROVED\n- What Works: All", "- Score: N/A\n- Status: APPROVED\n- What Works: All"), "POSTS Score"),
        (lambda s: "Here is my review:\n\n" + s, "text before"),
        (lambda s: s + "\n\nLet me know if you need anything else.", "Overall Score"),
        (lambda s: s.replace("- All Approved: YES", "- All Approved: Yes"), "All Approved"),
        (lambda s: s.replace("- Suggestions: None\n", ""), "Suggestions"),
        (lambda s: s.replace("**POSTS REVIEW:**", "**POSTS REVIEW:**\n- Score: 8/10", 1), "twice"),
    ],
    ids=["missing-section", "status-typo", "score-11", "posts-na", "preamble", "closing", "yes-case",
         "missing-field", "duplicate-field"],
)
def test_parser_rejects_drift(mutate, field: str) -> None:
    with pytest.raises(VerdictFormatError, match=field):
        parse_verdict(mutate(STRONG_VERDICT))


def test_rule_problems_flag_inconsistent_aggregation() -> None:
    text = (WEAK_VERDICT.replace("- All Approved: NO", "- All Approved: YES")
            .replace("- Overall Score: 2/10", "- Overall Score: 3/10"))
    problems = rule_problems(parse_verdict(text))
    assert any("All Approved is YES" in p for p in problems)
    assert any("expected 2/10" in p for p in problems)


# --------------------------------------------------------------------------- #
# Review tool (tasks 3.1-3.4, design D10-D13)
# --------------------------------------------------------------------------- #

URI = "gs://test-bucket/campaign-images/caption-2-cognitive-performance-3e48632a.png"
CONTEXT = "Product: EcoFlow Smart Water Bottle. Caption: **Caption 2: Compounding Cognitive Focus (Inspirational)** ..."


@pytest.fixture
def tool(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.syspath_prepend(str(CRITIC_DIR))
    sys.modules.pop("image_review_tool", None)
    import image_review_tool

    yield image_review_tool
    sys.modules.pop("image_review_tool", None)


def review_json(score=8, status="APPROVED", violations=(), issues="None", suggestions="None") -> str:
    import json

    return json.dumps({"score": score, "approval_status": status, "what_works": "Clean product shot.",
                       "issues": issues, "suggestions": suggestions, "rule_violations": list(violations)})


class FakeGenai:
    """Stands in for genai.Client; records each async generate_content call."""

    def __init__(self, text: str | None = None, exc: Exception | None = None, delay: float = 0.0):
        self.text, self.exc, self.delay = text if text is not None else review_json(), exc, delay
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
                return SimpleNamespace(text=fake.text)

        return SimpleNamespace(aio=SimpleNamespace(models=_Models()))


@pytest.fixture
def gen(tool, monkeypatch: pytest.MonkeyPatch) -> FakeGenai:
    fake = FakeGenai()
    monkeypatch.setattr(tool.genai, "Client", fake)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "proj-1")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3-flash-preview")
    monkeypatch.delenv("IMAGE_BACKEND", raising=False)
    return fake


def review(tool, uri: str = URI, context: str = CONTEXT) -> dict:
    return asyncio.run(tool.review_image(uri, "caption-2-cognitive-performance", context))


def test_model_call_config(tool, gen) -> None:
    review(tool)
    (call,) = gen.calls
    assert gen.clients == [{"vertexai": True, "project": "proj-1", "location": "global"}]
    assert call["model"] == "gemini-3-flash-preview"
    image, prompt = call["contents"]
    assert image.file_data.file_uri == URI and image.file_data.mime_type == "image/png"
    assert "Compounding Cognitive Focus" in prompt
    config = call["config"]
    assert config.response_schema is tool._GeminiReview
    assert config.response_mime_type == "application/json"
    assert config.temperature == 0.2
    retry = config.http_options.retry_options
    assert (retry.attempts, retry.exp_base, retry.initial_delay) == (3, 2, 5)
    assert retry.http_status_codes == [429, 500, 503, 504]
    assert config.http_options.timeout == 120_000


def test_no_model_returns_error_without_a_model_call(tool, gen, monkeypatch: pytest.MonkeyPatch) -> None:
    """m6-director task 1.2 (K14): no fallback model; an error result, not a raise."""
    monkeypatch.delenv("GEMINI_MODEL")
    result = review(tool)
    assert gen.calls == [] and gen.clients == []
    assert result["status"] == "error"
    assert "gemini.model" in result["error"] and "GEMINI_MODEL" in result["error"]


@pytest.mark.parametrize(("ext", "mime"), [("png", "image/png"), ("jpg", "image/jpeg"),
                                           ("jpeg", "image/jpeg"), ("webp", "image/webp")])
def test_mime_type_from_extension(tool, gen, ext: str, mime: str) -> None:
    review(tool, URI.replace(".png", f".{ext}"))
    assert gen.calls[0]["contents"][0].file_data.mime_type == mime


def test_unsupported_extension(tool, gen) -> None:
    result = review(tool, URI.replace(".png", ".gif"))
    assert result["status"] == "error" and "unsupported image type 'gif'" in result["error"]
    assert gen.clients == []


def test_non_gs_uri_rejected_without_a_client(tool, gen) -> None:
    result = review(tool, "https://storage.googleapis.com/test-bucket/x.png?X-Goog-Signature=abc")
    assert result == {"status": "error", "concept_name": "caption-2-cognitive-performance",
                      "error": result["error"]}
    assert "a gs:// URI is required" in result["error"]
    assert gen.clients == []


def test_prompt_has_the_rules_without_context(tool, gen) -> None:
    review(tool, context="")
    prompt = gen.calls[0]["contents"][1]
    for phrase in ("HARD rules", "real brand logo or wordmark", "missing from the product, or misspelt",
                   "prominent readable text", "recognisable real person", "a product different",
                   "SOFT rules", "keyboard key legends", "different cap or handle", "carry no visible mark",
                   "rule_violations", "never a\ngeneral direction"):
        assert phrase in prompt, phrase


@pytest.mark.parametrize(
    ("model_answer", "expected"),
    [
        (dict(score=8, status="APPROVED"), (8, "APPROVED")),
        (dict(score=8, status="NEEDS_REVISION"), (8, "APPROVED")),       # status follows the score
        (dict(score=6, status="APPROVED"), (6, "NEEDS_REVISION")),
        (dict(score=9, status="APPROVED", violations=["Apple logo on the laptop lid"]), (6, "NEEDS_REVISION")),
        (dict(score=4, status="NEEDS_REVISION", violations=["name misspelt as ΞcoFlow"]), (4, "NEEDS_REVISION")),
    ],
    ids=["approved", "status-overridden-up", "status-overridden-down", "breach-capped", "breach-low"],
)
def test_score_cap_and_status(tool, gen, model_answer: dict, expected: tuple) -> None:
    gen.text = review_json(**model_answer)
    result = review(tool)
    assert (result["score"], result["approval_status"]) == expected


def test_breach_is_named_first_in_issues(tool, gen) -> None:
    gen.text = review_json(score=8, violations=["Apple logo on the laptop lid", "name misspelt as ΞcoFlow."],
                           issues="Slightly cool colour grade.")
    issues = review(tool)["issues"]
    assert issues == "Rule breach: Apple logo on the laptop lid; name misspelt as ΞcoFlow. Slightly cool colour grade."


def test_success_result_is_a_flat_dict(tool, gen) -> None:
    result = review(tool)
    assert type(result) is dict
    assert set(result) == {"status", "concept_name", "score", "approval_status", "what_works", "issues",
                           "suggestions"}
    assert result["status"] == "success" and None not in result.values()


def _api_error(code: int, message: str):
    from google.genai import errors

    return errors.APIError(code, {"error": {"code": code, "message": message, "status": "X"}})


@pytest.mark.parametrize(
    ("make_exc", "expected"),
    [
        (lambda: _api_error(404, "Object not found"), ["not found", "deleted or the URI is stale"]),
        (lambda: _api_error(403, "PERMISSION_DENIED"), ["no read access", "roles/storage.objectViewer"]),
        (lambda: _api_error(400, "Unable to process input image"), ["unsupported or unreadable image"]),
        (lambda: _api_error(429, "Resource exhausted"), ["429", "review quota exhausted", "try again"]),
        (lambda: RuntimeError("boom"), ["RuntimeError: boom"]),
    ],
    ids=["not-found", "forbidden", "bad-image", "quota", "other"],
)
def test_errors_map_to_hints(tool, gen, make_exc, expected) -> None:
    gen.exc = make_exc()
    result = review(tool)
    assert result["status"] == "error" and "score" not in result
    assert result["concept_name"] == "caption-2-cognitive-performance"
    for phrase in expected:
        assert phrase in result["error"], (phrase, result["error"])


@pytest.mark.parametrize("text", ["not json", "", '{"score": 15, "approval_status": "APPROVED"}'],
                         ids=["garbage", "empty", "out-of-range"])
def test_invalid_answer(tool, gen, text: str) -> None:
    gen.text = text
    result = review(tool)
    assert result["status"] == "error" and "invalid answer from the review model" in result["error"]


PH_URI = "gs://test-bucket/campaign-images/ph-caption-2-cognitive-performance-3e48632a.png"


@pytest.mark.parametrize(
    ("backend", "uri", "skipped"),
    [
        ("placeholder", PH_URI, True),
        ("placeholder", URI, False),       # real image under a development config
        (None, PH_URI, False),             # deployed: the setting is never passed
        ("gemini", PH_URI, False),
        (None, URI, False),
    ],
    ids=["both-keys", "setting-only", "prefix-only-unset", "prefix-only-gemini", "neither"],
)
def test_two_key_placeholder_rule(tool, gen, monkeypatch: pytest.MonkeyPatch, backend, uri, skipped) -> None:
    if backend:
        monkeypatch.setenv("IMAGE_BACKEND", backend)
    result = review(tool, uri)
    if skipped:
        assert result == {"status": "success", "concept_name": "caption-2-cognitive-performance",
                          "what_works": "Placeholder image (development backend): content not reviewed."}
        assert gen.clients == []
    else:
        assert result["score"] == 8 and len(gen.calls) == 1


def test_reviews_in_one_step_run_concurrently(tool, gen) -> None:
    gen.delay = 0.2

    async def three():
        return await asyncio.gather(*[tool.review_image(URI, f"caption-{n}-x", CONTEXT) for n in (1, 2, 3)])

    start = time.perf_counter()
    results = asyncio.run(three())
    assert time.perf_counter() - start < 0.5
    assert [r["status"] for r in results] == ["success"] * 3


# --------------------------------------------------------------------------- #
# Agent wiring and instruction (task 4.1, design D2-D9, D14, D16)
# --------------------------------------------------------------------------- #


@pytest.fixture
def critic(import_agent, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(cfg, "load_settings", lambda start=None: {})  # offline: no developer files
    return import_agent("critic")


def _locked_format() -> str:
    """The verdict format block in project context §3.2 (the locked contract)."""
    text = (REPO_ROOT / "docs" / "design-docs" / "project_context.md").read_text(encoding="utf-8")
    section = text[text.index("### 3.2 The Critic's Strict Verdict Format"):]
    return section.split("```", 2)[1].strip("\n")


def test_one_function_tool_wrapping_review_image(critic) -> None:
    from google.adk.tools import FunctionTool

    agent = critic.root_agent
    assert agent.name == "critic"
    assert len(agent.tools) == 1 and isinstance(agent.tools[0], FunctionTool)
    assert agent.tools[0].func is critic.review_image


def test_agent_keeps_starter_description_and_config(critic) -> None:
    agent = critic.root_agent
    assert agent.description == STARTER_DESCRIPTION
    assert agent.instruction == critic.SYSTEM_INSTRUCTION
    assert agent.generate_content_config is critic.GENERATE_CONTENT_CONFIG


def test_instruction_holds_the_locked_format_verbatim(critic) -> None:
    assert _locked_format() in critic.SYSTEM_INSTRUCTION


def test_instruction_states_the_contract(critic) -> None:
    text = critic.SYSTEM_INSTRUCTION
    for phrase in (
        "RE-REVIEW (after revision round N of 2)",
        "Review it fresh",
        "captions only, images only, or both",
        '"caption-2-..." is\ncaption 2',
        '"Caption N:"', '"All captions:"',
        "never a general direction",
        "exactly 3 captions", "**Caption N: Title (Register)**", "5-10 hashtags", "exactly one CTA line",
        "anything the brief says to avoid", "score of at most 6",
        "never list a check that passes",
        "Call `review_image` once per image",
        "Call `review_image` for every gs:// URI in one step",
        "the full text of the caption this\nimage belongs to",
        "use the lowest score",
        "Caption N: no image was generated",
        "Caption N: review failed:",
        '"Generated: ERROR - ...", has no image', "never for a designer error",
        "never report a caption that does not exist",
        'never "Caption 1 & 2:"', "VISUALS covers only the captions that are present",
        "or N/A (still NEEDS_REVISION) if no image was reviewed",
        "Rule breach:",
        "Caption N: placeholder, not reviewed",
        "Placeholder images (development backend): content not\n  reviewed",
        "1:1 must be 1024x1024 and 4:5 must be 928x1152",
        "NOT_REVIEWED",
        "All Approved is YES only if POSTS is APPROVED and VISUALS is APPROVED or NOT_REVIEWED",
        "Overall Score is the lower of the POSTS score and the VISUALS score",
        "Review only",
        "no introduction and no closing remarks",
        "Write in English",
    ):
        assert phrase in text, phrase


def test_instruction_names_no_other_specialist(critic) -> None:
    for absent in ("Brand Strategist", "Copywriter", "Project Manager"):
        assert absent not in critic.SYSTEM_INSTRUCTION, absent


# --------------------------------------------------------------------------- #
# Live tests (tasks 1.4, 4.3, 4.4, design D20-D21). Text-model calls only: the
# images are the committed fixtures, uploaded once as campaign-images/fixture-*.
# --------------------------------------------------------------------------- #

WEAK_IMAGE = "weak-solid.png"
JOINED_CAPTIONS = re.compile(r"Captions? \d+\s*(?:&|and|-|,|/)\s*\d+")
_UPLOADED: dict[str, str] = {}


def _live_settings(monkeypatch: pytest.MonkeyPatch) -> str:
    import os

    monkeypatch.delenv(cfg.CONFIG_PATH_ENV, raising=False)  # live: the developer's real settings
    cfg.load_settings(REPO_ROOT)
    bucket = os.environ["GCS_IMAGES_BUCKET"]
    print(f"\n[live] text model={os.environ.get('GEMINI_MODEL')}  "
          f"IMAGE_BACKEND={os.environ.get('IMAGE_BACKEND') or 'gemini'}  bucket={bucket}")
    return bucket


def solid_png(width: int = 928, height: int = 1152, rgb: bytes = b"\x6b\x8e\x9f") -> bytes:
    """The weak sample: one flat colour, no product, no scene (like a placeholder)."""
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    raw = (b"\x00" + rgb * width) * height
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 9))
            + chunk(b"IEND", b""))


def fixture_uris(bucket: str) -> dict[str, str]:
    """Upload each missing fixture to campaign-images/fixture-<name> once (task 1.4, D20).

    The objects are kept: later runs find them and upload nothing.
    """
    if _UPLOADED.get("_bucket") == bucket:
        return _UPLOADED
    from google.cloud import storage

    client = storage.Client()
    files = {name: (IMAGES / name).read_bytes() for name in FIXTURE_IMAGES} | {WEAK_IMAGE: solid_png()}
    for name, data in files.items():
        blob = client.bucket(bucket).blob(f"campaign-images/fixture-{name}")
        if not blob.exists():
            blob.upload_from_string(data, content_type="image/png")
            print(f"[live] uploaded {blob.name}")
        _UPLOADED[name] = f"gs://{bucket}/{blob.name}"
    _UPLOADED["_bucket"] = bucket
    return _UPLOADED


def _key_strategic_insights() -> str:
    research = read("ecoflow-research.md")
    return research[research.index("**Key Strategic Insights:**"):].strip()


def campaign_request(bucket: str, captions: str, design: str, without_image: str = "none", label: str = "") -> str:
    brief = (REPO_ROOT / "data" / "briefs" / "ecoflow.md").read_text(encoding="utf-8").strip()
    head = f"{label}\n\n" if label else ""
    return (f"{head}Review these campaign materials.\n\nCAMPAIGN BRIEF:\n\n{brief}\n\n"
            f"KEY STRATEGIC INSIGHTS:\n\n{_key_strategic_insights()}\n\n"
            f"INSTAGRAM CAPTIONS:\n\n{captions.strip()}\n\n"
            f"DESIGNER BLOCKS:\n\n{design.replace('{bucket}', bucket).strip()}\n\n"
            f"Captions without an image: {without_image}\n")


def _ask_critic(agent, text: str) -> tuple[str, list[dict], list[dict]]:
    """Run the agent once; return its final text, the review_image calls, and their results."""
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    async def run():
        runner = InMemoryRunner(agent=agent, app_name="critic-live-test")
        session = await runner.session_service.create_session(app_name="critic-live-test", user_id="test")
        message = types.Content(role="user", parts=[types.Part(text=text)])
        final, calls, results = "", [], []
        async for event in runner.run_async(user_id="test", session_id=session.id, new_message=message):
            calls += [dict(c.args or {}) for c in event.get_function_calls() or [] if c.name == "review_image"]
            results += [dict(r.response or {}) for r in event.get_function_responses() or []
                        if r.name == "review_image"]
            if event.is_final_response() and event.content and event.content.parts:
                final = "".join(part.text or "" for part in event.content.parts)
        return final, calls, results

    return asyncio.run(run())


@pytest.fixture
def live_tool(monkeypatch: pytest.MonkeyPatch):
    bucket = _live_settings(monkeypatch)
    monkeypatch.syspath_prepend(str(CRITIC_DIR))
    sys.modules.pop("image_review_tool", None)
    import image_review_tool

    yield image_review_tool, fixture_uris(bucket)
    sys.modules.pop("image_review_tool", None)


def _live_review(tool, uri: str, concept: str) -> dict:
    context = ("Product: EcoFlow Smart Water Bottle, matte charcoal grey stainless steel, the name "
               "\"EcoFlow\" printed on it. Audience: health-focused millennials. Voice: science-first, calm.")
    start = time.perf_counter()
    result = asyncio.run(tool.review_image(uri, concept, context))
    print(f"[live] {concept}: {time.perf_counter() - start:.1f}s {result}")
    return result


@pytest.mark.live
def test_live_tool_strong_image_approved(live_tool) -> None:
    tool, uris = live_tool
    result = _live_review(tool, uris["strong-1-readiness-ecosystem.png"], "caption-1-readiness-ecosystem")
    assert result["status"] == "success" and result["approval_status"] == "APPROVED", result
    assert "Rule breach" not in result["issues"]


@pytest.mark.live
@pytest.mark.parametrize("name", ["breach-2-apple-logo-misspelt.png", "breach-3-anker-misspelt.png"])
def test_live_tool_breach_flagged(live_tool, name: str) -> None:
    tool, uris = live_tool
    result = _live_review(tool, uris[name], name.removesuffix(".png"))
    assert result["status"] == "success" and result["approval_status"] == "NEEDS_REVISION", result
    assert result["issues"].startswith("Rule breach:"), result["issues"]


@pytest.mark.live
def test_live_tool_weak_image_needs_revision(live_tool) -> None:
    tool, uris = live_tool
    result = _live_review(tool, uris[WEAK_IMAGE], "caption-1-weak-solid")
    assert result["status"] == "success" and result["approval_status"] == "NEEDS_REVISION", result


@pytest.fixture
def live_critic(import_agent, monkeypatch: pytest.MonkeyPatch):
    bucket = _live_settings(monkeypatch)
    return import_agent("critic"), bucket, fixture_uris(bucket)


def _run_and_check(critic, request: str, expected_calls: int):
    """Run once; assert what is always asserted (D21); return the verdict and tool scores."""
    start = time.perf_counter()
    text, calls, results = _ask_critic(critic.root_agent, request)
    print(f"[live] critic run {time.perf_counter() - start:.1f}s, {len(calls)} review_image call(s)")
    for result in results:
        print(f"[live]   {result.get('concept_name')}: {result.get('score')} {result.get('approval_status')} "
              f"{result.get('issues', result.get('error', ''))[:160]}")
    print(text)
    verdict = parse_verdict(text)
    assert len(calls) == expected_calls, calls
    assert len({c.get("gcs_uri") for c in calls}) == expected_calls, calls
    scores = [r["score"] for r in results if r.get("score") is not None]
    if scores:
        assert verdict.visuals.score == min(scores), (verdict.visuals.score, scores)
    assert rule_problems(verdict) == [], rule_problems(verdict)
    for field in (verdict.posts.issues, verdict.posts.suggestions, verdict.visuals.issues,
                  verdict.visuals.suggestions, verdict.priority_revisions):
        for point in field:
            assert re.match(r"(Caption \d+|All captions):", point), point
            assert not JOINED_CAPTIONS.search(point), point  # one caption number per point (D3)
    return verdict, results


@pytest.mark.live
def test_live_agent_strong_sample_approved(live_critic) -> None:
    """Strict with one retry (design D21): fail only if two runs in a row say NO."""
    critic, bucket, _ = live_critic
    request = campaign_request(bucket, read("ecoflow-captions.md"), read("ecoflow-design.md"))
    outcomes = []
    for attempt in (1, 2):
        verdict, results = _run_and_check(critic, request, expected_calls=3)
        assert not any("Rule breach" in (r.get("issues") or "") for r in results), results
        approved = (verdict.posts.status == "APPROVED" and verdict.visuals.status == "APPROVED"
                    and verdict.all_approved)
        outcomes.append((verdict.posts.score, verdict.visuals.score, verdict.all_approved))
        print(f"[live] attempt {attempt}: POSTS {verdict.posts.score} VISUALS {verdict.visuals.score} "
              f"All Approved {'YES' if verdict.all_approved else 'NO'}")
        if approved:
            break
    assert approved, f"strong sample not approved in two runs: {outcomes}"


def _posts_flags_match_checker(verdict, captions: str) -> None:
    """Every POSTS hard flag must match a check_captions() problem (design D7, D21)."""
    problems = check_captions(captions)
    categories = (
        (("hashtag",), ("hashtags",)),
        (("cta",), ("'CTA:' line", "empty CTA")),
        (("three captions", "3 captions", "only 2 captions", "two captions"), ("caption titles",)),
        (("heading", "title format"), ("numbered", "register")),
    )
    heading = ("heading", "title format")
    for point in verdict.posts.issues:
        lowered = point.lower()
        for keywords, markers in categories:
            if not any(k in lowered for k in keywords):
                continue
            numbers = caption_numbers([point]) or {None}
            for n in numbers:
                def matches(problem: str) -> bool:
                    in_scope = n is None or problem.startswith(f"caption {n}:") or (
                        "caption titles" in problem and keywords != heading)  # a count is not a heading
                    return in_scope and any(m in problem for m in markers)
                assert any(matches(p) for p in problems), (point, problems)


@pytest.mark.live
def test_live_agent_weak_sample_needs_revision(live_critic) -> None:
    critic, bucket, uris = live_critic
    captions = read("weak-captions.md")
    design = (f'**For Caption 1: "Great Bottle (Inspirational)"**\n\nConcept: Plain bottle\n'
              f"- Concept name: caption-1-great-bottle\n- Prompt: A water bottle.\n"
              f"- Generated: {uris[WEAK_IMAGE]}\n- Style: Plain\n- Colors: Blue\n- Mood: Neutral\n"
              f"- Format: 4:5 portrait (928x1152)\n\n"
              f'**For Caption 2: "Buy Now (Urgency)"**\n\nConcept: Bottle sale\n'
              f"- Concept name: caption-2-buy-now\n- Prompt: A water bottle on sale.\n"
              f"- Generated: ERROR - image model refused the prompt\n- Style: Plain\n- Colors: Red\n"
              f"- Mood: Urgent\n- Format: 4:5 portrait (928x1152)\n")
    verdict, _ = _run_and_check(critic, campaign_request(bucket, captions, design, without_image="2"),
                                expected_calls=1)
    assert verdict.posts.status == "NEEDS_REVISION" and verdict.posts.score <= 6
    assert verdict.visuals.status == "NEEDS_REVISION"
    assert any("Caption 2:" in p and "no image was generated" in p for p in verdict.visuals.issues), \
        verdict.visuals.issues
    assert not any("review failed" in p for p in verdict.visuals.issues), verdict.visuals.issues
    assert 3 not in caption_numbers(verdict.visuals.issues + verdict.posts.issues), verdict
    assert not verdict.all_approved and verdict.priority_revisions
    _posts_flags_match_checker(verdict, captions)
    cta_flagged = {n for p in verdict.posts.issues if "cta" in p.lower() for n in caption_numbers([p])}
    assert {1, 2} <= cta_flagged or any(p.startswith("All captions:") and "cta" in p.lower()
                                        for p in verdict.posts.issues), verdict.posts.issues


@pytest.mark.live
def test_live_agent_breach_named_by_caption(live_critic) -> None:
    critic, bucket, uris = live_critic
    design = read("ecoflow-design.md").replace(
        "campaign-images/fixture-strong-2-cognitive-performance.png",
        "campaign-images/fixture-breach-2-apple-logo-misspelt.png")
    verdict, results = _run_and_check(critic, campaign_request(bucket, read("ecoflow-captions.md"), design),
                                      expected_calls=3)
    breach = [r for r in results if r.get("concept_name", "").startswith("caption-2")]
    assert breach and breach[0]["approval_status"] == "NEEDS_REVISION", results
    assert verdict.visuals.status == "NEEDS_REVISION" and not verdict.all_approved
    assert 2 in caption_numbers(verdict.visuals.issues), verdict.visuals.issues
    assert 2 in caption_numbers(verdict.visuals.suggestions), verdict.visuals.suggestions
    assert verdict.priority_revisions[0].startswith("Caption"), verdict.priority_revisions
