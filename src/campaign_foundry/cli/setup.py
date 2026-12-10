"""`cfoundry setup signing`: the one-time local link-signing setup (m6-cli design D8, [AC]).

Locally, `get_image_links` signs as a service account through the IAM signBlob API, which
needs the signed-in user to hold `roles/iam.serviceAccountTokenCreator` on that account.
This command makes that grant, on that one service account only, writes the account to
`config.yaml`, and signs a test payload to prove it works. `--check` only reports.

Only the Developer runs this: an agent must never grant itself IAM roles.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
from dataclasses import dataclass
from typing import Annotated, Any

import typer

from campaign_foundry import config as cfg

app = typer.Typer(help="One-time setup steps.", no_args_is_help=True)

ROLE = "roles/iam.serviceAccountTokenCreator"
PROJECT_ENV = "GOOGLE_CLOUD_PROJECT"
NUMBER_ENV = "GOOGLE_CLOUD_PROJECT_NUMBER"
SIGNER_ENV = "SIGNING_SERVICE_ACCOUNT"
RETRY_SECONDS = 120.0
RETRY_INTERVAL = 10.0
TEST_PAYLOAD = b"cfoundry setup signing check"


class SetupError(RuntimeError):
    """A step failed; the message says which and what to do."""


def run_gcloud(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gcloud", *args], capture_output=True, text=True, check=False)


def sleep(seconds: float) -> None:
    time.sleep(seconds)


def _gcloud_value(args: list[str], what: str) -> str:
    done = run_gcloud(args)
    value = done.stdout.strip()
    if done.returncode != 0 or not value:
        detail = (done.stderr.strip().splitlines() or ["no output"])[-1]
        raise SetupError(f"could not read {what}: {detail}")
    return value


# --------------------------------------------------------------------------- #
# Steps 1-3: who, which project, which service account
# --------------------------------------------------------------------------- #


@dataclass
class Plan:
    account: str
    member: str
    project_number: str
    number_found: bool  # looked up now (to be written to config.yaml), not configured
    service_account: str


def member_for(account: str) -> str:
    kind = "serviceAccount" if account.endswith("gserviceaccount.com") else "user"
    return f"{kind}:{account}"


def make_plan() -> Plan:
    account = _gcloud_value(["config", "get-value", "account"], "the signed-in gcloud account")
    number = (os.environ.get(NUMBER_ENV) or "").strip()
    found = False
    if not number:
        project = (os.environ.get(PROJECT_ENV) or "").strip()
        if not project:
            raise SetupError("gcp.project is empty in config.yaml")
        number = _gcloud_value(
            ["projects", "describe", project, "--format=value(projectNumber)"], f"the project number of {project}"
        )
        found = True
    signer = (os.environ.get(SIGNER_ENV) or "").strip() or f"{number}-compute@developer.gserviceaccount.com"
    return Plan(account, member_for(account), number, found, signer)


# --------------------------------------------------------------------------- #
# Steps 4-6: grant, write, test
# --------------------------------------------------------------------------- #


def grant(plan: Plan) -> None:
    done = run_gcloud([
        "iam", "service-accounts", "add-iam-policy-binding", plan.service_account,
        f"--member={plan.member}", f"--role={ROLE}", "--condition=None", "--format=none",
    ])
    if done.returncode != 0:
        detail = (done.stderr.strip().splitlines() or ["no output"])[-1]
        raise SetupError(f"the grant failed: {detail}")


def has_binding(plan: Plan) -> bool:
    done = run_gcloud(["iam", "service-accounts", "get-iam-policy", plan.service_account, "--format=json"])
    if done.returncode != 0:
        detail = (done.stderr.strip().splitlines() or ["no output"])[-1]
        raise SetupError(f"could not read the policy of {plan.service_account}: {detail}")
    policy: dict[str, Any] = json.loads(done.stdout or "{}")
    return any(b.get("role") == ROLE and plan.member in b.get("members", []) for b in policy.get("bindings", []))


def sign_test(service_account: str) -> None:
    """Sign a payload as `service_account` with the IAM signBlob API, as get_image_links does."""
    import google.auth
    from google.auth import iam
    from google.auth.transport import requests

    credentials, _ = google.auth.default()
    request = requests.Request()
    credentials.refresh(request)
    iam.Signer(request=request, credentials=credentials, service_account_email=service_account).sign(TEST_PAYLOAD)


def _try_sign(service_account: str) -> str | None:
    """None when signing works, else a one-line reason."""
    try:
        sign_test(service_account)
    except Exception as exc:
        return str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    return None


def write_settings(plan: Plan) -> None:
    values = {SIGNER_ENV: plan.service_account}
    if plan.number_found:
        values[NUMBER_ENV] = plan.project_number
    path = cfg.update_config_file(values)
    for name, value in values.items():
        os.environ[name] = value
    typer.echo(f"  wrote {', '.join(cfg.ENV_TO_KEY[n] for n in values)} to {path}")


ADC_HINT = (
    "signing uses your application-default credentials: if they belong to another account than "
    "gcloud's, run `gcloud auth application-default login`"
)


def signing(
    check: Annotated[bool, typer.Option("--check", help="Only report: grant nothing, write nothing.")] = False,
) -> None:
    """Set up (or with --check, report on) signed image links for local runs."""
    try:
        plan = make_plan()
    except SetupError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from None
    typer.echo(f"account: {plan.account}")
    typer.echo(f"signing service account: {plan.service_account}")
    raise typer.Exit(_check(plan) if check else _setup(plan))


def _check(plan: Plan) -> int:
    try:
        bound = has_binding(plan)
    except SetupError as exc:
        typer.echo(f"error: {exc}", err=True)
        return 1
    typer.echo(f"{ROLE} for {plan.member}: {'yes' if bound else 'missing'}")
    configured = (os.environ.get(SIGNER_ENV) or "").strip()
    typer.echo(f"signing_service_account in config.yaml: {configured or '(empty: the default above is used)'}")
    problem = _try_sign(plan.service_account)
    typer.echo(f"test signing: {'works' if problem is None else 'fails (' + problem + ')'}")
    if problem is None:
        return 0
    typer.echo(f"fix: run `cfoundry setup signing`{'' if not bound else '; ' + ADC_HINT}", err=True)
    return 1


def _setup(plan: Plan) -> int:
    try:
        typer.echo(f"granting {ROLE} on {plan.service_account} to {plan.member} (that service account only)")
        grant(plan)
        write_settings(plan)
    except (SetupError, cfg.ConfigError) as exc:
        typer.echo(f"error: {exc}", err=True)
        return 1
    attempts = int(RETRY_SECONDS // RETRY_INTERVAL) + 1  # every 10 s for up to 2 minutes
    for attempt in range(1, attempts + 1):
        problem = _try_sign(plan.service_account)
        if problem is None:
            typer.echo("test signing: works; local runs now get signed image links")
            return 0
        if attempt == attempts:
            typer.echo(
                f"error: test signing still fails after {int(RETRY_SECONDS)} s ({problem}). "
                "The grant may need a few more minutes: run `cfoundry setup signing --check` later. "
                f"If it keeps failing, {ADC_HINT}.",
                err=True,
            )
            return 1
        typer.echo(f"test signing not ready yet ({problem}); retrying in {int(RETRY_INTERVAL)} s")
        sleep(RETRY_INTERVAL)
    return 1  # not reached
