"""DDNS Clienter deployment operations."""

from deploy_kit.paths import path_expr
from deploy_kit.ssh import SshConnection, SshSession

from tools.deploy import containers, runtime
from tools.deploy.config import DeployConfig

__all__ = ["cmd_build", "cmd_deploy", "cmd_push", "cmd_send"]


def _required_remote_files(cfg: DeployConfig) -> tuple[str, ...]:
    return tuple(path_expr(path) for path in containers.required_remote_files(cfg))


def _preflight_remote_files(conn: SshSession, cfg: DeployConfig) -> None:
    checks = " && ".join(f"test -f {path}" for path in _required_remote_files(cfg))
    runtime.run_checked(conn, checks, quiet=True)


def cmd_build(cfg: DeployConfig) -> None:
    containers.build_image(cfg)


def cmd_push(cfg: DeployConfig) -> None:
    containers.push(cfg)


def cmd_send(cfg: DeployConfig) -> None:
    containers.send(cfg)


def cmd_deploy(cfg: DeployConfig) -> None:
    spec = containers.app_container_spec(cfg)
    print("deploy container...")
    with SshConnection(cfg.ssh_target) as conn:
        _preflight_remote_files(conn, cfg)
        containers.distribute(cfg, conn)
        containers.recreate_app(conn, cfg, spec)
    runtime.say_it("deploy finished")
