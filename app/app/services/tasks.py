"""任务跟踪：从会议行动项同步成任务，维护状态并在 task_event 里留痕。

规则（可在答辩时照读）：
- 行动项保存时同步建任务；同项目里"标题+负责人"相同视为同一条，不重复建；
- 状态只有 TODO / DOING / DONE / CANCELLED，改动必须记一条 task_event（from→to）；
- 任务不会被自动删除，取消也要留痕，保证跨会议可追溯。
"""
from __future__ import annotations

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.db.models import (Meeting, Minutes, MinutesItem, Project, ProjectMeeting,
                           Task, TaskEvent, TaskSuggestion)
from app.errors import ApiError

STATUSES = ("TODO", "DOING", "DONE", "CANCELLED")
STATUS_LABEL = {"TODO": "待办", "DOING": "进行中", "DONE": "已完成", "CANCELLED": "已取消"}


def _default_project(db: Session) -> int:
    project = db.scalar(select(Project).order_by(Project.id))
    if project is None:
        project = Project(name="默认项目", description="系统自动创建")
        db.add(project)
        db.commit()
        db.refresh(project)
    return project.id


def project_of(db: Session, meeting_id: int) -> int:
    pid = db.scalar(select(ProjectMeeting.project_id).where(ProjectMeeting.meeting_id == meeting_id))
    return pid or _default_project(db)


def _norm(text: str) -> str:
    return "".join(ch for ch in (text or "") if ch not in " \t\r\n，。、；：）(（\"'“”")


def sync_tasks(db: Session, meeting_id: int) -> int:
    """把该会议最新版纪要里的行动项同步成任务，返回新建条数。"""
    meeting = db.get(Meeting, meeting_id)
    if meeting is None:
        raise ApiError("MEETING_NOT_FOUND", "会议不存在", 404)
    minutes = db.scalar(select(Minutes).where(Minutes.meeting_id == meeting_id)
                        .order_by(Minutes.revision_no.desc()))
    if minutes is None:
        return 0
    items = db.scalars(select(MinutesItem).where(
        MinutesItem.minutes_id == minutes.id, MinutesItem.item_type == "ACTION")).all()

    pid = project_of(db, meeting_id)
    next_no = (db.scalar(select(func.max(Task.id)).where(Task.project_id == pid)) or 0)
    created = 0
    for it in items:
        title = (it.title or "").strip()
        if not title:
            continue
        same = db.scalar(select(Task).where(
            Task.project_id == pid, Task.deleted.is_(False),
            Task.owner_name == it.owner_name,
            Task.title == title[:300],
        ))
        if same is not None:
            same.last_meeting_id = meeting_id
            continue
        next_no += 1
        task = Task(
            project_id=pid,
            code=f"T-{next_no:03d}",
            title=title[:300],
            content=(it.content or "")[:2000],
            owner_name=(it.owner_name or None),
            due_date=(it.due_date or None),
            status="TODO",
            confirmation_type="AUTO",
            source_meeting_id=meeting_id,
            last_meeting_id=meeting_id,
            quote=(it.quote or "")[:1000],
        )
        db.add(task)
        db.flush()
        db.add(TaskEvent(task_id=task.id, event_type="CREATED", confirmation_type="AUTO",
                         from_values={}, to_values={"title": task.title, "owner_name": task.owner_name},
                         note="由会议行动项同步生成", quote=task.quote))
        # 这场会分析时给这条行动项出过"新增"建议：任务已经自动建了，建议归档为"自动采纳"
        def _flat(x: str) -> str:
            return "".join(ch for ch in (x or "") if ch.isalnum())

        for sug in db.scalars(select(TaskSuggestion).where(
                TaskSuggestion.meeting_id == meeting_id,
                TaskSuggestion.kind == "NEW",
                TaskSuggestion.decision == "PENDING")).all():
            a, b = _flat(sug.proposed_title), _flat(task.title)
            if not a or not b or not (a == b or a in b or b in a):
                continue
            sug.decision = "ACCEPTED"
            sug.confirmation_type = "AUTO"
            sug.applied_task_id = task.id
        created += 1
    db.commit()
    return created


