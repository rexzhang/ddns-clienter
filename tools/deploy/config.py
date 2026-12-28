"""DDNS Clienter deployment configuration models."""

from dataclasses import dataclass, field

from deploy_kit.config import (
    DEFAULT_BASE_IMAGE,
    BuildConfigAbc,
    ContainerConfigAbc,
    DeployConfigAbc,
    DeployEnv,
    EnvConfigAbc,
    EnvContainerConfigAbc,
    PullPolicy,
)

__all__ = [
    "APP_CONFIG_CONTAINER_PATH",
    "APP_CONFIG_FILE_NAME",
    "APP_NAME",
    "BUILD_ENV_VALUE",
    "ENVS",
    "ENV_CHOICES",
    "RESOLV_CONF_CONTAINER_PATH",
    "RESOLV_CONF_FILE_NAME",
    "BuildConfig",
    "ContainerConfig",
    "DeployConfig",
    "EnvConfig",
]

APP_NAME = "ddns-clienter"
BUILD_ENV_VALUE = "rex"
APP_CONFIG_FILE_NAME = "ddns-clienter.toml"
APP_CONFIG_CONTAINER_PATH = "/etc/ddns-clienter.toml"
RESOLV_CONF_FILE_NAME = "resolv.conf"
RESOLV_CONF_CONTAINER_PATH = "/etc/resolv.conf"
ENVS = (DeployEnv.PRD,)
ENV_CHOICES: tuple[str, ...] = tuple(env.value for env in ENVS)


@dataclass(frozen=True, slots=True)
class BuildConfig(BuildConfigAbc):
    base_image: str = DEFAULT_BASE_IMAGE
    build_args: tuple[tuple[str, str], ...] = (("BUILD_ENV", BUILD_ENV_VALUE),)
    pull_base: PullPolicy = PullPolicy.WARN
    inspect_base: bool = True
    prune: PullPolicy = PullPolicy.WARN


@dataclass(frozen=True, slots=True)
class ContainerConfig(ContainerConfigAbc):
    build: BuildConfig = field(default_factory=BuildConfig)


@dataclass(frozen=True, slots=True)
class EnvConfig(EnvConfigAbc[EnvContainerConfigAbc]):
    containers: dict[str, EnvContainerConfigAbc] = field(default_factory=dict)
    container_network: str = ""
    container_ip: str = ""


@dataclass(frozen=True, slots=True)
class DeployConfig(DeployConfigAbc[EnvConfig]):
    name: str = APP_NAME
    container: ContainerConfig = field(default_factory=ContainerConfig)
    env: EnvConfig = field(default_factory=EnvConfig)
