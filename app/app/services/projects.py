"""项目：一个项目串多场会议（T2 第 2 条核心）。

规则（答辩可照读）：
- 每场会议必须属于一个项目；没指定就落到"默认项目"，保证老数据也有归属；
- 项目内会议用 seq 排序（第 1 场、第 2 场……），seq 由加入顺序决定，可手工调整；
- 一场会议只能在一个项目里（project_meeting.meeting_id 唯一），避免"同一场会算两次进度"。
"""
from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.db.models import (Meeting, MeetingAnalysis, Minutes, MinutesItem, Project, ProjectMeeting,
                           Task, TaskSuggestion)
from app.errors import ApiError, NotFound

DEFAULT_NAME = "默认项目"


def ensure_default(db: Session) -> Project:
    project = db.scalar(select(Project).where(Project.deleted.is_(False)).order_by(Project.id.desc()))
    if project is None:
        project = Project(name=DEFAULT_NAME, description="系统自动创建，老会议都归到这里")
        db.add(project)
        db.flush()   # 不在这里 commit：create_meeting 可能正处在一个事务里
    return project


def attach(db: Session, project_id: int, meeting_id: int, seq: int | None = None) -> ProjectMeeting:
    project = db.get(Project, project_id)
    if not project or project.deleted:
        raise NotFound("项目")
    meeting = db.get(Meeting, meeting_id)
    if not meeting or meeting.deleted:
        raise NotFound("会议")

    row = db.scalar(select(ProjectMeeting).where(ProjectMeeting.meeting_id == meeting_id))
    if row is not None:
        if row.project_id == project_id:
            if seq:
                row.seq = seq
                db.commit()
            return row
        # 换项目：先摘出来再按新项目排；旧项目空出来的号要拍平
        old_pid = row.project_id
        db.delete(row)
        db.flush()
        renumber(db, old_pid)

    if not seq:
        seq = (db.scalar(select(func.max(ProjectMeeting.seq)).where(ProjectMeeting.project_id == project_id)) or 0) + 1
    row = ProjectMeeting(project_id=project_id, meeting_id=meeting_id, seq=seq)
    db.add(row)
    # 会议换项目，它同步出来的任务也要跟着走，否则任务统计还留在旧项目
    db.execute(update(Task).where(Task.source_meeting_id == meeting_id).values(project_id=project_id))
    db.commit()
    db.refresh(row)
    return row


def renumber(db: Session, project_id: int) -> None:
    """把项目内 seq 拍平成 1..N（移出会议后会留下空号）。"""
    rows = list(db.scalars(select(ProjectMeeting).where(ProjectMeeting.project_id == project_id)
                           .order_by(ProjectMeeting.seq, ProjectMeeting.id)))
    for i, row in enumerate(rows, start=1):
        row.seq = i
    db.commit()


def detach(db: Session, project_id: int, meeting_id: int) -> None:
    row = db.scalar(select(ProjectMeeting).where(
        ProjectMeeting.project_id == project_id, ProjectMeeting.meeting_id == meeting_id))
    if row is None:
        raise NotFound("项目里的这场会议")
    db.delete(row)
    db.commit()
    renumber(db, project_id)


def backfill(db: Session) -> int:
    """把还没归项目的会议挂到默认项目，按会议 id 顺序编 seq。"""
    default = ensure_default(db)
    attached = set(db.scalars(select(ProjectMeeting.meeting_id)).all())
    meetings = list(db.scalars(select(Meeting).where(Meeting.deleted.is_(False)).order_by(Meeting.id)))
    seq = db.scalar(select(func.max(ProjectMeeting.seq)).where(ProjectMeeting.project_id == default.id)) or 0
    count = 0
    for m in meetings:
        if m.id in attached:
            continue
        seq += 1
        db.add(ProjectMeeting(project_id=default.id, meeting_id=m.id, seq=seq))
        count += 1
    db.commit()
    return count


def _latest_minutes_ids(db: Session, meeting_ids: list[int]) -> list[int]:
    """每场会只取最新一版纪要，否则历次分析的条目会被重复相加。"""
    if not meeting_ids:
        return []
    rows = db.execute(
        select(Minutes.meeting_id, func.max(Minutes.id))
        .where(Minutes.meeting_id.in_(meeting_ids))
        .group_by(Minutes.meeting_id)
    ).all()
    return [r[1] for r in rows]


def _counts(db: Session, meeting_ids: list[int]) -> dict:
    """按项目里所有会议统计结论/待确认/行动项条数。"""
    if not meeting_ids:
        return {"conclusion": 0, "question": 0, "action": 0}
    rows = db.execute(
        select(MinutesItem.item_type, func.count())
        .where(MinutesItem.minutes_id.in_(_latest_minutes_ids(db, meeting_ids)),
               MinutesItem.item_type.in_(["CONCLUSION", "QUESTION", "ACTION"]))
        .group_by(MinutesItem.item_type)
    ).all()
    got = {k: v for k, v in rows}
    return {"conclusion": got.get("CONCLUSION", 0), "question": got.get("QUESTION", 0), "action": got.get("ACTION", 0)}


