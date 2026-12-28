"""CLI definitions and command handlers for DDNS Clienter deployment."""

import subprocess
import sys

import click
from dataclass_click import dataclass_click
from deploy_kit.errors import DeployError

from tools.deploy import operations, runtime
from tools.deploy.cli_args import (
    BuildArgs,
    CliArgs,
    DeployArgs,
    PushArgs,
    SendArgs,
)
from tools.deploy.config import DeployConfig

__all__ = ["cli", "main"]


@click.group(chain=True, invoke_without_command=True)
@dataclass_click(CliArgs, kw_name="args")
@click.pass_context
def cli(ctx: click.Context, args: CliArgs) -> None:
    """DDNS Clienter deployment tool."""
    if ctx.invoked_subcommand is None:
        click.echo(ctx.get_help())
        return
    ctx.obj = DeployConfig.from_toml(runtime.REPO_ROOT / "deploy.toml", env=args.env)


@cli.command("build")
@click.pass_obj
@dataclass_click(BuildArgs, kw_name="args")
def build(cfg: DeployConfig, args: BuildArgs) -> None:
    """Pull the base image and build the environment image."""
    del args
    operations.cmd_build(cfg)


@cli.command("push")
@click.pass_obj
@dataclass_click(PushArgs, kw_name="args")
def push(cfg: DeployConfig, args: PushArgs) -> None:
    """Push the environment image to the registry."""
    del args
    operations.cmd_push(cfg)


@cli.command("send")
@click.pass_obj
@dataclass_click(SendArgs, kw_name="args")
def send(cfg: DeployConfig, args: SendArgs) -> None:
    """Stream the environment image to the deploy host without a registry."""
    del args
    operations.cmd_send(cfg)


@cli.command("deploy")
@click.pass_obj
@dataclass_click(DeployArgs, kw_name="args")
def deploy(cfg: DeployConfig, args: DeployArgs) -> None:
    """Deploy: push image, pull on the deploy host, restart the container."""
    del args
    operations.cmd_deploy(cfg)


def main() -> None:
    try:
        cli()
    except (DeployError, RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(
            f"[fail] deploy aborted: {runtime.redact_secrets(str(exc))}",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc
