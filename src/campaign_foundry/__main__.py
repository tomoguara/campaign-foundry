"""Allow `python -m campaign_foundry` as an alias for the `cfoundry` command."""

from campaign_foundry.cli import app

app(prog_name="cfoundry")
