"""置信度（v0.6.0）：模型给的值要能直接用，越界的要被收口。

为什么单独测：
- 模型偶尔返回 85（百分数）、-1、null 或字符串，前端会显示成"置信度 8500%"这种怪数字；
- 人工新增的条目没有模型判断，固定 1.0 且前端标"人工添加"。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services.meetings import _conf

CONTENT = """陈晨：今天把分享会的事过一下。
王悦：时间定 12 月 11 号下午两点到四点，教二楼 301。
陈晨：好，场地就这么定。李航联系嘉宾，周三晚上八点前反馈。
"""


def test_conf_clamped():
    assert _conf(None) == 0.0
    assert _conf("") == 0.0
    assert _conf("abc") == 0.0
    assert _conf(85) == 1.0          # 百分数
    assert _conf(-1) == 0.0
    assert _conf(0.72) == 0.72


def test_items_carry_confidence_in_range():
    with TestClient(app) as c:
        mid = c.post("/api/v1/meetings", json={"content": CONTENT}).json()["data"]["id"]
        c.post(f"/api/v1/meetings/{mid}/analyze")
        items = c.get(f"/api/v1/meetings/{mid}").json()["data"]["items_flat"]
        assert items, "规则模式应该能提取出条目"
        assert all(0.0 <= float(it["confidence"]) <= 1.0 for it in items)
        assert any(float(it["confidence"]) > 0 for it in items)


def test_manual_item_confidence_is_one():
    with TestClient(app) as c:
        mid = c.post("/api/v1/meetings", json={"content": CONTENT}).json()["data"]["id"]
        item = c.post(
            f"/api/v1/meetings/{mid}/items", json={"item_type": "ACTION", "title": "整理报名表"}
        ).json()["data"]
        assert item["confidence"] == 1.0
        assert item["trace_status"] == "MANUAL"
