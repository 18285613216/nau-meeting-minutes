"""项目接口（T2：一个项目串多场会议）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.envelope import ok
from app.services import projects as svc
from app.services import timeline as tl_svc

router = APIRouter(tags=["projects"])


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""


class ProjectUpdate(BaseModel):
    name: str | None = Field(None, description="项目名称，不传表示不改")
    description: str | None = Field(None, description="项目说明")


class AttachMeeting(BaseModel):
    meeting_id: int = Field(..., description="要挂进项目的会议 id")
    seq: int | None = Field(None, description="第几场，不传自动排到最后")


@router.post("/projects", status_code=201, summary="新建项目")
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    return ok(svc.create_project(db, payload.name, payload.description), message="项目已创建")


@router.get("/projects", summary="项目列表（会议数 / 任务统计 / 待确认建议）")
def list_projects(db: Session = Depends(get_db)):
    return ok({"items": svc.list_projects(db)})


@router.get("/projects/{project_id}", summary="项目详情（会议时间线 + 任务沉淀）")
def get_project(project_id: int, db: Session = Depends(get_db)):
    return ok(svc.get_project(db, project_id))


@router.patch("/projects/{project_id}", summary="改项目名称/说明")
def update_project(project_id: int, payload: ProjectUpdate, db: Session = Depends(get_db)):
    return ok(svc.update_project(db, project_id, payload.name, payload.description), message="项目已更新")


@router.post("/projects/{project_id}/meetings", status_code=201, summary="把会议挂进项目")
def attach_meeting(project_id: int, payload: AttachMeeting, db: Session = Depends(get_db)):
    row = svc.attach(db, project_id, payload.meeting_id, payload.seq)
    return ok({"project_id": row.project_id, "meeting_id": row.meeting_id, "seq": row.seq}, message="已加入项目")


@router.delete("/projects/{project_id}/meetings/{meeting_id}", summary="把会议移出项目")
def detach_meeting(project_id: int, meeting_id: int, db: Session = Depends(get_db)):
    svc.detach(db, project_id, meeting_id)
    return ok({"project_id": project_id, "meeting_id": meeting_id}, message="已移出项目")


@router.get("/projects/{project_id}/meetings", summary="项目下的会议（按 seq）")
def project_meetings(project_id: int, db: Session = Depends(get_db)):
    return ok({"items": svc.get_project(db, project_id)["meetings"]})


@router.post("/projects/backfill", summary="把没归属的会议挂到默认项目（迁移用）")
def backfill(db: Session = Depends(get_db)):
    return ok({"attached": svc.backfill(db)}, message="已补齐归属")


@router.get("/projects/{project_id}/timeline", summary="项目发展过程（会议/建议/任务变更按时间）")
def project_timeline(project_id: int, kinds: str = "", db: Session = Depends(get_db)):
    use = [k.strip() for k in kinds.split(",") if k.strip()]
    return ok(tl_svc.project_timeline(db, project_id, use or None))
