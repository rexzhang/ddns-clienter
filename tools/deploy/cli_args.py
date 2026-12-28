"""CLI argument models for DDNS Clienter deployment commands."""

from dataclasses import dataclass
from typing import Annotated

import click
from dataclass_click import option

from tools.deploy.config import ENV_CHOICES

__all__ = ["BuildArgs", "CliArgs", "DeployArgs", "PushArgs", "SendArgs"]

DEFAULT_ENV = "prd"


@dataclass
class BuildArgs:
    pass


@dataclass
class PushArgs:
    pass


@dataclass
class SendArgs:
    pass


@dataclass
class DeployArgs:
    pass


@dataclass
class CliArgs:
    """Top-level group arguments."""

    env: Annotated[
        str,
        option(
            type=click.Choice(ENV_CHOICES),
            default=DEFAULT_ENV,
            show_default=True,
            help="Deploy environment, maps to the [env.<name>] section in deploy.toml.",
        ),
    ] = DEFAULT_ENV
