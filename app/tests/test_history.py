"""历史记录（v0.8.5）：手动改/删之前的内容要留底，能看、能删。

要守住的规则：
- 改一条 → 历史里有"修改前"的旧内容；
- 删一条 → 历史里有"删除前"的完整内容（删完记录还在）；
- 摘要改过 → 历史里有"摘要修改前"；
- 历史记录本身可以删掉，删完查不到；
- 别的会议的历史不能串台。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

CONTENT = """陈晨：今天把分享会的事过一下。
王悦：时间定 12 月 11 号下午两点到四点，教二楼 301。
陈晨：好，场地就这么定。李航联系嘉宾，周三晚上八点前反馈。
"""


def _client() -> TestClient:
    return TestClient(app)


def _meeting(c: TestClient, title: str = "历史记录测试") -> int:
    r = c.post("/api/v1/meetings", json={"content": CONTENT, "title": title})
    assert r.status_code in (200, 201), r.text
    return r.json()["data"]["id"]


def _add(c: TestClient, mid: int, title: str, owner: str = "陈晨") -> int:
    r = c.post(
        f"/api/v1/meetings/{mid}/items",
        json={"item_type": "ACTION", "title": title, "owner_name": owner},
    )
    assert r.status_code in (200, 201), r.text
    return r.json()["data"]["id"]


def _history(c: TestClient, mid: int) -> list[dict]:
    r = c.get(f"/api/v1/meetings/{mid}/history")
    assert r.status_code == 200, r.text
    return r.json()["data"]["items"]


def test_update_keeps_before():
    with _client() as c:
        mid = _meeting(c, "历史-修改")
        iid = _add(c, mid, "把海报初稿发出来")
        r = c.patch(f"/api/v1/items/{iid}", json={"title": "把海报初稿发出来（含报名表）"})
        assert r.status_code == 200, r.text
        rows = _history(c, mid)
        assert rows, "改完应该有历史"
        top = rows[0]
        assert top["action"] == "UPDATE"
        assert top["title"] == "把海报初稿发出来"
        assert top["item_type"] == "ACTION"


def test_delete_keeps_snapshot():
    with _client() as c:
        mid = _meeting(c, "历史-删除")
        iid = _add(c, mid, "订一间教室", owner="王悦")
        assert c.delete(f"/api/v1/items/{iid}").status_code == 200
        rows = _history(c, mid)
        top = rows[0]
        assert top["action"] == "DELETE"
        assert top["title"] == "订一间教室"
        assert top["owner_name"] == "王悦"


def test_summary_change_kept():
    with _client() as c:
        mid = _meeting(c, "历史-摘要")
        _add(c, mid, "先随便记一条，让这场会有纪要")
        r = c.patch(f"/api/v1/meetings/{mid}/summary", json={"summary": "人工改过的摘要"})
        assert r.status_code == 200, r.text
        rows = _history(c, mid)
        assert any(h["action"] == "SUMMARY" for h in rows)


def test_history_can_be_deleted():
    with _client() as c:
        mid = _meeting(c, "历史-删记录")
        iid = _add(c, mid, "顺手记一条")
        c.patch(f"/api/v1/items/{iid}", json={"title": "顺手记一条（改）"})
        rows = _history(c, mid)
        hid = rows[0]["id"]
        assert c.delete(f"/api/v1/history/{hid}").status_code == 200
        assert all(h["id"] != hid for h in _history(c, mid))
        assert c.delete(f"/api/v1/history/{hid}").status_code == 404


def test_history_is_per_meeting():
    with _client() as c:
        m1 = _meeting(c, "历史-A")
        m2 = _meeting(c, "历史-B")
        iid = _add(c, m1, "A 会的任务")
        c.patch(f"/api/v1/items/{iid}", json={"title": "A 会的任务（改）"})
        assert _history(c, m1)
        assert _history(c, m2) == []
