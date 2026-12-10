"""`cfoundry run --dry-run`: check the configuration and print the planned run (m6-deploy design D7).

A pure function over the environment: it never imports the Director (which needs
`gemini.model`), never builds a client and never opens a socket.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from campaign_foundry.cli._common import PORT_BASE_ENV, URL_ENV, port_base, resolve_agent_url
from campaign_foundry.cli._remote import ENGINE_ENV, ENGINE_KEY, NO_ENGINE_HINT, REGION_ENV, REGION_KEY

# CLI name -> the Director's tool name (agents/creative_director/agent.py SPECIALISTS; drift-tested).
TOOL_NAMES: dict[str, str] = {
    "strategist": "brand_strategist",
    "copy": "copywriter",
    "design": "designer",
    "critic": "critic",
    "pm": "project_manager",
}
URL_KEYS: dict[str, str] = {
    "strategist": "agent_urls.strategist",
    "copy": "agent_urls.copywriter",
    "design": "agent_urls.designer",
    "critic": "agent_urls.critic",
    "pm": "agent_urls.pm",
}
MAX_REVISION_ROUNDS = 2  # creative_director/revision_guard.py (drift-tested)
REQUIRED = (("gcp.project", "GOOGLE_CLOUD_PROJECT"), ("gcp.location", "GOOGLE_CLOUD_LOCATION"), ("gemini.model", "GEMINI_MODEL"))
BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,61}[a-z0-9]$")
URL_RE = re.compile(r"^https?://[^/\s]+(/[^\s]*)?$")
CARD_PATH = "/.well-known/"
DEFAULT_MODE_LABEL = (
    "URLs from the local configuration; the deployed Director's URLs were fixed at deploy time and may differ"
)


@dataclass
class Check:
    ok: bool
    text: str


@dataclass
class DryRunReport:
    mode: str
    checks: list[Check] = field(default_factory=list)
    tools: list[tuple[str, str]] = field(default_factory=list)
    label: str = ""
    pipeline: str = ""

    @property
    def ok(self) -> bool:
        return all(check.ok for check in self.checks)

    def lines(self) -> list[str]:
        out = ["dry run: no model or network calls", f"mode: {self.mode}", "checks:"]
        out += [f"  {'ok  ' if c.ok else 'FAIL'}  {c.text}" for c in self.checks]
        out.append(f"tools ({self.label}):" if self.label else "tools:")
        out += [f"  {tool:<17} {url}" for tool, url in self.tools]
        out.append(f"pipeline: {self.pipeline}")
        failed = sum(not c.ok for c in self.checks)
        out.append("result: all checks passed" if not failed else f"result: {failed} check(s) failed")
        return out


def _value(env: Mapping[str, str], name: str) -> str:
    return (env.get(name) or "").strip()


def dry_run_report(*, local: bool, local_specialists: bool, env: Mapping[str, str] | None = None) -> DryRunReport:
    env = os.environ if env is None else env
    mode = "local Director (--local" + (", --local-specialists)" if local_specialists else ")") if local else (
        "deployed Director on Agent Engine"
    )
    report = DryRunReport(mode=mode)
    add = report.checks.append

    for key, name in REQUIRED:
        value = _value(env, name)
        add(Check(bool(value), f"{key} = {value}" if value else f"{key} is empty"))

    region = _value(env, REGION_ENV)
    if not local or region:
        good = bool(region) and region != "global"
        add(Check(good, f"{REGION_KEY} = {region}" if good else f"{REGION_KEY} must be a real region, got {region!r}"))

    bucket = _value(env, "GCS_IMAGES_BUCKET").removeprefix("gs://")
    add(Check(bool(BUCKET_RE.match(bucket)), f"gcs.images_bucket = {bucket}" if BUCKET_RE.match(bucket)
              else f"gcs.images_bucket is not a valid bucket name: {bucket!r}"))

    if not local:
        engine_id = _value(env, ENGINE_ENV)
        add(Check(bool(engine_id), f"{ENGINE_KEY} = {engine_id}" if engine_id else NO_ENGINE_HINT))

    try:
        base = port_base()
        add(Check(True, f"port_base ({PORT_BASE_ENV}) = {base}"))
        port_ok = True
    except ValueError as exc:
        add(Check(False, f"port_base: {exc}"))
        port_ok = False

    for name in URL_ENV:
        configured = _value(env, URL_ENV[name])
        if configured and not local_specialists:
            if CARD_PATH in configured or not URL_RE.match(configured):
                add(Check(False, f"{URL_KEYS[name]} must be a base URL with no card path, got {configured!r}"))
        if port_ok or (configured and not local_specialists):
            url = resolve_agent_url(name, prefer_local=local_specialists)
        else:
            url = "(no URL: port_base is invalid)"
        report.tools.append((TOOL_NAMES[name], url))

    if not local:
        report.label = DEFAULT_MODE_LABEL
    report.pipeline = (
        "brand_strategist → copywriter → designer → critic "
        f"(revision loop, at most {MAX_REVISION_ROUNDS} rounds) → project_manager"
    )
    return report
