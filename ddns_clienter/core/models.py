from typing import cast

from django.db import models
from django.db.models import Manager
from django_vises.db.model.base import (
    KeyValueAbc,
    ObjectWithoutIdAbc,
    RecordAbc,
    RecordManager,
)

from ddns_clienter.core.constants import EventLevel


class Address(ObjectWithoutIdAbc):
    # from config
    name = models.CharField(max_length=255, primary_key=True)
    enable = models.BooleanField(default=True)

    provider_name = models.CharField(max_length=255)
    provider_parameter = models.TextField()

    ipv4 = models.BooleanField()
    ipv4_match_rule = models.TextField()
    ipv6 = models.BooleanField()
    ipv6_prefix_length = models.IntegerField(null=True)
    ipv6_match_rule = models.TextField()
    allow_private = models.BooleanField()
    allow_loopback = models.BooleanField()

    # from address provider
    ipv4_previous_address = models.CharField(max_length=15, null=True)
    ipv4_last_address = models.CharField(max_length=15, null=True)
    ipv4_last_change_time = models.DateTimeField(null=True)

    ipv6_previous_address = models.CharField(max_length=45, null=True)
    ipv6_last_address = models.CharField(max_length=45, null=True)
    ipv6_last_change_time = models.DateTimeField(null=True)


class Task(ObjectWithoutIdAbc):
    # from config
    name = models.CharField(max_length=255, primary_key=True)
    enable = models.BooleanField(default=True)

    address_name = models.CharField(max_length=255)
    ipv4 = models.BooleanField()
    ipv6 = models.BooleanField()

    provider_name = models.CharField(max_length=255)
    provider_auth = models.TextField()

    domain = models.CharField(max_length=255)

    # from Dynamic DNS provider's response
    previous_ip_addresses = models.TextField(max_length=62, null=True)
    last_ip_addresses = models.CharField(max_length=62)

    last_update_time = models.DateTimeField(null=True)

    last_update_success = models.BooleanField(default=False)
    last_update_success_time = models.DateTimeField(null=True)


class Status(KeyValueAbc):
    pass


class Event(RecordAbc):
    level = models.TextField(choices=EventLevel.choices)
    message = models.TextField()

    # django_vises RecordManager is hard-coded to Manager[RecordAbc]; expose it as Manager[Event]
    objects: Manager[Event] = cast(Manager["Event"], RecordManager())
