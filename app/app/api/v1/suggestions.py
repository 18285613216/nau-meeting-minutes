"""跨会议建议接口（S2：只读列表；确认/忽略在 S3）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.envelope import ok
from app.services import suggestions as svc

router = APIRouter(tags=["suggestions"])


@router.get("/meetings/{meeting_id}/suggestions", summary="这场会议产生的跨会议建议")
def meeting_suggestions(meeting_id: int, db: Session = Depends(get_db)):
    return ok(svc.list_for_meeting(db, meeting_id))


@router.get("/projects/{project_id}/suggestions", summary="项目里所有待确认建议")
def project_suggestions(project_id: int, db: Session = Depends(get_db)):
    return ok(svc.list_for_project(db, project_id))
