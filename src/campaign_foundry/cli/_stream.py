"""Print a Director run as it happens (m6-director design D6).

Text parts are printed as they arrive; each tool call prints one `→ <tool>` line and
each tool result one `← <tool>` line. Arguments, results and raw event JSON are
never printed: a specialist's reply reaches the user through the Director's text.
`m6-deploy` reuses this for the Agent Engine stream.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Echo = Callable[[str], None]


def _parts(event: Any) -> list[Any]:
    content = getattr(event, "content", None)
    return list(getattr(content, "parts", None) or [])


def render_event(event: Any, echo: Echo) -> None:
    """Print one ADK event: its text, and a marker per function call / response."""
    if getattr(event, "author", None) == "user":
        return
    for part in _parts(event):
        call = getattr(part, "function_call", None)
        response = getattr(part, "function_response", None)
        text = getattr(part, "text", None)
        if call is not None:
            echo(f"→ {call.name}")
        elif response is not None:
            echo(f"← {response.name}")
        elif text and not getattr(part, "thought", False):
            echo(text.rstrip("\n"))
