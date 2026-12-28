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
    "APP_CONTAINER_KEY",
    "APP_NAME",
    "ENVS",
    "ENV_CHOICES",
    "BuildConfig",
    "ContainerConfig",
    "DeployConfig",
    "EnvConfig",
]

APP_NAME = "ddns-clienter"
APP_CONTAINER_KEY = "app"
ENVS = (DeployEnv.PRD,)
ENV_CHOICES: tuple[str, ...] = tuple(env.value for env in ENVS)


@dataclass(frozen=True, slots=True)
class BuildConfig(BuildConfigAbc):
    base_image: str = DEFAULT_BASE_IMAGE
    pull_base: PullPolicy = PullPolicy.WARN
    inspect_base: bool = True
    prune: PullPolicy = PullPolicy.WARN


@dataclass(frozen=True, slots=True)
class ContainerConfig(ContainerConfigAbc):
    build: BuildConfig = field(default_factory=BuildConfig)


@dataclass(frozen=True, slots=True)
class EnvConfig(EnvConfigAbc[EnvContainerConfigAbc]):
    containers: dict[str, EnvContainerConfigAbc] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class DeployConfig(DeployConfigAbc[EnvConfig]):
    name: str = APP_NAME
    container: ContainerConfig = field(default_factory=ContainerConfig)
    env: EnvConfig = field(default_factory=EnvConfig)
