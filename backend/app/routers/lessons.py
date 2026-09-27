"""Lessons and visits: the teaching that happens at school and community farms."""

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Lesson, User, utcnow
from ..pagination import Page, paginate
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/lessons", tags=["lessons"])


class LessonIn(BaseModel):
    """A class or visit. The day defaults to today."""
    topic: str = Field(min_length=1, max_length=120)
    learners: int = Field(ge=1, le=10_000)
    group_name: str | None = Field(None, max_length=64)
    led_by: str | None = Field(None, max_length=120)
    held_on: date | None = None

    @field_validator("held_on")
    @classmethod
    def _not_in_the_future(cls, value: date | None) -> date | None:
        """Lessons are logged after they happen. One day is allowed for time zones."""
        if value is not None and value > utcnow().date() + timedelta(days=1):
            raise ValueError("held_on is in the future")
        return value


class LessonOut(BaseModel):
    """A logged lesson."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    topic: str
    learners: int
    group_name: str | None
    led_by: str | None
    held_on: date


@router.get("", response_model=list[LessonOut])
def list_lessons(site_id: str, page: Page = Depends(paginate(100)),
                 db: Session = Depends(get_db), user: User = Depends(current_user)):
    """The site's lessons, most recent first."""
    get_site_or_404(db, site_id, user)
    q = select(Lesson).where(Lesson.site_id == site_id)
    return db.scalars(page.apply(q.order_by(Lesson.held_on.desc(), Lesson.id))).all()


@router.post("", response_model=LessonOut, status_code=201)
def log_lesson(site_id: str, body: LessonIn, db: Session = Depends(get_db),
               user: User = Depends(current_user)):
    """Log a class, training or visit held at the farm."""
    site = get_site_or_404(db, site_id, user)
    lesson = Lesson(site_id=site.id, recorded_by=user.id,
                    **body.model_dump(exclude={"held_on"}),
                    held_on=body.held_on or utcnow().date())
    db.add(lesson)
    audit.log(db, user.username, "lesson_logged",
              f"{site.name}: {body.topic} ({body.learners} learners)", site.id)
    db.commit()
    return lesson


@router.delete("/{lesson_id}", status_code=204)
def delete_lesson(site_id: str, lesson_id: str, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Remove a lesson logged by mistake."""
    get_site_or_404(db, site_id, user)
    lesson = db.get(Lesson, lesson_id)
    if lesson is None or lesson.site_id != site_id:
        raise HTTPException(404, "Lesson not found")
    audit.log(db, user.username, "lesson_deleted", f"{lesson.topic} on {lesson.held_on}",
              site_id)
    db.delete(lesson)
    db.commit()
