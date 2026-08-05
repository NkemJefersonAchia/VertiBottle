"""Nutrient dosing log: what was added to each reservoir and when."""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Dosing, User, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/dosings", tags=["dosings"])


class DosingIn(BaseModel):
    product: str = Field(min_length=1, max_length=64)
    amount: float = Field(gt=0, le=100000)
    unit: Literal["ml", "l", "g", "kg"] = "ml"
    dosed_at: datetime | None = None
    notes: str | None = Field(None, max_length=500)


class DosingOut(DosingIn):
    model_config = ConfigDict(from_attributes=True)
    id: str
    dosed_at: datetime
    recorded_by: str | None


@router.get("", response_model=list[DosingOut])
def list_dosings(site_id: str, db: Session = Depends(get_db),
                 user: User = Depends(current_user)):
    get_site_or_404(db, site_id, user)
    return db.scalars(select(Dosing).where(Dosing.site_id == site_id)
                      .order_by(Dosing.dosed_at.desc())).all()


@router.post("", response_model=DosingOut, status_code=201)
def record_dosing(site_id: str, body: DosingIn, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    site = get_site_or_404(db, site_id, user)
    dosing = Dosing(site_id=site.id, recorded_by=user.id,
                    **body.model_dump(exclude={"dosed_at"}),
                    dosed_at=body.dosed_at or utcnow())
    db.add(dosing)
    audit.log(db, user.username, "dosing_recorded",
              f"{site.name}: {body.amount:g} {body.unit} {body.product}", site.id)
    db.commit()
    return dosing


@router.delete("/{dosing_id}", status_code=204)
def delete_dosing(site_id: str, dosing_id: str, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    site = get_site_or_404(db, site_id, user)
    dosing = db.get(Dosing, dosing_id)
    if dosing is None or dosing.site_id != site.id:
        raise HTTPException(404, "Dosing not found")
    db.delete(dosing)
    db.commit()
