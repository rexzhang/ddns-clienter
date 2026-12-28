"""Container specification, image delivery and deployment helpers for DDNS Clienter."""

from pathlib import PurePosixPath

from deploy_kit.config import DeliveryMode, ImageRef
from deploy_kit.docker import (
    ContainerSpec,
    pull_image,
    push_image,
    recreate_container,
    render_run_command,
    stream_image,
)
from deploy_kit.errors import ConfigError, ValidationError
from deploy_kit.paths import validate_absolute_path
from deploy_kit.pipeline import build_env
from deploy_kit.ssh import SshConnection, SshSession

from ddns_clienter import __version__
from tools.deploy import runtime
from tools.deploy.config import (
    APP_CONFIG_CONTAINER_PATH,
    APP_CONFIG_FILE_NAME,
    RESOLV_CONF_CONTAINER_PATH,
    RESOLV_CONF_FILE_NAME,
    DeployConfig,
)

__all__ = [
    "IMAGE_VERSION_ARG",
    "app_container_spec",
    "build_image",
    "delivery_mode",
    "distribute",
    "push",
    "recreate_app",
    "send",
]

IMAGE_VERSION_ARG = "IMAGE_VERSION"


def build_image(cfg: DeployConfig) -> ImageRef:
    """Build the environment image with the package version build arg."""
    image = build_env(
        cfg,
        executor=runtime.EXECUTOR,
        extra_build_args={IMAGE_VERSION_ARG: __version__},
    )
    runtime.say_it("docker image build finished")
    return image


def app_container_spec(cfg: DeployConfig) -> ContainerSpec:
    """Build and validate the application container spec."""
    if not cfg.name:
        raise ConfigError("deploy.name: required")
    if not cfg.env.container_network:
        raise ConfigError(f"env.{cfg.env.name}.container_network: required")
    workpath = validate_absolute_path(cfg.env.workpath)
    if ":" in workpath:
        raise ValidationError("invalid container volume path")
    config_source = PurePosixPath(workpath) / APP_CONFIG_FILE_NAME
    resolv_source = PurePosixPath(workpath) / RESOLV_CONF_FILE_NAME
    spec = ContainerSpec(
        image=cfg.image_full_name,
        name=cfg.name,
        network=cfg.env.container_network,
        platform=cfg.env.container_platform,
        env_file=cfg.env.container_env_file,
        restart_policy=cfg.env.container_restart_policy,
        volumes=(
            f"{config_source}:{APP_CONFIG_CONTAINER_PATH}:ro",
            f"{resolv_source}:{RESOLV_CONF_CONTAINER_PATH}:ro",
        ),
        ip=cfg.env.container_ip,
    )
    render_run_command(spec, workdir=workpath)
    return spec


def delivery_mode(cfg: DeployConfig) -> DeliveryMode:
    """Return the configured delivery mode, rejecting unsupported local."""

    mode = cfg.env.container_delivery.mode
    if not isinstance(mode, DeliveryMode):
        raise ConfigError(f"env.{cfg.env.name}.container_delivery.mode: invalid value")
    if mode is DeliveryMode.LOCAL:
        raise ConfigError(f"env.{cfg.env.name}.container_delivery.mode: unsupported")
    return mode


def _push_env_image(cfg: DeployConfig) -> None:
    push_image(cfg.image_ref, executor=runtime.EXECUTOR)


def _stream_env_image(cfg: DeployConfig, conn: SshSession) -> None:
    delivery = cfg.env.container_delivery
    stream_image(
        conn,
        cfg.image_ref,
        executor=runtime.EXECUTOR,
        compressor=delivery.compressor,
        remote_load_command=delivery.remote_load_command or None,
    )


def push(cfg: DeployConfig) -> None:
    """Push the environment image to the registry."""
    print("push docker image to registry...")
    _push_env_image(cfg)
    runtime.say_it("push finished.")


def send(cfg: DeployConfig) -> None:
    """Stream the environment image to the deploy host without a registry."""
    print("send docker image to deploy server...")
    with SshConnection(cfg.ssh_target) as conn:
        _stream_env_image(cfg, conn)
    runtime.say_it("send image finished")


def distribute(cfg: DeployConfig, conn: SshSession) -> None:
    """Deliver the image according to the configured delivery mode."""
    mode = delivery_mode(cfg)
    delivery = cfg.env.container_delivery
    match mode:
        case DeliveryMode.REGISTRY:
            _push_env_image(cfg)
            if delivery.remote_pull:
                pull_image(
                    conn,
                    cfg.image_ref,
                    executor=runtime.EXECUTOR,
                    platform=delivery.remote_pull_platform,
                )
        case DeliveryMode.STREAM:
            _stream_env_image(cfg, conn)


def recreate_app(conn: SshSession, cfg: DeployConfig, spec: ContainerSpec) -> None:
    """Stop, remove and recreate the application container."""
    recreate_container(
        conn,
        spec,
        executor=runtime.EXECUTOR,
        workdir=cfg.env.workpath,
    )
