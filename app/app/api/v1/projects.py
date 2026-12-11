"""项目接口（T2：一个项目串多场会议）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.db.models import Meeting, Project, ProjectMeeting
from app.envelope import ok
from app.errors import NotFound

router = APIRouter(tags=["projects"])


class ProjectCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""


@router.post("/projects", status_code=201, summary="新建项目")
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)):
    project = Project(name=payload.name.strip(), description=payload.description)
    db.add(project)
    db.commit()
    db.refresh(project)
    return ok({"id": project.id, "name": project.name, "description": project.description})


@router.get("/projects", summary="项目列表（带会议数）")
def list_projects(db: Session = Depends(get_db)):
    rows = list(db.scalars(select(Project).where(Project.deleted.is_(False)).order_by(Project.id.desc())))
    out = []
    for p in rows:
        count = db.scalar(select(func.count()).where(ProjectMeeting.project_id == p.id)) or 0
        out.append({"id": p.id, "name": p.name, "description": p.description, "meeting_count": count})
    return ok({"items": out})


@router.get("/projects/{project_id}/meetings", summary="项目下的会议（按 seq）")
def project_meetings(project_id: int, db: Session = Depends(get_db)):
    if not db.get(Project, project_id):
        raise NotFound("项目")
    rows = db.execute(
        select(ProjectMeeting, Meeting)
        .join(Meeting, Meeting.id == ProjectMeeting.meeting_id)
        .where(ProjectMeeting.project_id == project_id)
        .order_by(ProjectMeeting.seq)
    ).all()
    return ok({"items": [{"id": m.id, "title": m.title, "meeting_date": m.meeting_date, "seq": pm.seq} for pm, m in rows]})
