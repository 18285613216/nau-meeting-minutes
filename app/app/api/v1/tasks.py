"""任务跟踪接口：列表、统计、改状态（留痕）、变更记录、手动同步。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.envelope import ok
from app.services import tasks as svc

router = APIRouter(tags=["tasks"])


class TaskUpdate(BaseModel):
    status: str | None = None
    owner_name: str | None = None
    due_date: str | None = None
    title: str | None = None
    note: str | None = None


@router.get("/tasks", summary="任务列表（可按状态/关键词筛）")
def list_tasks(status: str | None = None, q: str | None = None, db: Session = Depends(get_db)):
    rows = svc.list_tasks(db, status=status, q=q)
    return ok({"items": rows, "stats": svc.stats(db)})


@router.get("/tasks/stats", summary="任务状态统计")
def stats(db: Session = Depends(get_db)):
    return ok(svc.stats(db))


@router.patch("/tasks/{task_id}", summary="改任务状态/负责人/截止时间（记变更）")
def update(task_id: int, payload: TaskUpdate, db: Session = Depends(get_db)):
    data = svc.update_task(db, task_id, payload.model_dump(exclude_none=True))
    return ok(data, message="任务已更新")


@router.get("/tasks/{task_id}/events", summary="任务变更记录")
def events(task_id: int, db: Session = Depends(get_db)):
    return ok({"items": svc.events(db, task_id)})


@router.post("/tasks/sync", summary="按会议纪要补同步任务（幂等）")
def sync(meeting_id: int = Query(..., ge=1), db: Session = Depends(get_db)):
    created = svc.sync_tasks(db, meeting_id)
    return ok({"created": created}, message=f"新建 {created} 条任务")
