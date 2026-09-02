"""Maintenance tasks per site."""

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit
from ..database import get_db
from ..models import Task, User, ensure_utc, utcnow
from ..security import current_user
from ..tenancy import get_site_or_404

router = APIRouter(prefix="/api/v1/sites/{site_id}/tasks", tags=["tasks"])


class TaskIn(BaseModel):
    """A one-off or recurring job."""
    title: str = Field(min_length=1, max_length=120)
    every_days: int | None = Field(None, ge=1, le=365)
    due_on: datetime | None = None
    assigned_to: str | None = None


class TaskOut(BaseModel):
    """A task and whether it is overdue."""
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    every_days: int | None
    due_on: datetime
    assigned_to: str | None
    last_done_at: datetime | None
    done: bool
    overdue: bool = False


def _out(t: Task) -> TaskOut:
    """The task as returned by the API, with `overdue` worked out now."""
    out = TaskOut.model_validate(t)
    out.overdue = not t.done and ensure_utc(t.due_on) < utcnow()
    return out


def _task_or_404(db: Session, site_id: str, task_id: str) -> Task:
    """A task at this site, or 404."""
    task = db.get(Task, task_id)
    if task is None or task.site_id != site_id:
        raise HTTPException(404, "Task not found")
    return task


@router.get("", response_model=list[TaskOut])
def list_tasks(site_id: str, include_done: bool = Query(False),
               db: Session = Depends(get_db), user: User = Depends(current_user)):
    """Open tasks soonest first; `include_done=true` adds finished one-off tasks."""
    get_site_or_404(db, site_id, user)
    q = select(Task).where(Task.site_id == site_id)
    if not include_done:
        q = q.where(Task.done.is_(False))
    return [_out(t) for t in db.scalars(q.order_by(Task.due_on))]


@router.post("", response_model=TaskOut, status_code=201)
def create_task(site_id: str, body: TaskIn, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Add a chore. A recurring task is first due one interval from now; a one-off defaults to
    the end of today.
    """
    site = get_site_or_404(db, site_id, user)
    now = utcnow()
    default_due = (now + timedelta(days=body.every_days) if body.every_days
                   else now.replace(hour=23, minute=59, second=0, microsecond=0))
    task = Task(site_id=site.id, title=body.title, every_days=body.every_days,
                due_on=body.due_on or default_due, assigned_to=body.assigned_to)
    db.add(task)
    db.commit()
    return _out(task)


@router.post("/{task_id}/complete", response_model=TaskOut)
def complete_task(site_id: str, task_id: str, db: Session = Depends(get_db),
                  user: User = Depends(current_user)):
    """Mark done. A recurring task moves its due date forward instead."""
    site = get_site_or_404(db, site_id, user)
    task = _task_or_404(db, site_id, task_id)
    now = utcnow()
    task.last_done_at = now
    task.reminded_at = None
    if task.every_days:
        task.due_on = now + timedelta(days=task.every_days)
    else:
        task.done = True
    audit.log(db, user.username, "task_completed", f"{site.name}: {task.title}", site.id)
    db.commit()
    return _out(task)


@router.delete("/{task_id}", status_code=204)
def delete_task(site_id: str, task_id: str, db: Session = Depends(get_db),
                user: User = Depends(current_user)):
    """Remove a task."""
    get_site_or_404(db, site_id, user)
    db.delete(_task_or_404(db, site_id, task_id))
    db.commit()
