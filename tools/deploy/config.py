"""DDNS Clienter deployment configuration models."""

from dataclasses import dataclass, field

from deploy_kit.config import (
    DeployConfigAbc,
    EnvConfigAbc,
    EnvContainerConfigAbc,
    require_absolute_path,
)

__all__ = ["DeployConfig", "EnvConfig"]


@dataclass(frozen=True, slots=True)
class EnvConfig(EnvConfigAbc[EnvContainerConfigAbc]):
    containers: dict[str, EnvContainerConfigAbc] = field(default_factory=dict)

    def validate(self) -> None:
        super().validate()
        require_absolute_path(self.workpath, f"env.{self.name}.workpath")


@dataclass(frozen=True, slots=True)
class DeployConfig(DeployConfigAbc[EnvConfig]):
    env: EnvConfig = field(default_factory=EnvConfig)
