import dataclasses
import logging
from collections.abc import Mapping
from dataclasses import asdict
from datetime import timedelta
from logging import getLogger
from typing import Any, cast

from asgiref.sync import async_to_sync
from django.core.paginator import Page, Paginator
from django.db.models import Model
from django.db.models.query import QuerySet
from django.forms.models import model_to_dict
from django.utils import timezone

from ddns_clienter.core.models import Address, Event, Task
from ddns_clienter.core.runtimes.config import (
    AddressProviderConfig,
    TaskConfig,
    get_config,
)
from ddns_clienter.core.runtimes.event import event

logger = getLogger(__name__)


async def compare_and_update_from_dataclass_to_db(dc_obj: Any, db_obj: Model) -> bool:
    changed = False
    data = model_to_dict(db_obj)
    for k, v in dataclasses.asdict(dc_obj).items():
        if data.get(k) != v:
            changed = True
            db_obj.__setattr__(k, v)

    if changed:
        await db_obj.asave()

    return changed


async def compare_and_update_config_info_from_dict_to_db(
    config_item_dict: dict[str, Any], model: type[Address] | type[Task]
) -> bool:
    """
    :param config_item_dict: dict
    :param model:
    :return: bool  # config changed/have new item
    """
    config_item_name = config_item_dict.get("name")
    if config_item_name is None:
        raise

    config_item_db = await model.objects.filter(name=config_item_name).afirst()
    if config_item_db is None:
        config_item_db = model(**config_item_dict)
        await config_item_db.asave()

        message = f"Cannot found config item:{model.__name__}:[{config_item_name}] from db, create it in db."
        logger.info(message)
        await event.info(message)
        return True

    changed = False
    changed_info = f"name:[{config_item_name}], "
    config_item_db_to_dict = model_to_dict(config_item_db)
    for k, v in config_item_dict.items():
        if config_item_db_to_dict.get(k) != v:
            changed = True
            changed_info += f"k:[{k}], V:[{config_item_db_to_dict.get(k)}] -> [{v}]. "
            config_item_db.__setattr__(k, v)

    if changed:
        await config_item_db.asave()

        message = f"The {model.__name__}:[{config_item_name}]'s config has changed, update to db."
        logger.info(message)
        logging.info(changed_info)
        await event.info(message)
        return True

    return False


def get_addresses_values(debug: bool = False) -> QuerySet[Address]:
    config = get_config()
    return cast(
        QuerySet[Address],
        _get_addresses_or_tasks_queryset(config.address_dict, Address, debug),
    )


def get_tasks_queryset(debug: bool = False) -> QuerySet[Task]:
    config = get_config()

    return cast(
        QuerySet[Task],
        _get_addresses_or_tasks_queryset(config.task_dict, Task, debug),
    )


def _get_addresses_or_tasks_queryset(
    addresses_or_tasks: Mapping[str, AddressProviderConfig | TaskConfig],
    model: type[Address] | type[Task],
    debug: bool = False,
) -> QuerySet[Address] | QuerySet[Task]:
    for config_obj in addresses_or_tasks.values():
        async_to_sync(compare_and_update_config_info_from_dict_to_db)(
            asdict(config_obj), model
        )

    if debug:
        queryset: QuerySet[Address] | QuerySet[Task] = model.objects.filter(
            updated_time__gt=(timezone.now() - timedelta(weeks=1))
        )
    else:
        queryset = model.objects.filter(name__in=addresses_or_tasks.keys())

    return queryset.order_by("name")


def get_events_page(page_number: int | str) -> Page[Event]:
    paginator = Paginator(Event.objects.order_by("-id").all(), 10)
    events_page = paginator.get_page(page_number)
    return events_page
