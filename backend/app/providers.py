"""Delivery providers for the outbound notification channels.

Each provider sends one message and returns a status for the Notification
row: "sent", "failed" or "simulated". Which provider handles a channel is
decided by configuration; with nothing configured every channel stays
simulated, exactly as before.
"""

import logging
from typing import Protocol

from .models import Channel

log = logging.getLogger("vertibottle.providers")


class Provider(Protocol):
    def send(self, recipient: str, message: str, subject: str = "") -> str: ...


class SimulatedProvider:
    """Records the message without sending it (development and demos)."""

    def send(self, recipient: str, message: str, subject: str = "") -> str:
        log.info("simulated send to %s: %s", recipient, message[:80])
        return "simulated"


_registry: dict[Channel, Provider] = {}


def register(channel: Channel, provider: Provider) -> None:
    _registry[channel] = provider


def provider_for(channel: Channel) -> Provider:
    return _registry.get(channel, SimulatedProvider())


def deliver(channel: Channel, recipient: str, message: str, subject: str = "") -> str:
    """Send through the channel's provider; a provider error never breaks
    alert dispatch, it only marks this one notification as failed."""
    try:
        return provider_for(channel).send(recipient, message, subject)
    except Exception:
        log.warning("%s delivery to %s failed", channel.value, recipient, exc_info=True)
        return "failed"
