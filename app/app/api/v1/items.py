"""条目溯源接口：前端点"查看原文"就调这个，返回原文片段 + 所在句子 + 上下文。"""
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


@router.patch("/items/{item_id}", summary="人工修改一条结论/问题/任务")
def update_item(item_id: int, payload: ItemUpdate, db: Session = Depends(get_db)):
    data = svc.update_item(db, item_id, payload.model_dump(exclude_none=True))
    return ok(data, message="已修改")


@router.get("/items/{item_id}/source", summary="某条结论/问题/任务对应的原文位置")
def item_source(item_id: int, db: Session = Depends(get_db)):
    return ok(svc.get_item_source(db, item_id))
