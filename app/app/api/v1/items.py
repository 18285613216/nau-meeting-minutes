"""条目溯源接口：前端点"查看原文"就调这个，返回原文片段 + 所在句子 + 上下文。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.envelope import ok
from app.services import meetings as svc

router = APIRouter(tags=["items"])


@router.get("/items/{item_id}/source", summary="某条结论/问题/任务对应的原文位置")
def item_source(item_id: int, db: Session = Depends(get_db)):
    return ok(svc.get_item_source(db, item_id))
