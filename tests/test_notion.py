"""Live check of the optional Notion setup used by the Project Manager agent (M5).

Free (Notion API reads only) but networked, so it is marked ``live`` and runs only
when asked:

    uv run pytest -m live tests/test_notion.py -s      # -s prints each database's columns

Skipped when Notion is not configured (none of the three NOTION_* values set in
.env); fails when only some are set, because the agent needs all three or none.

It calls the API directly with Notion-Version 2022-06-28, so a pass means the token
works and both databases are shared with the integration. The agent itself reaches
Notion through @notionhq/notion-mcp-server@2.6.1 (data sources; m5-project-manager D8).
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from campaign_foundry.config import load_settings

pytestmark = pytest.mark.live

REPO_ROOT = Path(__file__).resolve().parent.parent
NOTION_VERSION = "2022-06-28"  # a direct API setup check; the agent uses notion-mcp-server 2.6.1 (data sources), see m5-project-manager D8
NAMES = ("NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID")


def _norm(database_id: str) -> str:
    return database_id.replace("-", "").strip().lower()


@pytest.fixture(scope="module")
def notion() -> dict[str, str]:
    load_settings(REPO_ROOT)
    values = {name: (os.environ.get(name) or "").strip() for name in NAMES}
    set_names = [name for name, value in values.items() if value]
    if not set_names:
        pytest.skip("Notion not configured (NOTION_* empty in .env); it is optional")
    if len(set_names) != len(NAMES):
        missing = sorted(set(NAMES) - set(set_names))
        pytest.fail(f"Notion needs all three values or none; missing: {', '.join(missing)}")
    return values


def _get_database(token: str, database_id: str) -> dict[str, Any]:
    request = urllib.request.Request(
        f"https://api.notion.com/v1/databases/{database_id}",
        headers={"Authorization": f"Bearer {token}", "Notion-Version": NOTION_VERSION},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:  # message never includes the token
        hint = {
            401: "token invalid, revoked or expired",
            404: "database not added to the connection (Content access / ••• → Connections, "
            "at the database itself), wrong ID, or a different workspace",
        }.get(exc.code, "see the Notion API error code")
        pytest.fail(f"database {database_id}: HTTP {exc.code}: {hint}")


def _describe(name: str, db: dict[str, Any]) -> str:
    title = "".join(part.get("plain_text", "") for part in db.get("title", []))
    columns = ", ".join(f"{key} ({prop['type']})" for key, prop in db["properties"].items())
    return f"{name}: '{title}' -> {columns}"


def test_databases_are_readable(notion: dict[str, str]) -> None:
    token = notion["NOTION_TOKEN"]
    projects = _get_database(token, notion["NOTION_PROJECT_DATABASE_ID"])
    tasks = _get_database(token, notion["NOTION_TASKS_DATABASE_ID"])
    print("\n" + _describe("NOTION_PROJECT_DATABASE_ID", projects))
    print(_describe("NOTION_TASKS_DATABASE_ID", tasks))

    assert _norm(projects["id"]) != _norm(tasks["id"]), "both IDs point at the same database"
    for name, db in (("Projects", projects), ("Tasks", tasks)):
        types = [prop["type"] for prop in db["properties"].values()]
        assert types.count("title") == 1, f"{name} database has no title column"


def test_tasks_relate_to_projects_exactly_once(notion: dict[str, str]) -> None:
    token = notion["NOTION_TOKEN"]
    projects_id = _norm(notion["NOTION_PROJECT_DATABASE_ID"])
    tasks = _get_database(token, notion["NOTION_TASKS_DATABASE_ID"])

    relations = [
        key
        for key, prop in tasks["properties"].items()
        if prop["type"] == "relation" and _norm(prop["relation"].get("database_id", "")) == projects_id
    ]
    # Zero: tasks cannot be linked to their project. Two or more: the agent cannot
    # tell which one to fill.
    assert len(relations) == 1, (
        f"Tasks should have exactly one relation to Projects, found {len(relations)}: {relations}"
    )
