"""人工新增 / 删除条目（v0.5.0）。

要守住的规则：
- 人工条目能被记下来，标 MANUAL，不冒充"原文里有的"
- 没整理过的会议也能先记一条（自动建空纪要）
- 删除是真删 + 留审计；删不存在的给 404 而不是 500
- 空内容/非法类型在入口就被挡住
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.db.base import SessionLocal
from app.db.models import AuditLog
from app.main import app

CONTENT = """陈晨：今天把分享会的事过一下。
王悦：时间定 12 月 11 号下午两点到四点，教二楼 301。
陈晨：好，场地就这么定。李航联系嘉宾，周三晚上八点前反馈。
"""


def _client() -> TestClient:
    return TestClient(app)


def _new_meeting(c: TestClient) -> int:
    r = c.post("/api/v1/meetings", json={"content": CONTENT, "title": "条目增删测试"})
    assert r.status_code in (200, 201), r.text
    return r.json()["data"]["id"]


def test_add_item_to_unanalyzed_meeting():
    with _client() as c:
        mid = _new_meeting(c)
        r = c.post(
            f"/api/v1/meetings/{mid}/items",
            json={"item_type": "ACTION", "title": "把签到表做出来", "owner_name": "陈晨", "due_date": "12 月 10 日"},
        )
        assert r.status_code in (200, 201), r.text
        item = r.json()["data"]
        assert item["origin"] == "MANUAL"
        assert item["trace_status"] == "MANUAL"
        assert item["owner_name"] == "陈晨"

        detail = c.get(f"/api/v1/meetings/{mid}").json()["data"]
        assert len(detail["items"]["actions"]) == 1
        assert detail["items"]["actions"][0]["title"] == "把签到表做出来"
        assert detail["minutes"]["dirty"] is True


def test_add_item_validation():
    with _client() as c:
        mid = _new_meeting(c)
        bad_type = c.post(f"/api/v1/meetings/{mid}/items", json={"item_type": "TASK", "title": "x"})
        assert bad_type.status_code == 400
        assert bad_type.json()["code"] == "BAD_ITEM_TYPE"
        empty = c.post(f"/api/v1/meetings/{mid}/items", json={"item_type": "ACTION", "title": "   "})
        assert empty.status_code == 400
        assert empty.json()["code"] == "EMPTY_TITLE"


def test_delete_item_removes_it_and_writes_audit():
    with _client() as c:
        mid = _new_meeting(c)
        item_id = c.post(
            f"/api/v1/meetings/{mid}/items", json={"item_type": "QUESTION", "title": "要不要录像"}
        ).json()["data"]["id"]

        d = c.delete(f"/api/v1/items/{item_id}")
        assert d.status_code == 200, d.text
        assert d.json()["data"]["deleted"] == item_id

        detail = c.get(f"/api/v1/meetings/{mid}").json()["data"]
        assert detail["items"]["questions"] == []

        with SessionLocal() as db:
            rows = list(db.query(AuditLog).filter(AuditLog.action == "DELETE").all())
        assert any(r.biz_id == item_id and r.biz_type == "MINUTES_ITEM" for r in rows)


def test_delete_unknown_item_404():
    with _client() as c:
        r = c.delete("/api/v1/items/999999")
        assert r.status_code == 404
        assert r.json()["code"] == "NOT_FOUND"


def test_add_then_delete_keeps_other_items():
    with _client() as c:
        mid = _new_meeting(c)
        c.post("/api/v1/meetings", json={"content": CONTENT})  # 无关会议，确认不会串
        ids = []
        for t in ["第一条", "第二条", "第三条"]:
            ids.append(c.post(f"/api/v1/meetings/{mid}/items", json={"item_type": "CONCLUSION", "title": t}).json()["data"]["id"])
        c.delete(f"/api/v1/items/{ids[1]}")
        detail = c.get(f"/api/v1/meetings/{mid}").json()["data"]
        titles = [x["title"] for x in detail["items"]["conclusions"]]
        assert titles == ["第一条", "第三条"]
