"""D5 revision cap (agents/creative_director/revision_guard.py), tested without ADK or a model."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

_PATH = Path(__file__).resolve().parents[1] / "agents" / "creative_director" / "revision_guard.py"
_spec = importlib.util.spec_from_file_location("revision_guard", _PATH)
assert _spec and _spec.loader
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(state={})


def _call(name: str, ctx: SimpleNamespace, response: object = "ok") -> dict | None:
    """Simulate ADK: before-callback, tool (unless blocked), after-callback."""
    tool = SimpleNamespace(name=name)
    blocked = guard.before_tool_callback(tool=tool, args={}, tool_context=ctx)
    guard.after_tool_callback(tool=tool, args={}, tool_context=ctx, tool_response=blocked or response)
    return blocked


def test_cap_is_two_rounds() -> None:
    assert guard.MAX_REVISION_ROUNDS == 2
    assert guard.MAX_COMPLETED_CALLS == 3


@pytest.mark.parametrize("name", ["copywriter", "designer", "critic"])
def test_first_pass_plus_two_revisions_then_blocked(name: str) -> None:
    ctx = _ctx()
    for _ in range(3):
        assert _call(name, ctx) is None
    blocked = _call(name, ctx)
    assert blocked and blocked["status"] == "revision_cap_reached"
    assert "project_manager" in blocked["message"]
    # Stays blocked.
    assert _call(name, ctx)


@pytest.mark.parametrize("name", ["brand_strategist", "project_manager", "get_image_links", "display_image"])
def test_unguarded_tools_never_blocked(name: str) -> None:
    ctx = _ctx()
    for _ in range(10):
        assert _call(name, ctx) is None


def test_counters_are_per_tool() -> None:
    ctx = _ctx()
    for _ in range(3):
        _call("copywriter", ctx)
    assert _call("copywriter", ctx)
    assert _call("designer", ctx) is None
    assert _call("critic", ctx) is None


def test_rate_limited_calls_do_not_use_a_round() -> None:
    ctx = _ctx()
    assert _call("copywriter", ctx, "Error 429 RESOURCE_EXHAUSTED") is None
    for _ in range(3):
        assert _call("copywriter", ctx) is None
    assert _call("copywriter", ctx)


def test_total_attempts_bounded_even_if_every_call_looks_failed() -> None:
    ctx = _ctx()
    results = [_call("designer", ctx, "rate limit hit") for _ in range(20)]
    allowed = sum(r is None for r in results)
    assert allowed == guard.MAX_ATTEMPTS


def test_counters_use_temp_state_only() -> None:
    # temp: keys are per-invocation in ADK, so a new user message starts from zero.
    ctx = _ctx()
    _call("critic", ctx)
    assert ctx.state and all(k.startswith("temp:") for k in ctx.state)


def test_new_invocation_resets() -> None:
    ctx = _ctx()
    for _ in range(4):
        _call("copywriter", ctx)
    assert _call("copywriter", _ctx()) is None  # fresh temp state


def test_director_wires_callbacks() -> None:
    src = (_PATH.parent / "agent.py").read_text()
    assert "before_tool_callback=[before_tool_callback," in src
    assert "after_tool_callback=[after_tool_callback," in src


def test_prompt_matches_d5() -> None:
    src = (_PATH.parent / "prompt.py").read_text()
    assert "Maximum 1 revision round" not in src
    assert "at most 2 revision rounds" in src
    assert "NOT_REVIEWED" in src  # K7
    assert "REVISION CAP REACHED" in src and "REVISION CAP REACHED" in guard._cap_message("copywriter")


def test_failed_image_review_does_not_use_a_round() -> None:
    # D12: a Critic reply whose image reviews failed (e.g. a transient 403) is retried, not counted.
    ctx = _ctx()
    failed = "VISUALS ... Issues: Caption 1: review failed: no read access to GCS URI (403 PERMISSION_DENIED)"
    assert _call("critic", ctx, failed) is None
    for _ in range(3):
        assert _call("critic", ctx) is None
    assert _call("critic", ctx)


def test_review_failed_marker_is_critic_only() -> None:
    ctx = _ctx()
    for _ in range(3):
        assert _call("designer", ctx, "review failed: something") is None
    assert _call("designer", ctx)
