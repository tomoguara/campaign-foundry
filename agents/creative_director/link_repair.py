"""Signed image links repaired from the tool's own output (m6-director design D16).

`get_image_links` returns V4 signed URLs of about 900 characters. The Director (an
LLM) copies them into the Project Manager request and into FINAL, and one changed
character breaks the signature (HTTP 403): seen in task 8.8, where `…18fb7d1a.png`
became `…18fb7a1a.png`. A prompt rule cannot make long copies reliable, so code
puts the exact URLs back:

  * `after_tool_callback` records every URL `get_image_links` returned, keyed by its
    object path, in session state (not `temp:`), so a follow-up turn's FINAL can
    still be repaired.
  * `before_tool_callback` repairs the `project_manager` request before it is sent.
    ADK passes the same args dict to the tool, so an in-place change is what the
    PM receives; the session's function_call event keeps the original text.
  * `after_model_callback` repairs the Director's own text (FINAL).

A storage URL is replaced only when it matches a recorded link: by the same object
path (a changed signature), or by the single closest recorded path in the same
bucket with a similarity of at least MIN_SIMILARITY (a changed file name).
Anything else is left alone: a URL the tool never signed is never invented.

No ADK imports, so the logic is testable without a model or network.
"""

from __future__ import annotations

import difflib
import re
from typing import Any
from urllib.parse import urlsplit

STATE_KEY = "image_links:signed"
LINKS_TOOL = "get_image_links"
PM_TOOL = "project_manager"
MIN_SIMILARITY = 0.9

# A signed GCS URL in prose or markdown: stops at whitespace and ) ] > " ' `.
_URL = re.compile(r"https://storage\.googleapis\.com/[^\s)\]>\"'`]+")


def _path(url: str) -> str:
    return urlsplit(url).path


def _match(url: str, known: dict[str, str]) -> str | None:
    """The recorded URL this one was meant to be, or None."""
    if url in known.values():
        return None
    path = _path(url)
    if path in known:
        return known[path]
    bucket = path.split("/", 2)[1] if path.count("/") >= 2 else ""
    scored = sorted(
        ((difflib.SequenceMatcher(None, path, p).ratio(), p) for p in known if p.split("/", 2)[1] == bucket),
        reverse=True,
    )
    if not scored or scored[0][0] < MIN_SIMILARITY:
        return None
    if len(scored) > 1 and scored[1][0] == scored[0][0]:
        return None  # ambiguous: two recorded links are equally close
    return known[scored[0][1]]


def repair_text(text: str, known: dict[str, str]) -> tuple[str, int]:
    """Replace each near-miss signed URL in text with its recorded URL; return (text, count)."""
    if not known or "storage.googleapis.com" not in text:
        return text, 0
    count = 0

    def sub(m: re.Match[str]) -> str:
        nonlocal count
        exact = _match(m.group(0), known)
        if exact is None:
            return m.group(0)
        count += 1
        return exact

    return _URL.sub(sub, text), count


def _known(state: Any) -> dict[str, str]:
    return dict(state.get(STATE_KEY) or {})


def after_tool_callback(
    tool: Any, args: dict[str, Any], tool_context: Any, tool_response: Any
) -> dict[str, Any] | None:
    """Record the URLs get_image_links signed."""
    if getattr(tool, "name", "") != LINKS_TOOL or not isinstance(tool_response, dict):
        return None
    known = _known(tool_context.state)
    for link in tool_response.get("links") or []:
        url = link.get("url") if isinstance(link, dict) else None
        if isinstance(url, str) and url.startswith("https://storage.googleapis.com/"):
            known[_path(url)] = url
    tool_context.state[STATE_KEY] = known
    return None


def before_tool_callback(tool: Any, args: dict[str, Any], tool_context: Any) -> dict[str, Any] | None:
    """Repair the links in the project_manager request in place."""
    if getattr(tool, "name", "") != PM_TOOL:
        return None
    request = args.get("request")
    if isinstance(request, str):
        args["request"], _ = repair_text(request, _known(tool_context.state))
    return None


def after_model_callback(callback_context: Any, llm_response: Any) -> Any | None:
    """Repair the links in the Director's own text."""
    content = getattr(llm_response, "content", None)
    parts = getattr(content, "parts", None) or []
    known = _known(callback_context.state)
    changed = 0
    for part in parts:
        text = getattr(part, "text", None)
        if isinstance(text, str) and not getattr(part, "thought", False):
            part.text, n = repair_text(text, known)
            changed += n
    return llm_response if changed else None