def task_dict(t: Task, meeting_title: str | None = None) -> dict:
    return {
        "id": t.id,
        "code": t.code,
        "title": t.title,
        "content": t.content,
        "owner_name": t.owner_name,
        "due_date": t.due_date,
        "status": t.status,
        "status_label": STATUS_LABEL.get(t.status, t.status),
        "source_meeting_id": t.source_meeting_id,
        "last_meeting_id": t.last_meeting_id,
        "source_meeting_title": meeting_title,
        "quote": t.quote,
        "updated_at": t.updated_at.isoformat() if getattr(t, "updated_at", None) else None,
    }


def list_tasks(db: Session, status: str | None = None, q: str | None = None) -> list[dict]:
    stmt = select(Task).where(Task.deleted.is_(False))
    if status:
        if status not in STATUSES:
            raise ApiError("TASK_STATUS_INVALID", f"状态只能是 {'/'.join(STATUSES)}", 400)
        stmt = stmt.where(Task.status == status)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where((Task.title.like(like)) | (Task.owner_name.like(like)) | (Task.content.like(like)))
    # 排序：待办 → 进行中 → 已完成 → 已取消，同状态按编号
    order = case(
        (Task.status == "TODO", 0), (Task.status == "DOING", 1),
        (Task.status == "DONE", 2), else_=3,
    )
    rows = db.scalars(stmt.order_by(order, Task.id)).all()
    titles = {m.id: m.title for m in db.scalars(select(Meeting)).all()}
    return [task_dict(t, titles.get(t.source_meeting_id)) for t in rows]


def stats(db: Session) -> dict:
    out = {k: 0 for k in STATUSES}
    rows = db.execute(select(Task.status, func.count()).where(Task.deleted.is_(False)).group_by(Task.status)).all()
    for status, n in rows:
        out[status] = n
    return out | {"total": sum(out.values())}


def get_task(db: Session, task_id: int) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.deleted:
        raise ApiError("TASK_NOT_FOUND", "任务不存在", 404)
    return task


def update_task(db: Session, task_id: int, payload: dict) -> dict:
    task = get_task(db, task_id)
    before = {"status": task.status, "owner_name": task.owner_name,
              "due_date": task.due_date, "title": task.title}
    changed: dict = {}

    if payload.get("status") is not None:
        status = str(payload["status"]).upper()
        if status not in STATUSES:
            raise ApiError("TASK_STATUS_INVALID", f"状态只能是 {'/'.join(STATUSES)}", 400)
        if status != task.status:
            task.status = status
            changed["status"] = status
    for field in ("owner_name", "due_date", "title"):
        if payload.get(field) is not None:
            value = str(payload[field]).strip() or None
            if value != getattr(task, field):
                setattr(task, field, value)
                changed[field] = value

    if changed:
        after = {"status": task.status, "owner_name": task.owner_name,
                 "due_date": task.due_date, "title": task.title}
        event = "STATUS_CHANGED" if "status" in changed else "UPDATED"
        db.add(TaskEvent(task_id=task.id, event_type=event, confirmation_type="MANUAL",
                         from_values=before, to_values=after,
                         note=str(payload.get("note") or "")))
        db.commit()
        db.refresh(task)
    return task_dict(task)


def events(db: Session, task_id: int) -> list[dict]:
    get_task(db, task_id)
    rows = db.scalars(select(TaskEvent).where(TaskEvent.task_id == task_id)
                      .order_by(TaskEvent.id.desc())).all()
    def summary_of(e: TaskEvent) -> str:
        """把 from/to 拼成一句人话，前端不用自己解释 JSON。"""
        old_s = (e.from_values or {}).get("status")
        new_s = (e.to_values or {}).get("status")
        if e.event_type == "CREATED":
            owner = (e.to_values or {}).get("owner_name") or "未指定"
            return f"由会议同步生成，负责人 {owner}"
        if e.event_type == "STATUS_CHANGED" and new_s:
            return f"{STATUS_LABEL.get(old_s, old_s or '—')} → {STATUS_LABEL.get(new_s, new_s)}"
        changed = [k for k in (e.to_values or {}) if k != "status"]
        if changed:
            return "更新了 " + "、".join({"owner_name": "负责人", "due_date": "截止时间", "title": "标题"}.get(k, k) for k in changed)
        return e.note or ""

    return [{
        "id": e.id,
        "event_type": e.event_type,
        "from": e.from_values,
        "to": e.to_values,
        "note": e.note,
        "summary": summary_of(e),
        "created_at": e.created_at.isoformat() if e.created_at else None,
    } for e in rows]
