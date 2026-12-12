"""项目级发展过程（时间线）。

把「会议 → 整理 → 建议 → 采纳 → 任务变更」按时间串成一条线，
回答“这件事是怎么一步步推进的”。数据全部来自已有表，不新造事实。

排序采用"事件所属会议的日期"为主轴（会议日期优先），同一天内按发生时间；
这样三场会的故事能按 12/1 → 12/4 → 12/11 展开，而不是全部挤在"今天导入"。
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import (
    Meeting,
    MeetingAnalysis,
    Project,
    ProjectMeeting,
    Task,
    TaskEvent,
    TaskSuggestion,
)
from app.errors import NotFound
from app.services import tasks as task_svc

KINDS = ("meeting", "suggestion", "task")

STATUS_CN = {"TODO": "待办", "DOING": "进行中", "DONE": "已完成", "CANCELLED": "已取消"}
KIND_CN = {"COMPLETE": "完成", "CANCEL": "取消", "UPDATE": "更新", "CREATE": "新增", "NEW": "新增"}
DEC_CN = {"PENDING": "待确认", "ACCEPTED": "已采纳", "REJECTED": "已忽略"}
_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_CN_DATE_RE = re.compile(r"(\d{1,2})月(\d{1,2})日")


def _iso(dt: datetime | None) -> str:
    return dt.isoformat(timespec="seconds") if dt else ""


def _date_of(text: str, fallback: datetime | None) -> str:
    m = _DATE_RE.search(text or "")
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = _CN_DATE_RE.search(text or "")
    if m:
        year = fallback.year if fallback else datetime.now().year
        return f"{year}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    return fallback.strftime("%Y-%m-%d") if fallback else ""


def project_timeline(db: Session, project_id: int, kinds: list[str] | None = None,
                     limit: int = 300) -> dict[str, Any]:
    project = db.get(Project, project_id)
    if not project or project.deleted:
        raise NotFound("项目")

    use = [k for k in (kinds or KINDS) if k in KINDS]
    wants = set(use or KINDS)

    pm = list(db.scalars(select(ProjectMeeting).where(ProjectMeeting.project_id == project_id)))
    if not pm:
        return {"project_id": project_id, "items": [], "counts": {"meeting": 0, "suggestion": 0, "task": 0}}
    seq_of = {r.meeting_id: r.seq for r in pm}
    mids = list(seq_of.keys())
    meetings = {m.id: m for m in db.scalars(select(Meeting).where(Meeting.id.in_(mids)))}
    mdate = {mid: _date_of(m.meeting_date, m.created_at) for mid, m in meetings.items()}
    tasks = {t.id: t for t in db.scalars(select(Task).where(Task.project_id == project_id))}
    suggestions = list(db.scalars(select(TaskSuggestion).where(
        (TaskSuggestion.meeting_id.in_(mids)) | (TaskSuggestion.project_id == project_id)
    )))
    events = list(db.scalars(select(TaskEvent).join(Task, Task.id == TaskEvent.task_id)
                             .where(Task.project_id == project_id)))

    items: list[dict[str, Any]] = []
    counts = {"meeting": 0, "suggestion": 0, "task": 0}

    if "meeting" in wants:
        for mid in mids:
            m = meetings.get(mid)
            if not m:
                continue
            items.append({
                "at": _iso(m.created_at), "date": mdate[mid], "type": "meeting", "tone": "meeting",
                "title": f"第 {seq_of[mid]} 场会议：{m.title}",
                "detail": "新建会议", "meeting_id": mid, "meeting_seq": seq_of[mid],
            })
            counts["meeting"] += 1
        # 同一场会重复整理只留最后一次，避免时间线被"重新整理"刷屏
        latest: dict[int, MeetingAnalysis] = {}
        times: dict[int, int] = {}
        for a in db.scalars(select(MeetingAnalysis).where(MeetingAnalysis.meeting_id.in_(mids))
                            .order_by(MeetingAnalysis.created_at)):
            if a.status != "DONE":
                continue
            latest[a.meeting_id] = a
            times[a.meeting_id] = times.get(a.meeting_id, 0) + 1
        for mid, a in latest.items():
            m = meetings.get(mid)
            n = times[mid]
            items.append({
                "at": _iso(a.created_at), "date": mdate.get(mid, ""), "type": "meeting",
                "tone": "analysis",
                "title": f"整理完成：{m.title if m else '会议'}",
                "detail": (f"整理了 {n} 次，最新一版 {a.trace_ok} 条可定位，用时 {a.cost_ms} ms"
                           if n > 1 else f"{a.trace_ok} 条可定位，用时 {a.cost_ms} ms"),
                "meeting_id": mid, "meeting_seq": seq_of.get(mid),
            })
            counts["meeting"] += 1

    if "suggestion" in wants:
        for s in suggestions:
            m = meetings.get(s.meeting_id)
            # 建议 kind 只有 NEW/UPDATE，具体是完成还是取消写在 rationale 里
            if s.kind in ("NEW", "CREATE"):
                label, tone = "新增", "new"
            elif "标记完成" in (s.rationale or ""):
                label, tone = "完成", "complete"
            elif "标记取消" in (s.rationale or ""):
                label, tone = "取消", "cancel"
            else:
                label, tone = "更新", "update"
            items.append({
                "at": _iso(s.created_at), "date": mdate.get(s.meeting_id, ""), "type": "suggestion",
                "tone": tone,
                "title": f"{label}建议：{s.proposed_title}",
                "detail": f"{DEC_CN.get(s.decision, s.decision)}"
                          + (f" · 依据：{s.quote[:40]}" if s.quote else ""),
                "meeting_id": s.meeting_id, "meeting_seq": seq_of.get(s.meeting_id),
                "decision": s.decision, "task_id": s.applied_task_id,
            })
            counts["suggestion"] += 1

    sug_by_id = {s_.id: s_ for s_ in suggestions}
    if "task" in wants:
        for e in events:
            t = tasks.get(e.task_id)
            mid = t.source_meeting_id if t else None
            # 采纳建议产生的变更，归到"提出建议的那场会"，而不是任务原属会议
            m2 = re.search(r"#(\d+)", e.note or "")
            if m2 and int(m2.group(1)) in sug_by_id:
                mid = sug_by_id[int(m2.group(1))].meeting_id
            if e.event_type == "CREATED":
                tone, title = "created", f"新建任务：{t.title if t else ''}"
            elif e.event_type == "STATUS_CHANGED":
                to = (e.to_values or {}).get("status", "")
                tone = "done" if to == "DONE" else ("cancelled" if to == "CANCELLED" else "status")
                label = "完成" if to == "DONE" else ("取消" if to == "CANCELLED" else "状态更新")
                title = f"任务{label}：{t.title if t else ''}"
            else:
                tone, title = "updated", f"任务更新：{t.title if t else ''}"
            items.append({
                "at": _iso(e.created_at), "date": mdate.get(mid) or _date_of("", e.created_at),
                "type": "task", "tone": tone, "title": title,
                "detail": task_svc.event_summary(e) + (f"｜{e.note}" if e.note else ""),
                "task_id": e.task_id, "meeting_id": mid,
            })
            counts["task"] += 1

    items.sort(key=lambda x: (x["date"], x["at"], {"meeting": 0, "suggestion": 1, "task": 2}[x["type"]]))
    return {"project_id": project_id, "items": items[:limit], "counts": counts, "order": "asc"}
