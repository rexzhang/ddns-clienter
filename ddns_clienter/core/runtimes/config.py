import tomllib
from dataclasses import field
from functools import cached_property
from logging import getLogger
from typing import Any

from cachetools.func import ttl_cache
from dataclass_wizard import DataclassWizard

from ddns_clienter.core.constants import CHECK_INTERVALS
from ddns_clienter.ev import EV

logger = getLogger(__name__)

UNDEFINED = "undefined"


class ConfigException(Exception):
    pass


class Common(DataclassWizard):
    check_intervals: int = CHECK_INTERVALS  # minutes
    force_update_intervals: int = 1440  # minutes, 1day

    sentry_dsn: str = ""


class AddressProviderConfig(DataclassWizard):
    name: str
    enable: bool = True

    provider_name: str = UNDEFINED
    provider_parameter: str = ""

    ipv4: bool = False
    ipv4_match_rule: str = ""
    ipv6: bool = False
    ipv6_prefix_length: int | None = None
    ipv6_match_rule: str = ""
    allow_private: bool = False
    allow_loopback: bool = False

    def model_post_init(self, _: object) -> None:
        if self.allow_loopback:
            self.allow_private = True


class TaskConfig(DataclassWizard):
    name: str
    enable: bool = True

    domain: str = UNDEFINED
    provider_name: str = UNDEFINED
    provider_auth: str = UNDEFINED

    address_name: str = UNDEFINED
    ipv4: bool = False
    ipv6: bool = False


class Config(DataclassWizard):
    common: Common = field(default_factory=Common)

    address: list[AddressProviderConfig] = field(default_factory=list)
    task: list[TaskConfig] = field(default_factory=list)

    @cached_property
    def address_dict(self) -> dict[str, AddressProviderConfig]:
        address_dict = dict[str, AddressProviderConfig]()
        for address_config in self.address:
            address_dict[address_config.name] = address_config

        return address_dict

    @cached_property
    def task_dict(self) -> dict[str, TaskConfig]:
        task_dict = dict[str, TaskConfig]()
        for task_config in self.task:
            task_dict[task_config.name] = task_config

        return task_dict

    def update_from_env(self) -> None:
        self.common.sentry_dsn = EV.SENTRY_DSN


def reinit_config_from_dict(data: dict[str, Any]) -> Config:
    logger.debug("Load config value from python object(dict)")
    config = Config.from_dict(data)
    config.update_from_env()
    return config


def reinit_config_from_file(file_name: str) -> Config:
    logger.info(f"Config: Open file {file_name}...")
    try:
        with open(file_name, "rb") as f:
            data = tomllib.load(f)

    except FileNotFoundError as e:
        message = f"Config: Open file {file_name} failed, {e}"
        logger.critical(message)
        raise ConfigException(message)

    except tomllib.TOMLDecodeError as e:
        message = f"Config: Parse file {file_name} failed, {e}"
        logger.critical(message)
        raise ConfigException(message)

    return reinit_config_from_dict(data)


@ttl_cache(ttl=60)
def get_config(config_toml: str | None = None) -> Config:
    if config_toml is None:
        config_toml = EV.CONFIG_TOML

    config = reinit_config_from_file(config_toml)

    return config
