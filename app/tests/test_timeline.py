"""v1.9.0：项目发展过程时间线。"""
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.db.base import SessionLocal
from app.db.models import (Meeting, MeetingAnalysis, MeetingTranscript, Project, ProjectMeeting,
                           Task, TaskEvent, TaskSuggestion)
from app.main import app


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def _seed(seq=1, title="时间线会议", mdate="2026-12-01 14:00", status="DONE"):
    db = SessionLocal()
    try:
        p = Project(name=f"时间线项目{datetime.now().timestamp()}")
        db.add(p)
        db.flush()
        m = Meeting(title=title, meeting_date=mdate)
        db.add(m)
        db.flush()
        db.add(MeetingTranscript(meeting_id=m.id, revision_no=1, content="陈晨：场地定了。"))
        a = MeetingAnalysis(meeting_id=m.id, project_id=p.id, status=status, provider="mock",
                            model="mock-rules", cost_ms=1200, trace_ok=3)
        db.add(a)
        db.flush()
        db.add(ProjectMeeting(project_id=p.id, meeting_id=m.id, seq=seq))
        t = Task(title=f"任务{seq}", code=f"T-{seq:03d}", content="x", status="DOING",
                 project_id=p.id, source_meeting_id=m.id)
        db.add(t)
        db.flush()
        db.add(TaskEvent(task_id=t.id, event_type="CREATED", note="由会议同步生成",
                         to_values={"owner_name": "王悦"}))
        db.add(TaskEvent(task_id=t.id, event_type="STATUS_CHANGED", from_values={"status": "TODO"},
                         to_values={"status": "DONE"}, note="人工点完成"))
        db.add(TaskSuggestion(analysis_id=a.id, meeting_id=m.id, project_id=p.id,
                              kind="UPDATE", decision="PENDING", fingerprint=f"fp{seq}",
                              proposed_title=f"建议{seq}", quote="场地定了",
                              rationale="本场说“定了”，而这条任务上一场还是「DOING」→ 建议标记完成"))
        db.commit()
        return p.id
    finally:
        db.close()


def test_timeline_orders_by_meeting_date(client):
    pid = _seed(seq=1, title="第一场", mdate="2026-12-01 14:00")
    pid2 = _seed(seq=2, title="第二场", mdate="2026-12-04 15:00")
    d = client.get(f"/api/v1/projects/{pid2}/timeline").json()["data"]
    dates = [i["date"] for i in d["items"]]
    assert dates == sorted(dates)                       # 按日期升序
    assert d["counts"]["meeting"] >= 2 and d["counts"]["task"] >= 2
    assert any(i["type"] == "suggestion" and i["tone"] == "complete" for i in d["items"])


def test_timeline_kinds_filter(client):
    pid = _seed(seq=3, title="筛选场", mdate="2026-12-05 10:00")
    d = client.get(f"/api/v1/projects/{pid}/timeline?kinds=task").json()["data"]
    assert d["items"] and all(i["type"] == "task" for i in d["items"])
    d2 = client.get(f"/api/v1/projects/{pid}/timeline?kinds=suggestion").json()["data"]
    assert d2["items"] and all(i["type"] == "suggestion" for i in d2["items"])


def test_timeline_empty_project(client):
    db = SessionLocal()
    try:
        p = Project(name="空时间线项目")
        db.add(p)
        db.commit()
        pid = p.id
    finally:
        db.close()
    d = client.get(f"/api/v1/projects/{pid}/timeline").json()["data"]
    assert d["items"] == [] and d["counts"] == {"meeting": 0, "suggestion": 0, "task": 0}


def test_timeline_404(client):
    assert client.get("/api/v1/projects/99999/timeline").status_code == 404
