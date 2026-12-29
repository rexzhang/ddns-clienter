"""DDNS Clienter deployment operations."""

from tools.deploy import containers, runtime
from tools.deploy.config import DeployConfig

__all__ = ["cmd_build", "cmd_deploy", "cmd_push", "cmd_send"]


def cmd_build(cfg: DeployConfig) -> None:
    containers.build_image(cfg)


def cmd_push(cfg: DeployConfig) -> None:
    containers.push(cfg)


def cmd_send(cfg: DeployConfig) -> None:
    containers.send(cfg)


def cmd_deploy(cfg: DeployConfig) -> None:
    print("deploy container...")
    containers.deploy_image(cfg)
    runtime.say_it("deploy finished")
