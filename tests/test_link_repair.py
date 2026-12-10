"""m6-director D16: signed image links repaired from get_image_links' own output (no ADK, no network)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

_PATH = Path(__file__).resolve().parents[1] / "agents" / "creative_director" / "link_repair.py"
_spec = importlib.util.spec_from_file_location("link_repair", _PATH)
assert _spec and _spec.loader
lr = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lr)

BASE = "https://storage.googleapis.com/bucket-a/campaign-images/"
QUERY = "?X-Goog-Algorithm=GOOG4-RSA-SHA256&X-Goog-Expires=86400&X-Goog-SignedHeaders=host&X-Goog-Signature="
URL1 = BASE + "caption-1-transition-ritual-drop-v2-aabff1b6.png" + QUERY + "402caf5c" * 8
URL2 = BASE + "caption-2-flavor-strategy-vibe-18fb7d1a.png" + QUERY + "9e14944d" * 8
URL3 = BASE + "caption-3-consistency-essentials-bright-50342b75.png" + QUERY + "c3d0cbc3" * 8


def _record(*urls: str) -> SimpleNamespace:
    ctx = SimpleNamespace(state={})
    response = {"status": "success", "links": [{"concept": "c", "url": u, "signed": True} for u in urls]}
    lr.after_tool_callback(SimpleNamespace(name="get_image_links"), {}, ctx, response)
    return ctx


def test_one_changed_character_in_the_file_name_is_repaired() -> None:
    # The 8.8 defect: …18fb7d1a.png copied as …18fb7a1a.png.
    known = _record(URL1, URL2, URL3).state[lr.STATE_KEY]
    broken = URL2.replace("18fb7d1a", "18fb7a1a")
    text, n = lr.repair_text(f"- [Caption 2]({broken})\n- [Caption 1]({URL1})", known)
    assert n == 1
    assert f"({URL2})" in text and broken not in text and f"({URL1})" in text


def test_changed_signature_is_repaired_by_path() -> None:
    known = _record(URL1).state[lr.STATE_KEY]
    broken = URL1[:-3] + "fff"
    assert lr.repair_text(broken, known) == (URL1, 1)


def test_unknown_and_exact_urls_are_left_alone() -> None:
    known = _record(URL1).state[lr.STATE_KEY]
    other = "https://storage.googleapis.com/other-bucket/campaign-images/caption-1-transition-ritual-drop-v2-aabff1b6.png?x=1"
    unrelated = BASE + "logo-sheet.png?x=1"
    text = f"{URL1} {other} {unrelated}"
    assert lr.repair_text(text, known) == (text, 0)


def test_pm_request_repaired_in_place() -> None:
    ctx = _record(URL2)
    args = {"request": f"Links expire 24 h after the run:\n- [Caption 2]({URL2.replace('7d1a', '7a1a')})"}
    assert lr.before_tool_callback(SimpleNamespace(name="project_manager"), args, ctx) is None
    assert URL2 in args["request"]


def test_other_tools_untouched() -> None:
    ctx = _record(URL2)
    args = {"request": URL2.replace("7d1a", "7a1a")}
    lr.before_tool_callback(SimpleNamespace(name="critic"), args, ctx)
    assert "7a1a" in args["request"]


def test_final_text_repaired_and_thoughts_skipped() -> None:
    ctx = _record(URL2)
    broken = URL2.replace("7d1a", "7a1a")
    text_part = SimpleNamespace(text=f"[Caption 2]({broken})", thought=False)
    thought = SimpleNamespace(text=broken, thought=True)
    response = SimpleNamespace(content=SimpleNamespace(parts=[thought, text_part]))
    assert lr.after_model_callback(ctx, response) is response
    assert URL2 in text_part.text and thought.text == broken


def test_no_change_returns_none() -> None:
    ctx = _record(URL2)
    response = SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(text=f"[c]({URL2})", thought=False)]))
    assert lr.after_model_callback(ctx, response) is None


def test_links_kept_across_calls_in_session_state() -> None:
    ctx = _record(URL1)
    lr.after_tool_callback(SimpleNamespace(name="get_image_links"), {}, ctx, {"links": [{"url": URL2}]})
    assert set(ctx.state[lr.STATE_KEY]) == {lr._path(URL1), lr._path(URL2)}
    assert not lr.STATE_KEY.startswith("temp:")


def test_director_wires_link_repair(import_agent, monkeypatch) -> None:
    from campaign_foundry import config as cfg

    monkeypatch.setattr(cfg, "load_settings", lambda start=None: {})
    module = import_agent("creative_director")
    agent = module.root_agent
    names = lambda cbs: [f"{cb.__module__}.{cb.__name__}" for cb in cbs]  # noqa: E731
    assert any(n.endswith("link_repair.before_tool_callback") for n in names(agent.before_tool_callback))
    assert any(n.endswith("link_repair.after_tool_callback") for n in names(agent.after_tool_callback))
    assert agent.after_model_callback.__name__ == "after_model_callback"
