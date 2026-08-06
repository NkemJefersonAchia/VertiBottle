"""Inbound callbacks from notification providers."""

import hmac
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..models import Notification

router = APIRouter(prefix="/api/v1/callbacks", tags=["callbacks"])

# Africa's Talking delivery statuses -> our notification status.
AT_STATUS = {"Success": "delivered", "Sent": "sent", "Buffered": "sent",
             "Submitted": "sent", "Rejected": "failed", "Failed": "failed"}


@router.post("/sms-delivery", status_code=204)
async def sms_delivery(request: Request, token: str = Query(""),
                       db: Session = Depends(get_db)):
    """Africa's Talking delivery report. Configure the callback URL as
    .../api/v1/callbacks/sms-delivery?token=<CALLBACK_TOKEN>."""
    if not settings.CALLBACK_TOKEN or not hmac.compare_digest(token, settings.CALLBACK_TOKEN):
        raise HTTPException(403, "Bad callback token")
    form = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
    id, status = form.get("id"), form.get("status", "")
    if not id:
        raise HTTPException(422, "Missing id")
    note = db.scalar(select(Notification).where(Notification.external_id == id))
    if note is not None:
        note.status = AT_STATUS.get(status, note.status)
        db.commit()
