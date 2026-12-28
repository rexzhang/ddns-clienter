"""Container specification, image delivery and deployment helpers for DDNS Clienter."""

from pathlib import PurePosixPath

from deploy_kit.config import DeliveryMode, EnvContainerConfigAbc, ImageRef
from deploy_kit.docker import (
    ContainerSpec,
    pull_image,
    push_image,
    recreate_container,
    render_run_command,
    stream_image,
)
from deploy_kit.errors import ConfigError
from deploy_kit.paths import validate_absolute_path
from deploy_kit.pipeline import build_env
from deploy_kit.ssh import SshConnection, SshSession

from ddns_clienter import __version__
from tools.deploy import runtime
from tools.deploy.config import APP_CONTAINER_KEY, DeployConfig

__all__ = [
    "IMAGE_VERSION_ARG",
    "app_container_spec",
    "build_image",
    "delivery_mode",
    "distribute",
    "push",
    "recreate_app",
    "required_remote_files",
    "send",
]

IMAGE_VERSION_ARG = "IMAGE_VERSION"
_REQUIRED_CONTAINER_FIELDS = (
    "name",
    "env_file",
    "network",
    "platform",
    "restart_policy",
)


def build_image(cfg: DeployConfig) -> ImageRef:
    """Build the environment image with the package version build arg."""
    image = build_env(
        cfg,
        executor=runtime.EXECUTOR,
        extra_build_args={IMAGE_VERSION_ARG: __version__},
    )
    runtime.say_it("docker image build finished")
    return image


def _app_container(cfg: DeployConfig) -> EnvContainerConfigAbc:
    container = cfg.env.containers.get(APP_CONTAINER_KEY)
    if container is None:
        raise ConfigError(
            f"env.{cfg.env.name}.containers.{APP_CONTAINER_KEY}: required"
        )
    for field_name in _REQUIRED_CONTAINER_FIELDS:
        if not getattr(container, field_name):
            raise ConfigError(
                f"env.{cfg.env.name}.containers.{APP_CONTAINER_KEY}."
                f"{field_name}: required"
            )
    return container


def app_container_spec(cfg: DeployConfig) -> ContainerSpec:
    """Build and validate the application container spec."""
    container = _app_container(cfg)
    workpath = validate_absolute_path(cfg.env.workpath)
    spec = ContainerSpec.from_config(container, image=cfg.image_full_name)
    render_run_command(spec, workdir=workpath)
    return spec


def required_remote_files(cfg: DeployConfig) -> tuple[str, ...]:
    """Return remote files required before deploying the container."""
    container = _app_container(cfg)
    workpath = validate_absolute_path(cfg.env.workpath)
    env_file = PurePosixPath(container.env_file)
    if not container.env_file.startswith("/"):
        env_file = PurePosixPath(workpath) / env_file
    env_path = validate_absolute_path(str(env_file))
    return (env_path, *(mount.source for mount in container.mounts))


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
