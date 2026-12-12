"""T2 第三条：跨会议任务差异建议（S2，v1.7.0）。

原则：生成建议只写 task_suggestion（PENDING），绝不改任务本身；
本场新行动项保存时自动建任务，"新增"建议归档为自动采纳。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

M1 = ("陈晨：今天把分工定一下。\n"
      "赵宁：场地这块我来负责，12月5日前给准信。\n"
      "王悦：海报初稿我来做，12月4日前发群里。\n")
M2 = ("陈晨：今天过一下进度。\n"
      "赵宁：场地已经定了，教二楼301。\n"
      "王悦：海报已经发群里了，大家看过了。\n"
      "李航：嘉宾名单我来统计，明天发群里。\n")


def _new_project(client: TestClient, name: str) -> int:
    return client.post("/api/v1/projects", json={"name": name}).json()["data"]["id"]


def _project_meeting(client: TestClient, pid: int, title: str, content: str, save: bool = True) -> int:
    mid = client.post("/api/v1/meetings", json={"title": title, "content": content}).json()["data"]["id"]
    client.post(f"/api/v1/projects/{pid}/meetings", json={"meeting_id": mid})
    r = client.post(f"/api/v1/meetings/{mid}/analyze")
    assert r.status_code == 200, r.text
    if save:
        client.post(f"/api/v1/meetings/{mid}/save")
    return mid


def test_suggestions_generated_without_touching_tasks():
    with TestClient(app) as client:
        pid = _new_project(client, "差异用例")
        _project_meeting(client, pid, "第 1 场", M1)
        m2 = _project_meeting(client, pid, "第 2 场", M2, save=False)   # 先不保存，看建议原样

        tasks_before = client.get(f"/api/v1/projects/{pid}").json()["data"]["tasks"]
        assert tasks_before["total"] >= 2

        got = client.get(f"/api/v1/meetings/{m2}/suggestions").json()["data"]
        assert got["pending"] >= 1
        actions = {x["action"] for x in got["items"]}
        assert "COMPLETE" in actions      # 场地/海报 本场说"已经…" → 建议完成
        assert "CREATE" in actions        # 嘉宾名单 是新增
        assert all(x["decision"] == "PENDING" for x in got["items"])

        # 关键：任务状态一条都没动
        assert client.get(f"/api/v1/projects/{pid}").json()["data"]["tasks"] == tasks_before

        # 保存后：新任务自动落地，"新增"建议归档为自动采纳
        client.post(f"/api/v1/meetings/{m2}/save")
        after = client.get(f"/api/v1/meetings/{m2}/suggestions").json()["data"]
        assert all(x["action"] != "CREATE" for x in after["items"] if x["decision"] == "PENDING")
        assert client.get(f"/api/v1/projects/{pid}").json()["data"]["tasks"]["total"] > tasks_before["total"]


def test_suggestion_carries_quote_and_counter_matches():
    with TestClient(app) as client:
        pid = _new_project(client, "依据用例")
        _project_meeting(client, pid, "第 1 场", M1)
        m2 = _project_meeting(client, pid, "第 2 场", M2)
        got = client.get(f"/api/v1/meetings/{m2}/suggestions").json()["data"]
        one = got["items"][0]
        assert one["quote"] and one["rationale"]
        assert one["decision"] == "PENDING"
        assert one["action_label"] in ("新增", "完成", "取消", "更新")
        proj = client.get(f"/api/v1/projects/{pid}").json()["data"]
        assert proj["pending_suggestions"] == got["pending"]


def test_reanalyze_does_not_duplicate_suggestions():
    with TestClient(app) as client:
        pid = _new_project(client, "幂等用例")
        _project_meeting(client, pid, "第 1 场", M1)
        m2 = _project_meeting(client, pid, "第 2 场", M2)

        def pending_complete() -> int:
            data = client.get(f"/api/v1/meetings/{m2}/suggestions").json()["data"]
            return len([x for x in data["items"] if x["decision"] == "PENDING" and x["action"] == "COMPLETE"])

        first = pending_complete()
        client.post(f"/api/v1/meetings/{m2}/analyze?force=true")
        assert pending_complete() == first >= 1


def test_cancel_words_become_cancel_suggestion():
    with TestClient(app) as client:
        pid = _new_project(client, "取消用例")
        _project_meeting(client, pid, "第 1 场", M1)
        m2 = _project_meeting(client, pid, "第 2 场", "陈晨：今天定一下。\n赵宁：场地确认这件事不做了，先不租了。\n")
        got = client.get(f"/api/v1/meetings/{m2}/suggestions").json()["data"]
        assert any(x["action"] == "CANCEL" for x in got["items"])
