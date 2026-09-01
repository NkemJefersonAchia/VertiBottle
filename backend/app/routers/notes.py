"""Handover notes: short messages between shifts at a site."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Role, SiteNote, User
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/notes", tags=["notes"])


PHOTO_MAX_BYTES = 300_000


class NoteIn(BaseModel):
    """A handover note, optionally pinned and with a photo."""
    body: str = Field(min_length=1, max_length=2000)
    pinned: bool = False
    photo: str | None = Field(None, max_length=PHOTO_MAX_BYTES,
                              pattern=r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$")


class NoteOut(BaseModel):
    """A saved note and who wrote it."""
    id: str
    body: str
    pinned: bool
    created_at: datetime
    author: str | None
    photo: str | None = None


def _out(n: SiteNote) -> NoteOut:
    """The note as returned by the API, with the author's name."""
    return NoteOut(id=n.id, body=n.body, pinned=n.pinned, created_at=n.created_at,
                   author=n.author.name if n.author else None, photo=n.photo)


@router.get("", response_model=list[NoteOut])
def list_notes(site_id: str, limit: int = 20, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    """Pinned notes first, then the newest."""
    get_site_or_404(db, site_id, user)
    rows = db.scalars(select(SiteNote).where(SiteNote.site_id == site_id)
                      .order_by(SiteNote.pinned.desc(), SiteNote.created_at.desc())
                      .limit(max(1, min(limit, 100)))).all()
    return [_out(n) for n in rows]


@router.post("", response_model=NoteOut, status_code=201)
def add_note(site_id: str, body: NoteIn, db: Session = Depends(get_db),
             user: User = Depends(current_user)):
    """Post a handover note, optionally pinned and with a small photo."""
    site = get_site_or_404(db, site_id, user)
    note = SiteNote(site_id=site.id, author_id=user.id, body=body.body, pinned=body.pinned,
                    photo=body.photo)
    db.add(note)
    db.commit()
    return _out(note)


@router.delete("/{note_id}", status_code=204)
def delete_note(site_id: str, note_id: str, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Authors delete their own notes; staff may delete any."""
    get_site_or_404(db, site_id, user)
    note = db.get(SiteNote, note_id)
    if note is None or note.site_id != site_id:
        raise HTTPException(404, "Note not found")
    if note.author_id != user.id and user.role not in (Role.admin, Role.coordinator):
        raise HTTPException(403, "Only the author or staff can delete this note")
    db.delete(note)
    db.commit()
