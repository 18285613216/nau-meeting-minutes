"""条目接口：修改一条、新增一条、删除一条、查原文出处。

新增/删除是 D2 之后用户提的需求：整理出来的条目不一定全，也可能多，
所以要能手加、手删；删除属于不可恢复操作，前端会先弹二次确认再调这里。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.envelope import ok
from app.services import meetings as svc

router = APIRouter(tags=["items"])


class ItemUpdate(BaseModel):
    item_type: str | None = None
    title: str | None = None
    content: str | None = None
    owner_name: str | None = None
    due_date: str | None = None


class ItemCreate(BaseModel):
    item_type: str
    title: str
    content: str | None = None
    owner_name: str | None = None
    due_date: str | None = None


@router.post("/meetings/{meeting_id}/items", summary="人工新增一条结论/问题/任务")
def create_item(meeting_id: int, payload: ItemCreate, db: Session = Depends(get_db)):
    data = svc.create_item(db, meeting_id, payload.model_dump())
    return ok(data, message="已添加")


@router.patch("/items/{item_id}", summary="人工修改一条结论/问题/任务")
def update_item(item_id: int, payload: ItemUpdate, db: Session = Depends(get_db)):
    data = svc.update_item(db, item_id, payload.model_dump(exclude_none=True))
    return ok(data, message="已修改")


@router.delete("/items/{item_id}", summary="删除一条结论/问题/任务")
def delete_item(item_id: int, db: Session = Depends(get_db)):
    data = svc.delete_item(db, item_id)
    return ok(data, message="已删除")


@router.get("/items/{item_id}/source", summary="某条结论/问题/任务对应的原文位置")
def item_source(item_id: int, db: Session = Depends(get_db)):
    return ok(svc.get_item_source(db, item_id))
