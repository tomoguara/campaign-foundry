"""Load Campaign Foundry settings into environment variables (proposed D6).

Non-secret settings live in ``config.yaml`` (git-ignored; template:
``config.example.yaml``). Secrets live in ``.env`` (git-ignored; template:
``.env.example``). The code itself keeps reading environment variables, because
that is what google-genai, ADK, OpenTelemetry, Cloud Run and Agent Engine use.
This module only fills those variables from the two files.

Precedence, highest first:

1. Variables already in the process environment (shell, Cloud Run, Agent Engine).
2. ``.env`` (secrets).
3. ``config.yaml`` (non-secret settings).

Each file is optional: a deployed container has neither and works unchanged.

Shell use (e.g. before ``adk web``)::

    eval "$(uv run python -m campaign_foundry.config --export)"

``--export`` prints only ``config.yaml`` values, never anything from ``.env``.
Since M2 the agents and ``cfoundry`` call :func:`load_settings` themselves, so the
``eval`` is only needed for other shell tools. ``--export --keep-set`` skips
variables already set (non-empty) in the calling environment, so the shell keeps
winning; ``deploy/teardown_gcp.sh`` uses it. Plain ``--export`` exports every
value, so re-running the ``eval`` after editing ``config.yaml`` refreshes a shell.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

CONFIG_FILENAME = "config.yaml"
DOTENV_FILENAME = ".env"
CONFIG_PATH_ENV = "CFOUNDRY_CONFIG"  # optional explicit path to config.yaml

# Dotted config.yaml key -> environment variable. This is the only place the two
# naming schemes meet. The Notion secrets (NOTION_TOKEN and the two database IDs)
# are deliberately absent: they belong in .env, and an unknown key in config.yaml
# is an error. The Notion data source names are settings (m5-project-manager D9).
KEY_TO_ENV: dict[str, str] = {
    "gcp.project": "GOOGLE_CLOUD_PROJECT",
    "gcp.project_number": "GOOGLE_CLOUD_PROJECT_NUMBER",
    "gcp.location": "GOOGLE_CLOUD_LOCATION",
    "cloud_run.region": "CLOUD_RUN_REGION",
    "gcs.images_bucket": "GCS_IMAGES_BUCKET",
    "signing_service_account": "SIGNING_SERVICE_ACCOUNT",
    "image_links.expiry_hours": "IMAGE_LINK_EXPIRY_HOURS",
    "gemini.use_vertexai": "GOOGLE_GENAI_USE_VERTEXAI",
    "gemini.model": "GEMINI_MODEL",
    "gemini.image_model": "GEMINI_IMAGE_MODEL",
    "image_backend": "IMAGE_BACKEND",
    "notion.projects_data_source": "NOTION_PROJECTS_DATA_SOURCE",
    "notion.tasks_data_source": "NOTION_TASKS_DATA_SOURCE",
    "telemetry.enabled": "GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY",
    "telemetry.log_auto_instrumentation": "OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED",
    "telemetry.capture_message_content": "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT",
    "telemetry.adk_capture_message_content": "ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS",
    "agent_urls.strategist": "STRATEGIST_AGENT_URL",
    "agent_urls.copywriter": "COPYWRITER_AGENT_URL",
    "agent_urls.designer": "DESIGNER_AGENT_URL",
    "agent_urls.critic": "CRITIC_AGENT_URL",
    "agent_urls.pm": "PM_AGENT_URL",
    "port_base": "CFOUNDRY_PORT_BASE",
    "agent_engine.id": "AGENT_ENGINE_ID",
    "agent_engine.resource_name": "AGENT_ENGINE_RESOURCE_NAME",
}


class ConfigError(ValueError):
    """config.yaml is malformed or contains a key that has no mapping."""


def _find_upwards(filename: str, start: Path) -> Path | None:
    for folder in (start, *start.parents):
        candidate = folder / filename
        if candidate.is_file():
            return candidate
    return None


def find_config_file(start: Path | None = None) -> Path | None:
    """Return config.yaml: ``$CFOUNDRY_CONFIG`` if set, else the nearest one upwards."""
    explicit = os.environ.get(CONFIG_PATH_ENV)
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ConfigError(f"{CONFIG_PATH_ENV}={explicit} does not point to a file")
        return path
    return _find_upwards(CONFIG_FILENAME, (start or Path.cwd()).resolve())


def _flatten(data: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in data.items():
        dotted = f"{prefix}{key}"
        if isinstance(value, Mapping):
            flat.update(_flatten(value, f"{dotted}."))
        else:
            flat[dotted] = value
    return flat


def _to_env_value(value: Any) -> str | None:
    """YAML scalar -> env string; None/empty means 'not set'."""
    if value is None:
        return None
    if isinstance(value, bool):  # before int: bool is an int subclass
        return "true" if value else "false"
    text = str(value).strip()
    return text or None


def read_config(path: Path) -> dict[str, str]:
    """Parse config.yaml into ``{ENV_VAR: value}``, skipping empty values."""
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(data, Mapping):
        raise ConfigError(f"{path}: top level must be a mapping")

    flat = _flatten(data)
    unknown = sorted(set(flat) - set(KEY_TO_ENV))
    if unknown:
        raise ConfigError(
            f"{path}: unknown key(s) {', '.join(unknown)}. Secrets go in .env; "
            f"new settings need an entry in campaign_foundry.config.KEY_TO_ENV."
        )

    env: dict[str, str] = {}
    for key, value in flat.items():
        if isinstance(value, list):
            raise ConfigError(f"{path}: {key} must be a scalar, not a list")
        text = _to_env_value(value)
        if text is not None:
            env[KEY_TO_ENV[key]] = text
    return env


def load_settings(start: Path | None = None) -> dict[str, str]:
    """Apply .env then config.yaml to ``os.environ`` without overriding set variables.

    Returns the variables this call set from config.yaml (useful for tests and
    diagnostics; .env values are never returned so secrets are not echoed).
    """
    start = (start or Path.cwd()).resolve()

    dotenv_path = _find_upwards(DOTENV_FILENAME, start)
    if dotenv_path:
        load_dotenv(dotenv_path, override=False)

    applied: dict[str, str] = {}
    config_path = find_config_file(start)
    if config_path:
        for name, value in read_config(config_path).items():
            if name not in os.environ:
                os.environ[name] = value
                applied[name] = value
    return applied


ENV_TO_KEY: dict[str, str] = {env: key for key, env in KEY_TO_ENV.items()}

SETUP_HINT = (
    "copy config.example.yaml to config.yaml and fill it in "
    "(docs/how-to-guide/how-to-set-up-campaign-foundry.md)"
)

# One single-line scalar value: double-quoted, single-quoted, or plain (up to a
# " #" comment). Anything else (flow style, block scalars, nested mappings) is
# left alone and reported.
_VALUE_RE = re.compile(
    r"""(?P<value>"(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s#'"{}\[\]|>&*!%@`][^#]*?|)"""
    r"""(?P<gap>\s*)(?P<comment>#.*)?$"""
)


def _key_line(indent: str, name: str) -> re.Pattern[str]:
    return re.compile(rf"^(?P<head>{indent}{re.escape(name)}:)(?P<sep>[ \t]*)(?P<rest>.*)$")


def _find_value_line(lines: list[str], dotted: str) -> int | None:
    """Index of the line holding ``dotted`` as a single-line scalar, else None."""
    parts = dotted.split(".")
    if len(parts) == 1:
        start, end, indent = 0, len(lines), ""
    else:
        parent = _key_line("", parts[0])
        start = next(
            (i + 1 for i, line in enumerate(lines)
             if (m := parent.match(line.rstrip("\n"))) and not m["rest"].split("#", 1)[0].strip()),
            None,
        )
        if start is None:
            return None
        end = next(
            (i for i in range(start, len(lines))
             if lines[i].strip() and not lines[i][0].isspace() and not lines[i].startswith("#")),
            len(lines),
        )
        indent = r"[ ]+"
    pattern = _key_line(indent, parts[-1])
    for i in range(start, end):
        m = pattern.match(lines[i].rstrip("\n"))
        if m and m["sep"] and _VALUE_RE.fullmatch(m["rest"]) and m["rest"].split("#", 1)[0].strip():
            return i
    return None


def _replace_value(line: str, value: str) -> str:
    """Swap the scalar on ``line`` for ``value``; keep indentation and the comment."""
    newline = "\n" if line.endswith("\n") else ""
    body = line.rstrip("\n")
    head, rest = body.split(":", 1)
    m = _VALUE_RE.fullmatch(rest.lstrip(" \t"))
    assert m is not None  # _find_value_line checked it
    sep = rest[: len(rest) - len(rest.lstrip(" \t"))]
    prefix = f"{head}:{sep}{json.dumps(value)}"  # JSON strings are valid YAML double-quoted scalars
    if not m["comment"]:
        return prefix + newline
    # Keep the comment's column when the value fits; otherwise a short gap (1-2 spaces).
    column = len(body) - len(m["comment"])
    short_gap = max(1, min(len(m["gap"]), 2))
    padding = " " * (column - len(prefix) if column - len(prefix) >= short_gap else short_gap)
    return f"{prefix}{padding}{m['comment']}{newline}"


def update_config_file(values: Mapping[str, str], path: Path | None = None) -> Path:
    """Write ``{ENV_VAR: value}`` into config.yaml in place, keeping every comment.

    Used by the deploy scripts for agent URLs and Agent Engine IDs. Only the value
    of each target line changes. All or nothing: if any value cannot be written
    (unknown variable, key line missing or not a single-line scalar), the file is
    left untouched and ``ConfigError`` lists the values to set by hand.
    """
    unknown = sorted(set(values) - set(ENV_TO_KEY))
    if unknown:
        raise ConfigError(f"no config.yaml key for {', '.join(unknown)}")
    if path is None:
        path = find_config_file()
    if path is None or not path.is_file():
        raise ConfigError(f"{CONFIG_FILENAME} not found: {SETUP_HINT}")

    lines = path.read_text().splitlines(keepends=True)
    missing: list[str] = []
    for name, value in values.items():
        index = _find_value_line(lines, ENV_TO_KEY[name])
        if index is None:
            missing.append(name)
        else:
            lines[index] = _replace_value(lines[index], value)
    if missing:
        manual = "\n".join(f"  {ENV_TO_KEY[n]}: {json.dumps(values[n])}   # {n}" for n in missing)
        raise ConfigError(
            f"{path}: cannot update {', '.join(ENV_TO_KEY[n] for n in missing)} automatically "
            f"(key missing or not a single-line value). Set by hand:\n{manual}"
        )

    tmp = path.with_name(f".{path.name}.tmp")
    try:
        tmp.write_text("".join(lines))
        shutil.copymode(path, tmp)
        written = read_config(tmp)
        for name, value in values.items():
            if written.get(name, "") != (_to_env_value(value) or ""):
                raise ConfigError(f"{path}: {ENV_TO_KEY[name]} did not round-trip; file left unchanged")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    return path


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m campaign_foundry.config",
        description="Show or export the environment variables defined by config.yaml.",
    )
    parser.add_argument(
        "--export",
        action="store_true",
        help="print 'export NAME=value' lines for eval in a shell",
    )
    parser.add_argument(
        "--keep-set",
        action="store_true",
        help="with --export: skip variables already set (non-empty) in this environment",
    )
    args = parser.parse_args(argv)
    if args.keep_set and not args.export:
        parser.error("--keep-set requires --export")

    try:
        path = find_config_file()
        if path is None:
            print(f"{CONFIG_FILENAME} not found (copy config.example.yaml)", file=sys.stderr)
            return 1
        env = read_config(path)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    for name, value in sorted(env.items()):
        if args.keep_set and os.environ.get(name):
            continue
        if args.export:
            print(f"export {name}={shlex.quote(value)}")
        else:
            print(f"{name}={value}")
    if not args.export:
        print(f"# from {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
