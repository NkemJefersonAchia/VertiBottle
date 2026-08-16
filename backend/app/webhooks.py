"""Outbound webhooks: alert events POSTed to organisation-configured URLs.

Deliveries run on a small thread pool so a slow receiver never delays
ingestion or the rule engine. Each body is signed:
    X-VertiBottle-Signature: sha256=<hex HMAC of the raw body with the secret>
"""

import hashlib
import hmac
import json
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Webhook, utcnow

log = logging.getLogger("vertibottle.webhooks")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="webhook")


def sign(secret: str, body: bytes) -> str:
    """The X-VertiBottle-Signature value for a body: sha256= plus the hex HMAC with the webhook's
    secret.
    """
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _deliver(webhook_id: str, url: str, secret: str, body: bytes) -> None:
    """POST one event and record the HTTP status on the webhook (0 when the request failed)."""
    from .database import session_scope

    try:
        res = httpx.post(url, content=body, timeout=10, headers={
            "Content-Type": "application/json", "X-VertiBottle-Signature": sign(secret, body)})
        status = res.status_code
    except httpx.HTTPError:
        log.warning("webhook %s delivery failed", webhook_id, exc_info=True)
        status = 0
    db = session_scope()
    try:
        hook = db.get(Webhook, webhook_id)
        if hook is not None:
            hook.last_status = status
            db.commit()
    finally:
        db.close()


def emit(db: Session, organisation_id: str, event: str, data: dict, *,
         background: bool = True) -> int:
    """Queue `event` for every active webhook of the organisation."""
    hooks = db.scalars(select(Webhook).where(Webhook.organisation_id == organisation_id,
                                             Webhook.active.is_(True))).all()
    body = json.dumps({"event": event, "at": utcnow().isoformat(), "data": data},
                      default=str).encode()
    for h in hooks:
        if background:
            _pool.submit(_deliver, h.id, h.url, h.secret, body)
        else:
            _deliver(h.id, h.url, h.secret, body)
    return len(hooks)
