"""Container specification, image delivery and deployment helpers for DDNS Clienter."""

from deploy_kit.config import ImageRef
from deploy_kit.docker import push_image, stream_image
from deploy_kit.pipeline import build_env, deploy_env
from deploy_kit.ssh import SshConnection

from ddns_clienter import __version__
from tools.deploy import runtime
from tools.deploy.config import DeployConfig

__all__ = [
    "IMAGE_VERSION_ARG",
    "build_image",
    "deploy_image",
    "push",
    "send",
]

IMAGE_VERSION_ARG = "IMAGE_VERSION"


def build_image(cfg: DeployConfig) -> ImageRef:
    """Build the environment image with the package version build arg."""
    cfg.validate()
    image = build_env(
        cfg,
        executor=runtime.EXECUTOR,
        extra_build_args={IMAGE_VERSION_ARG: __version__},
    )
    runtime.say_it("docker image build finished")
    return image


def push(cfg: DeployConfig) -> None:
    """Push the environment image to the registry."""
    cfg.validate()
    print("push docker image to registry...")
    push_image(cfg.image_ref, executor=runtime.EXECUTOR)
    runtime.say_it("push finished.")


def send(cfg: DeployConfig) -> None:
    """Stream the environment image to the deploy host without a registry."""
    cfg.validate()
    delivery = cfg.delivery
    print("send docker image to deploy server...")
    with SshConnection(cfg.ssh_target) as conn:
        stream_image(
            conn,
            cfg.image_ref,
            executor=runtime.EXECUTOR,
            compressor=delivery.compressor,
            remote_load_command=delivery.remote_load_command or None,
        )
    runtime.say_it("send image finished")


def deploy_image(cfg: DeployConfig) -> None:
    """Deliver and deploy the environment image according to the config."""
    cfg.validate()
    deploy_env(
        cfg,
        cfg.image_ref,
        executor=runtime.EXECUTOR,
        connect=SshConnection,
        preflight_files=True,
    )