def task_stats(db: Session, project_id: int) -> dict:
    rows = db.execute(
        select(Task.status, func.count())
        .where(Task.project_id == project_id, Task.deleted.is_(False))
        .group_by(Task.status)
    ).all()
    got = {k: v for k, v in rows}
    total = sum(got.values())
    return {"total": total, **{s: got.get(s, 0) for s in ("TODO", "DOING", "DONE", "CANCELLED")}}


def _meeting_row(db: Session, pm: ProjectMeeting, m: Meeting) -> dict:
    analyzed = db.scalar(
        select(func.count()).where(MeetingAnalysis.meeting_id == m.id, MeetingAnalysis.status == "DONE")
    ) or 0
    counts = _counts(db, [m.id])
    return {
        "id": m.id, "seq": pm.seq, "title": m.title, "meeting_date": m.meeting_date,
        "participants": m.participants or [], "analyzed": bool(analyzed), **counts,
    }


def list_projects(db: Session) -> list[dict]:
    rows = list(db.scalars(select(Project).where(Project.deleted.is_(False)).order_by(Project.id)))
    out = []
    for p in rows:
        mids = list(db.scalars(select(ProjectMeeting.meeting_id).where(ProjectMeeting.project_id == p.id)))
        pending = db.scalar(select(func.count()).where(
            TaskSuggestion.project_id == p.id, TaskSuggestion.decision == "PENDING")) or 0
        out.append({
            "id": p.id, "name": p.name, "description": p.description,
            "meeting_count": len(mids), "pending_suggestions": pending,
            "tasks": task_stats(db, p.id), "items": _counts(db, mids),
        })
    return out


def get_project(db: Session, project_id: int) -> dict:
    p = db.get(Project, project_id)
    if not p or p.deleted:
        raise NotFound("项目")
    rows = db.execute(
        select(ProjectMeeting, Meeting).join(Meeting, Meeting.id == ProjectMeeting.meeting_id)
        .where(ProjectMeeting.project_id == project_id, Meeting.deleted.is_(False))
        .order_by(ProjectMeeting.seq)
    ).all()
    meetings = [_meeting_row(db, pm, m) for pm, m in rows]
    pending = db.scalar(select(func.count()).where(
        TaskSuggestion.project_id == project_id, TaskSuggestion.decision == "PENDING")) or 0
    return {
        "project": {"id": p.id, "name": p.name, "description": p.description},
        "meetings": meetings,
        "tasks": task_stats(db, project_id),
        "items": _counts(db, [m["id"] for m in meetings]),
        "pending_suggestions": pending,
    }


def update_project(db: Session, project_id: int, name: str | None = None, description: str | None = None) -> dict:
    p = db.get(Project, project_id)
    if not p or p.deleted:
        raise NotFound("项目")
    if name is not None:
        name = name.strip()
        if not name:
            raise ApiError("PROJECT_NAME_EMPTY", "项目名称不能为空", 400)
        p.name = name
    if description is not None:
        p.description = description
    db.commit()
    db.refresh(p)
    return {"id": p.id, "name": p.name, "description": p.description}


def create_project(db: Session, name: str, description: str = "") -> dict:
    name = (name or "").strip()
    if not name:
        raise ApiError("PROJECT_NAME_EMPTY", "项目名称不能为空", 400)
    p = Project(name=name, description=description or "")
    db.add(p)
    db.commit()
    db.refresh(p)
    return {"id": p.id, "name": p.name, "description": p.description}


def project_of_meeting(db: Session, meeting_id: int) -> tuple[int, int, str] | None:
    """返回 (project_id, seq, project_name)，没归属返回 None。"""
    row = db.execute(
        select(ProjectMeeting, Project).join(Project, Project.id == ProjectMeeting.project_id)
        .where(ProjectMeeting.meeting_id == meeting_id)
    ).first()
    if row is None:
        return None
    pm, p = row
    return pm.project_id, pm.seq, p.name


def neighbors(db: Session, meeting_id: int) -> dict | None:
    """项目里的上一场 / 下一场，用于详情页显示“第 N 场”。"""
    got = project_of_meeting(db, meeting_id)
    if got is None:
        return None
    pid, seq, name = got
    prev_row = db.execute(
        select(ProjectMeeting, Meeting).join(Meeting, Meeting.id == ProjectMeeting.meeting_id)
        .where(ProjectMeeting.project_id == pid, ProjectMeeting.seq < seq)
        .order_by(ProjectMeeting.seq.desc()).limit(1)
    ).first()
    total = db.scalar(select(func.count()).where(ProjectMeeting.project_id == pid)) or 0
    return {
        "project_id": pid, "project_name": name, "seq": seq, "total": total,
        "prev": {"id": prev_row[1].id, "title": prev_row[1].title, "seq": prev_row[0].seq} if prev_row else None,
    }
