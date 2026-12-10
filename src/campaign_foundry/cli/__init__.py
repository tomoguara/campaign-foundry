"""Root `cfoundry` CLI.

Command families:
  * `cfoundry run`            - full pipeline via the Creative Director
  * `cfoundry agent <name>`   - run a single agent standalone
  * `cfoundry dev up|down`    - the five specialists as local background services
  * `cfoundry card|deploy|teardown|status|config` - infra / A2A
  * `cfoundry setup signing`  - one-time local link-signing setup

Settings (D6): `.env` and `config.yaml` are loaded once, before any command runs.
"""

import os

import typer

from campaign_foundry import config
from campaign_foundry.cli import _common, agent, dev, infra, setup
from campaign_foundry.cli.run import run

app = typer.Typer(
    name="cfoundry",
    help="Multi-agent creative studio: one brief in, one Instagram campaign out.",
    no_args_is_help=True,
)

@app.callback()
def _load_settings() -> None:
    # Shell > .env > config.yaml; found upwards from the current directory.
    # A broken config.yaml stops every command, including --help: exit 2.
    _common.SHELL_ENV.clear()
    _common.SHELL_ENV.update(os.environ)
    try:
        config.load_settings()
    except config.ConfigError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from None


app.command("run")(run)
app.add_typer(agent.app, name="agent")
app.add_typer(dev.app, name="dev")
app.add_typer(setup.app, name="setup")
setup.app.command("signing")(setup.signing)

app.command("card")(infra.card)
app.command("deploy")(infra.deploy)
app.command("teardown")(infra.teardown)
app.command("status")(infra.status)
app.command("config")(infra.config)

__all__ = ["app"]
