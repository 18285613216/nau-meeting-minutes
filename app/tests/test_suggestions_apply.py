"""T2 第三条：建议采纳/忽略（S3，v1.8.0）。

这里不去赌 mock 模型的抽句规则，直接按"已生成好的建议"喂进去，
专门验证采纳/忽略这条写库路径：采纳才改任务、必须留痕、忽略绝不动库。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.db.base import SessionLocal
from app.db.models import Meeting, MeetingAnalysis, Project, Task, TaskSuggestion
from app.main import app


def _seed(task_status: str = "TODO", due: str = "12月5日前"):
    """建一个项目 + 一条任务 + 一条"标记完成"建议，返回 (pid, tid, sid, mid, aid)。"""
    db = SessionLocal()
    try:
        project = Project(name="采纳用例")
        db.add(project)
        db.flush()
        meeting = Meeting(title="第 2 场", meeting_date="12月9日")
        db.add(meeting)
        db.flush()
        analysis = MeetingAnalysis(meeting_id=meeting.id, project_id=project.id, status="DONE")
        db.add(analysis)
        db.flush()
        task = Task(project_id=project.id, code="T-001", title="赵宁负责场地",
                    content="场地这块我来负责", owner_name="赵宁", due_date=due,
                    status=task_status, source_meeting_id=meeting.id)
        db.add(task)
        db.flush()
        sugg = TaskSuggestion(
            analysis_id=analysis.id, meeting_id=meeting.id, project_id=project.id,
            kind="UPDATE", stage="MEETING", decision="PENDING", fingerprint="fp-done-1",
            proposed_title=task.title, proposed_content=task.content,
            proposed_owner_name=task.owner_name, proposed_due_date=task.due_date,
            quote="场地已经定了，教二楼301", rationale="本场说“已经定了”，而这条任务上一场还是「TODO」→ 建议标记完成",
            confidence=0.9, applied_task_id=task.id,
        )
        db.add(sugg)
        db.commit()
        return project.id, task.id, sugg.id, meeting.id, analysis.id
    finally:
        db.close()


def test_accept_complete_changes_task_and_writes_event():
    with TestClient(app) as client:
        _, tid, sid, _, _ = _seed()
        r = client.post(f"/api/v1/suggestions/{sid}/accept", json={"note": "现场确认过"})
        assert r.status_code == 200, r.text
        body = r.json()["data"]
        assert body["decision"] == "ACCEPTED" and body["applied_task_id"] == tid

        task = next(t for t in client.get("/api/v1/tasks").json()["data"]["items"] if t["id"] == tid)
        assert task["status"] == "DONE"

        ev = client.get(f"/api/v1/tasks/{tid}/events").json()["data"]["items"]
        assert any(e["event_type"] == "STATUS_CHANGED" and (e["to"] or {}).get("status") == "DONE" for e in ev)
        assert any("采纳跨会议建议" in (e["note"] or "") and "现场确认过" in (e["note"] or "") for e in ev)

        again = client.post(f"/api/v1/suggestions/{sid}/accept", json={})
        assert again.status_code == 400


def test_reject_leaves_task_untouched():
    with TestClient(app) as client:
        _, tid, sid, _, _ = _seed()
        before = next(t for t in client.get("/api/v1/tasks").json()["data"]["items"] if t["id"] == tid)
        r = client.post(f"/api/v1/suggestions/{sid}/reject", json={"note": "先不改"})
        assert r.status_code == 200
        assert r.json()["data"]["decision"] == "REJECTED"
        after = next(t for t in client.get("/api/v1/tasks").json()["data"]["items"] if t["id"] == tid)
        assert (after["status"], after["owner_name"], after["due_date"]) == \
               (before["status"], before["owner_name"], before["due_date"])


def test_accept_create_adds_task_with_code_and_event():
    with TestClient(app) as client:
        pid, _, _, mid, aid = _seed()
        db = SessionLocal()
        try:
            s = TaskSuggestion(analysis_id=aid, meeting_id=mid, project_id=pid, kind="NEW",
                               stage="MEETING", decision="PENDING", fingerprint="fp-new-1",
                               proposed_title="李航负责签到表", proposed_content="签到表我来负责",
                               proposed_owner_name="李航", proposed_due_date="2026-12-10",
                               quote="签到表我来负责，12月10日前给前台",
                               rationale="这条行动项在前几场没出现过 → 建议新建任务",
                               confidence=0.9)
            db.add(s)
            db.commit()
            sid = s.id
        finally:
            db.close()

        n_before = len(client.get("/api/v1/tasks").json()["data"]["items"])
        r = client.post(f"/api/v1/suggestions/{sid}/accept", json={})
        assert r.status_code == 200
        tid = r.json()["data"]["applied_task_id"]
        tasks = client.get("/api/v1/tasks").json()["data"]["items"]
        assert len(tasks) == n_before + 1
        task = next(t for t in tasks if t["id"] == tid)
        assert task["title"] == "李航负责签到表" and task["status"] == "TODO"
        assert task["code"].startswith("T-")
        ev = client.get(f"/api/v1/tasks/{tid}/events").json()["data"]["items"]
        assert any(e["event_type"] == "CREATED" for e in ev)


def test_accept_unknown_and_project_pending_count():
    with TestClient(app) as client:
        pid, _, sid, _, _ = _seed()
        assert client.post("/api/v1/suggestions/999999/accept", json={}).status_code == 404
        before = client.get(f"/api/v1/projects/{pid}").json()["data"]["pending_suggestions"]
        client.post(f"/api/v1/suggestions/{sid}/accept", json={})
        after = client.get(f"/api/v1/projects/{pid}").json()["data"]["pending_suggestions"]
        assert after == before - 1
