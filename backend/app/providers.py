"""Delivery providers for the outbound notification channels.

Each provider sends one message and returns a status for the Notification
row: "sent", "failed" or "simulated". Which provider handles a channel is
decided by configuration; with nothing configured every channel stays
simulated, exactly as before.
"""

import logging
import smtplib
from email.message import EmailMessage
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


class SmtpProvider:
    """Plain SMTP with STARTTLS (works with Gmail app passwords, Mailgun,
    a local Postfix, ...)."""

    def __init__(self, host: str, port: int, user: str, password: str, sender: str):
        self.host, self.port, self.user, self.password, self.sender = (
            host, port, user, password, sender)

    def send(self, recipient: str, message: str, subject: str = "") -> str:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.sender, recipient, subject or "VertiBottle"
        msg.set_content(message)
        with smtplib.SMTP(self.host, self.port, timeout=10) as smtp:
            smtp.starttls()
            if self.user:
                smtp.login(self.user, self.password)
            smtp.send_message(msg)
        return "sent"


class AfricasTalkingSms:
    """SMS through Africa's Talking (covers MTN and Orange Cameroon)."""

    URL = "https://api.africastalking.com/version1/messaging"
    SANDBOX_URL = "https://api.sandbox.africastalking.com/version1/messaging"

    def __init__(self, username: str, api_key: str, sender: str = "", sandbox: bool = False):
        self.username, self.api_key, self.sender = username, api_key, sender
        self.url = self.SANDBOX_URL if sandbox else self.URL

    def send(self, recipient: str, message: str, subject: str = "") -> str:
        import httpx

        data = {"username": self.username, "to": recipient, "message": message}
        if self.sender:
            data["from"] = self.sender
        res = httpx.post(self.url, data=data, timeout=10,
                         headers={"apiKey": self.api_key, "Accept": "application/json"})
        res.raise_for_status()
        recipients = res.json().get("SMSMessageData", {}).get("Recipients", [])
        if not recipients:
            return "failed"
        first = recipients[0]
        return ("sent" if first.get("status") == "Success" else "failed",
                first.get("messageId"))


_registry: dict[Channel, Provider] = {}


def register(channel: Channel, provider: Provider) -> None:
    _registry[channel] = provider


def provider_for(channel: Channel) -> Provider:
    return _registry.get(channel, SimulatedProvider())


def deliver_with_id(channel: Channel, recipient: str, message: str,
                    subject: str = "") -> tuple[str, str | None]:
    """Send through the channel's provider and return (status, provider
    message id). Providers may return a bare status or (status, id). A
    provider error never breaks alert dispatch: only this one notification
    is marked failed."""
    try:
        result = provider_for(channel).send(recipient, message, subject)
    except Exception:
        log.warning("%s delivery to %s failed", channel.value, recipient, exc_info=True)
        return "failed", None
    return result if isinstance(result, tuple) else (result, None)


def deliver(channel: Channel, recipient: str, message: str, subject: str = "") -> str:
    return deliver_with_id(channel, recipient, message, subject)[0]


def configure_from_settings() -> None:
    from .config import settings

    if settings.SMTP_HOST:
        register(Channel.email, SmtpProvider(settings.SMTP_HOST, settings.SMTP_PORT,
                                             settings.SMTP_USER, settings.SMTP_PASSWORD,
                                             settings.SMTP_FROM))
    if settings.AT_API_KEY:
        register(Channel.sms, AfricasTalkingSms(settings.AT_USERNAME, settings.AT_API_KEY,
                                                settings.AT_SENDER_ID, settings.AT_SANDBOX))
