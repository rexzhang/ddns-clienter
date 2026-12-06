#!/usr/bin/env python

from logging import getLogger
from os import getenv
from typing import Any

import click
import uvicorn

logger = getLogger(__name__)


@click.command()
@click.option(
    "-H",
    "--host",
    default="0.0.0.0",
    help="Bind socket to this host.  [default: 0.0.0.0]",
)
@click.option(
    "-P", "--port", default=8000, help="Bind socket to this port.  [default: 8000]"
)
@click.option("--dev", is_flag=True, help="for dev stage")
def cli(host: str, port: int, dev: bool) -> None:
    kwargs: dict[str, Any] = {
        "app": "ddns_clienter.asgi:application",
        "lifespan": "off",  # TODO: ASGI 'lifespan' protocol appears unsupported. Django 3.1.x
        "log_level": "info",
        "access_log": False,
        "host": host,
        "port": port,
    }

    debug = getenv("DEBUG", False)
    if dev or debug:
        print("!!!Enter Development Stage...!!!")
        kwargs.update({"access_log": True, "reload": True})

    uvicorn.run(**kwargs)


if __name__ == "__main__":
    cli()
