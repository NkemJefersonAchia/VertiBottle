"""Tests for message providers, including WhatsApp."""

from app import providers
from app.models import Channel


class Boom:
    def send(self, recipient, message, subject=""):
        """Always fail, like a mail server that is down."""
        raise RuntimeError("smtp down")


class Ok:
    def __init__(self):
        """Start with nothing sent."""
        self.sent = []

    def send(self, recipient, message, subject=""):
        """Record the recipient and report success."""
        self.sent.append(recipient)
        return "sent"


def test_default_is_simulated():
    """With nothing configured, deliveries are simulated."""
    assert providers.deliver(Channel.sms, "+237600000000", "hi") == "simulated"


def test_failing_provider_marks_failed(monkeypatch):
    """A provider that raises marks the delivery failed instead of breaking dispatch."""
    monkeypatch.setitem(providers._registry, Channel.email, Boom())
    assert providers.deliver(Channel.email, "a@b.c", "hi") == "failed"


def test_registered_provider_is_used(monkeypatch):
    """A registered provider receives the deliveries for its channel."""
    ok = Ok()
    monkeypatch.setitem(providers._registry, Channel.email, ok)
    assert providers.deliver(Channel.email, "a@b.c", "hi") == "sent"
    assert ok.sent == ["a@b.c"]


def test_whatsapp_payload_text_and_template():
    """WhatsApp messages are plain text, or a template when one is configured, and numbers lose
    the +.
    """
    from app.providers import WhatsAppCloud

    plain = WhatsAppCloud("t", "123").payload("+237670000000", "pH low")
    assert plain["to"] == "237670000000" and plain["text"]["body"] == "pH low"
    tpl = WhatsAppCloud("t", "123", template="vb_alert").payload("+237670000000", "pH low")
    assert tpl["type"] == "template"
    assert tpl["template"]["components"][0]["parameters"][0]["text"] == "pH low"


def test_whatsapp_selected_by_transport(monkeypatch):
    """SMS_TRANSPORT=whatsapp routes phone alerts through WhatsApp."""
    from app import providers
    from app.config import settings
    from app.models import Channel

    monkeypatch.setattr(settings, "SMS_TRANSPORT", "whatsapp")
    monkeypatch.setattr(settings, "WA_TOKEN", "x")
    monkeypatch.setattr(providers, "_registry", {})
    providers.configure_from_settings()
    assert isinstance(providers.provider_for(Channel.sms), providers.WhatsAppCloud)


def test_simulated_provider_sends_nothing():
    """The simulated provider reports simulated."""
    assert providers.SimulatedProvider().send("+237600000000", "hi") == "simulated"


def test_deliver_with_id_passes_through_the_message_id(monkeypatch):
    """A provider that returns (status, id) has its id passed back."""
    class WithId:
        def send(self, recipient, message, subject=""):
            """Report success with a message id."""
            return "sent", "msg-1"
    monkeypatch.setitem(providers._registry, Channel.sms, WithId())
    assert providers.deliver_with_id(Channel.sms, "+237600000000", "hi") == ("sent", "msg-1")
    assert providers.deliver(Channel.sms, "+237600000000", "hi") == "sent"


def test_failed_delivery_has_no_message_id(monkeypatch):
    """A provider error gives ("failed", None)."""
    monkeypatch.setitem(providers._registry, Channel.email, Boom())
    assert providers.deliver_with_id(Channel.email, "a@b.c", "hi") == ("failed", None)


def test_africastalking_sandbox_url():
    """Sandbox mode posts to the sandbox address."""
    assert providers.AfricasTalkingSms("u", "k", sandbox=True).url.startswith(
        "https://api.sandbox.")
    assert providers.AfricasTalkingSms("u", "k").url == providers.AfricasTalkingSms.URL


def test_africastalking_reads_status_and_id(monkeypatch):
    """A Success recipient is sent with its message id; anything else is failed."""
    import httpx

    def reply(status):
        body = {"SMSMessageData": {"Recipients": [{"status": status, "messageId": "AT1"}]}}
        return lambda *a, **k: httpx.Response(200, json=body,
                                              request=httpx.Request("POST", "https://x"))
    sms = providers.AfricasTalkingSms("u", "k")
    monkeypatch.setattr(httpx, "post", reply("Success"))
    assert sms.send("+237600000000", "hi") == ("sent", "AT1")
    monkeypatch.setattr(httpx, "post", reply("InvalidPhoneNumber"))
    assert sms.send("+237600000000", "hi") == ("failed", "AT1")


def test_africastalking_with_no_recipients_failed(monkeypatch):
    """A reply with no recipients means the message was not sent."""
    import httpx
    monkeypatch.setattr(httpx, "post", lambda *a, **k: httpx.Response(
        200, json={"SMSMessageData": {"Recipients": []}},
        request=httpx.Request("POST", "https://x")))
    assert providers.AfricasTalkingSms("u", "k").send("+237600000000", "hi") == "failed"


def test_whatsapp_long_messages_are_cut():
    """Text bodies are cut at 4096 characters and template parameters at 1000."""
    long = "x" * 5000
    assert len(providers.WhatsAppCloud("t", "1").payload("+1", long)["text"]["body"]) == 4096
    tpl = providers.WhatsAppCloud("t", "1", template="a").payload("+1", long)
    assert len(tpl["template"]["components"][0]["parameters"][0]["text"]) == 1000


def test_whatsapp_send_returns_the_message_id(monkeypatch):
    """A WhatsApp reply with a message id is sent; one without is failed."""
    import httpx

    def reply(body):
        return lambda *a, **k: httpx.Response(200, json=body,
                                              request=httpx.Request("POST", "https://x"))
    wa = providers.WhatsAppCloud("t", "123")
    monkeypatch.setattr(httpx, "post", reply({"messages": [{"id": "wamid.1"}]}))
    assert wa.send("+237600000000", "hi") == ("sent", "wamid.1")
    monkeypatch.setattr(httpx, "post", reply({"messages": []}))
    assert wa.send("+237600000000", "hi") == "failed"


def test_smtp_settings_register_email(monkeypatch):
    """With an SMTP host set, e-mail goes through SMTP."""
    from app.config import settings
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.org")
    monkeypatch.setattr(providers, "_registry", {})
    providers.configure_from_settings()
    assert isinstance(providers.provider_for(Channel.email), providers.SmtpProvider)


def test_no_settings_means_everything_simulated(monkeypatch):
    """With no credentials, every channel stays simulated."""
    from app.config import settings
    for name in ("SMTP_HOST", "AT_API_KEY", "WA_TOKEN"):
        monkeypatch.setattr(settings, name, "")
    monkeypatch.setattr(providers, "_registry", {})
    providers.configure_from_settings()
    assert all(isinstance(providers.provider_for(c), providers.SimulatedProvider)
               for c in Channel)
