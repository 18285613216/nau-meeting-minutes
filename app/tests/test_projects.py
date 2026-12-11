"""T2 第 2 条：一个项目串多场会议（v1.6.0）。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

TXT1 = ("陈晨：今天把分享会定一下。\n王悦：时间定12月11日下午两点。\n"
        "赵宁：场地教二楼301，能做60人。\n陈晨：海报王悦负责，12月4日前出稿。")
TXT2 = "陈晨：上次说的场地定了吗？\n赵宁：定了，301。\n王悦：海报我来做，12月4日前给初稿。"


def _meeting(client: TestClient, title: str, content: str) -> int:
    r = client.post("/api/v1/meetings", json={"title": title, "content": content})
    assert r.status_code == 201, r.text
    return r.json()["data"]["id"]


def test_every_meeting_belongs_to_a_project():
    with TestClient(app) as client:
        mid = _meeting(client, "项目用例-没有任何项目参数", TXT1)
        detail = client.get(f"/api/v1/meetings/{mid}").json()["data"]
        assert detail["project"] is not None
        assert detail["project"]["seq"] >= 1
        assert detail["project"]["total"] >= 1


def test_project_timeline_and_move_between_projects():
    with TestClient(app) as client:
        pid = client.post("/api/v1/projects", json={"name": "分享会筹备", "description": "3 场会"}).json()["data"]["id"]
        m1 = _meeting(client, "第 1 场", TXT1)
        m2 = _meeting(client, "第 2 场", TXT2)
        m3 = _meeting(client, "第 3 场", TXT1)

        for m in (m1, m2, m3):
            r = client.post(f"/api/v1/projects/{pid}/meetings", json={"meeting_id": m})
            assert r.status_code == 201, r.text

        d = client.get(f"/api/v1/projects/{pid}").json()["data"]
        assert [x["id"] for x in d["meetings"]] == [m1, m2, m3]
        assert [x["seq"] for x in d["meetings"]] == [1, 2, 3]

        # 详情页能看到“第 N 场 / 上一场”
        det = client.get(f"/api/v1/meetings/{m2}").json()["data"]["project"]
        assert det["seq"] == 2 and det["prev"]["id"] == m1 and det["total"] == 3

        # 换项目：不能同时属于两个项目
        pid2 = client.post("/api/v1/projects", json={"name": "另一个项目"}).json()["data"]["id"]
        client.post(f"/api/v1/projects/{pid2}/meetings", json={"meeting_id": m2})
        d2 = client.get(f"/api/v1/projects/{pid2}").json()["data"]
        assert [x["id"] for x in d2["meetings"]] == [m2]
        d1 = client.get(f"/api/v1/projects/{pid}").json()["data"]
        assert [x["id"] for x in d1["meetings"]] == [m1, m3]


def test_project_task_and_item_stats():
    with TestClient(app) as client:
        pid = client.post("/api/v1/projects", json={"name": "统计用例"}).json()["data"]["id"]
        mid = _meeting(client, "统计用例-会议", TXT1)
        client.post(f"/api/v1/projects/{pid}/meetings", json={"meeting_id": mid})
        data = client.post(f"/api/v1/meetings/{mid}/analyze").json()["data"]
        assert data["analysis"]["status"] == "DONE"
        client.post(f"/api/v1/meetings/{mid}/save")

        d = client.get(f"/api/v1/projects/{pid}").json()["data"]
        assert d["items"]["action"] >= 1
        assert d["tasks"]["total"] >= 1
        assert d["meetings"][0]["analyzed"] is True


def test_rename_project_and_reject_empty_name():
    with TestClient(app) as client:
        pid = client.post("/api/v1/projects", json={"name": "旧名字"}).json()["data"]["id"]
        r = client.patch(f"/api/v1/projects/{pid}", json={"name": "新名字", "description": "说明"})
        assert r.status_code == 200 and r.json()["data"]["name"] == "新名字"
        bad = client.patch(f"/api/v1/projects/{pid}", json={"name": "   "})
        assert bad.status_code == 400
        assert bad.json()["code"] == "PROJECT_NAME_EMPTY"


def test_detach_meeting_from_project():
    with TestClient(app) as client:
        pid = client.post("/api/v1/projects", json={"name": "移出用例"}).json()["data"]["id"]
        mid = _meeting(client, "移出用例-会议", TXT1)
        client.post(f"/api/v1/projects/{pid}/meetings", json={"meeting_id": mid})
        r = client.delete(f"/api/v1/projects/{pid}/meetings/{mid}")
        assert r.status_code == 200
        d = client.get(f"/api/v1/projects/{pid}").json()["data"]
        assert d["meetings"] == []


def test_moving_meeting_moves_its_tasks():
    with TestClient(app) as client:
        mid = _meeting(client, "换项目带任务", TXT1)
        client.post(f"/api/v1/meetings/{mid}/analyze")
        client.post(f"/api/v1/meetings/{mid}/save")
        # 先落在默认项目（创建时自动挂载）
        old_pid = client.get(f"/api/v1/meetings/{mid}").json()["data"]["project"]["project_id"]
        assert client.get(f"/api/v1/projects/{old_pid}").json()["data"]["tasks"]["total"] >= 1

        pid = client.post("/api/v1/projects", json={"name": "带任务换项目"}).json()["data"]["id"]
        client.post(f"/api/v1/projects/{pid}/meetings", json={"meeting_id": mid})
        assert client.get(f"/api/v1/projects/{pid}").json()["data"]["tasks"]["total"] >= 1


def test_detach_renumbers_seq():
    with TestClient(app) as client:
        pid = client.post("/api/v1/projects", json={"name": "重排用例"}).json()["data"]["id"]
        ids = [_meeting(client, f"重排-{i}", TXT1) for i in range(3)]
        for m in ids:
            client.post(f"/api/v1/projects/{pid}/meetings", json={"meeting_id": m})
        client.delete(f"/api/v1/projects/{pid}/meetings/{ids[1]}")
        d = client.get(f"/api/v1/projects/{pid}").json()["data"]
        assert [x["seq"] for x in d["meetings"]] == [1, 2]
