"""DDNS Clienter deployment operations."""

from pathlib import PurePosixPath

from deploy_kit.paths import path_expr, validate_absolute_path
from deploy_kit.ssh import SshConnection, SshSession

from tools.deploy import containers, runtime
from tools.deploy.config import (
    APP_CONFIG_FILE_NAME,
    RESOLV_CONF_FILE_NAME,
    DeployConfig,
)

__all__ = ["cmd_build", "cmd_deploy", "cmd_push", "cmd_send"]


def _required_remote_files(cfg: DeployConfig) -> tuple[str, ...]:
    workpath = validate_absolute_path(cfg.env.workpath)
    filenames = (
        cfg.env.container_env_file,
        APP_CONFIG_FILE_NAME,
        RESOLV_CONF_FILE_NAME,
    )
    return tuple(
        path_expr(str(PurePosixPath(workpath) / filename)) for filename in filenames
    )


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
