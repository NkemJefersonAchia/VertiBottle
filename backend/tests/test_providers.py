from app import providers
from app.models import Channel


class Boom:
    def send(self, recipient, message, subject=""):
        raise RuntimeError("smtp down")


class Ok:
    def __init__(self):
        self.sent = []

    def send(self, recipient, message, subject=""):
        self.sent.append(recipient)
        return "sent"


def test_default_is_simulated():
    assert providers.deliver(Channel.sms, "+237600000000", "hi") == "simulated"


def test_failing_provider_marks_failed(monkeypatch):
    monkeypatch.setitem(providers._registry, Channel.email, Boom())
    assert providers.deliver(Channel.email, "a@b.c", "hi") == "failed"


def test_registered_provider_is_used(monkeypatch):
    ok = Ok()
    monkeypatch.setitem(providers._registry, Channel.email, ok)
    assert providers.deliver(Channel.email, "a@b.c", "hi") == "sent"
    assert ok.sent == ["a@b.c"]
