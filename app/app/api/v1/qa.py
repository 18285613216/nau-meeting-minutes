"""多材料问答接口：问题进来，检索 + 带编号回答出去。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.envelope import ok
from app.services import qa as svc

router = APIRouter(tags=["qa"])


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@router.post("/meetings/{meeting_id}/ask", summary="就会议材料提问（带出处编号）")
def ask(meeting_id: int, payload: AskIn, db: Session = Depends(get_db)):
    data = svc.answer(db, meeting_id, payload.question)
    return ok(data)


@router.get("/meetings/{meeting_id}/search", summary="只检索不生成（调试/演示用）")
def search(meeting_id: int, q: str, db: Session = Depends(get_db)):
    hits = svc.search(db, meeting_id, q)
    return ok({"items": hits})
