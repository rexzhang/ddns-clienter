from typing import Any

from django.apps import AppConfig
from django.conf import settings

import ddns_clienter
from ddns_clienter.ev import EV

_app_g: dict[str, dict[str, Any]] | None = None


def get_g() -> dict[str, dict[str, Any]]:
    global _app_g
    if _app_g is None:
        _app_g = {
            "app": {
                "name": ddns_clienter.__name__,
                "version": ddns_clienter.__version__,
                "github_url": ddns_clienter.__project_url__,
                "docker_url": ddns_clienter.__docker_url__,
            },
            "status": {
                "debug_mode": settings.DEBUG,
            },
            "env": {
                "DATA_PATH": EV.DATA_PATH,
                "CONFIG_TOML": EV.CONFIG_TOML,
                "PBULIC_INSIDE_API": EV.PBULIC_INSIDE_API,
            },
        }

    return _app_g


class DdnsClienterCoreConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ddns_clienter.core"

    def ready(self) -> None:
        get_g()
