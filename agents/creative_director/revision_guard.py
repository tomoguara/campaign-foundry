"""Hard cap on the Critic revision loop (D5, project_context.md §3.3).

The prompt tells the Director to loop until APPROVED with at most
MAX_REVISION_ROUNDS rounds. This module enforces the same cap in code, because a
count the model keeps "in its head" can drift once event compaction summarizes
earlier turns.

How it counts:
  * Each guarded specialist gets 1 first call + MAX_REVISION_ROUNDS more calls
    (Copywriter/Designer revisions, Critic re-reviews) per invocation.
  * Counters live in `temp:` session state, which ADK keeps for one invocation
    and never persists. A new user message starts at zero, so post-delivery
    revision requests ("make the copy warmer") are not blocked.
  * Calls whose output looks like a rate-limit failure are not counted as
    completed work, so the prompt-level 429 retry does not use up a round.
    Total attempts are still bounded (2 x the completed-call limit), so a
    misdetected failure cannot open an unbounded loop.
  * The same goes for a Critic reply with a failed image review ("review failed:",
    e.g. a transient 403 reading the image, m6-director D12): the images were not
    judged, so the prompt retries the review instead of regenerating them, and
    that retry does not use up a round either.

No ADK imports: the callbacks only use `tool.name` and `tool_context.state`,
which keeps the logic testable without a model or network.
"""

from typing import Any

MAX_REVISION_ROUNDS = 2
MAX_COMPLETED_CALLS = 1 + MAX_REVISION_ROUNDS
MAX_ATTEMPTS = 2 * MAX_COMPLETED_CALLS

# AgentTool names are the remote agents' ADK names (§2.5).
GUARDED_TOOLS = ("copywriter", "designer", "critic")

# Same markers the prompt's rate-limit handling looks for.
FAILURE_MARKERS = ("429", "resource_exhausted", "rate limit")

# Per-tool extra markers: the Critic's wording for an image it could not read (D12).
TOOL_FAILURE_MARKERS = {"critic": ("review failed:",)}

_PREFIX = "temp:revision_guard:"


def _done_key(name: str) -> str:
    return f"{_PREFIX}{name}:done"


def _attempts_key(name: str) -> str:
    return f"{_PREFIX}{name}:attempts"


def _looks_failed(response: Any, name: str = "") -> bool:
    text = str(response).lower()
    markers = FAILURE_MARKERS + TOOL_FAILURE_MARKERS.get(name, ())
    return any(marker in text for marker in markers)


def _cap_message(name: str) -> str:
    if name == "critic":
        action = "Do not request another review."
    else:
        action = f"Do not call {name} again for this request."
    return (
        f"REVISION CAP REACHED: {name} has already run its first pass plus "
        f"{MAX_REVISION_ROUNDS} revision rounds for this request. {action} "
        "Proceed to project_manager with the LATEST versions, and state the last "
        "Critic verdict and score openly in the final presentation. Do not claim "
        "the work was approved unless the last review said APPROVED."
    )


def before_tool_callback(tool: Any, args: dict[str, Any], tool_context: Any) -> dict[str, Any] | None:
    """Block a guarded specialist once its per-invocation budget is spent."""
    name = getattr(tool, "name", "")
    if name not in GUARDED_TOOLS:
        return None
    state = tool_context.state
    done = state.get(_done_key(name), 0)
    attempts = state.get(_attempts_key(name), 0)
    if done >= MAX_COMPLETED_CALLS or attempts >= MAX_ATTEMPTS:
        return {"status": "revision_cap_reached", "message": _cap_message(name)}
    state[_attempts_key(name)] = attempts + 1
    return None


def after_tool_callback(
    tool: Any, args: dict[str, Any], tool_context: Any, tool_response: Any
) -> dict[str, Any] | None:
    """Count a guarded call as completed unless its output looks like a transient failure."""
    name = getattr(tool, "name", "")
    # ADK runs after-callbacks even when before_tool_callback blocked the call.
    blocked = isinstance(tool_response, dict) and tool_response.get("status") == "revision_cap_reached"
    if name in GUARDED_TOOLS and not blocked and not _looks_failed(tool_response, name):
        state = tool_context.state
        state[_done_key(name)] = state.get(_done_key(name), 0) + 1
    return None
