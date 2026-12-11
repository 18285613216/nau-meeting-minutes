# -*- coding: utf-8 -*-
"""v0.8.0：会议信息（名称/时间/参会人）与删除会议。

覆盖四件事：
- 粘贴逐字稿后能猜出名称、时间、参会人（猜错不致命，但别编）；
- 会议信息能改，改完详情里立刻能看到；
- 删除后列表和详情都不再出现；
- 新建时显式传参会人，按传的来，不再用自动识别的覆盖它。
"""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.base import SessionLocal
from app.db.models import MeetingDocument, MeetingSegment, Minutes, MinutesItem
from app.main import app

CONTENT_WITH_HEAD = """AI 应用实践分享会筹备会议
2026年12月11日 下午两点到四点，教二楼 301
陈晨：人都到齐了，开始吧。
王悦：先说时间吧，我这边 12 月 11 号下午有空。
陈晨：那就定 12 月 11 号下午两点到四点。这个定了啊。
"""

CONTENT_DIALOGUE = """陈晨：人都到齐了，开始吧。
王悦：先说时间吧。
"""


def _client() -> TestClient:
    return TestClient(app)


def _new(c: TestClient, content: str = CONTENT_WITH_HEAD, **extra) -> dict:
    payload = {"content": content, **extra}
    r = c.post("/api/v1/meetings", json=payload)
    assert r.status_code == 201, r.text
    return r.json()["data"]


def test_prefill_guesses_title_date_participants():
    with _client() as c:
        r = c.post("/api/v1/meetings/prefill", json={"content": CONTENT_WITH_HEAD})
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["title"] == "AI 应用实践分享会筹备会议"
        assert d["meeting_date"] == "2026-12-11 14:00"
        assert d["participants"] == ["陈晨", "王悦"]


def test_prefill_does_not_invent_title_from_dialogue():
    with _client() as c:
        d = c.post("/api/v1/meetings/prefill", json={"content": CONTENT_DIALOGUE}).json()["data"]
        assert d["title"] == ""          # 第一行是对话，不当标题
        assert d["meeting_date"] == ""   # 没写日期就留空，不猜
        assert d["participants"] == ["陈晨", "王悦"]


def test_update_meeting_info():
    with _client() as c:
        m = _new(c)
        r = c.patch(
            f"/api/v1/meetings/{m['id']}",
            json={"title": "改名后的会议", "meeting_date": "2026-12-12 10:00", "participants": ["甲", "乙", "甲"]},
        )
        assert r.status_code == 200, r.text
        d = r.json()["data"]
        assert d["title"] == "改名后的会议"
        assert d["meeting_date"] == "2026-12-12 10:00"
        assert d["participants"] == ["甲", "乙"]   # 去重

        detail = c.get(f"/api/v1/meetings/{m['id']}").json()["data"]
        assert detail["meeting"]["title"] == "改名后的会议"


def test_update_rejects_empty_title():
    with _client() as c:
        m = _new(c)
        r = c.patch(f"/api/v1/meetings/{m['id']}", json={"title": "  "})
        assert r.status_code == 400
        assert r.json()["code"] == "EMPTY_TITLE"


def test_delete_meeting_hides_it():
    with _client() as c:
        m = _new(c)
        r = c.delete(f"/api/v1/meetings/{m['id']}")
        assert r.status_code == 200, r.text
        assert r.json()["data"]["deleted"] is True

        assert c.get(f"/api/v1/meetings/{m['id']}").status_code == 404
        listed = c.get("/api/v1/meetings?limit=100").json()["data"]["items"]
        assert all(x["id"] != m["id"] for x in listed)

        # 彻底删除：子数据一条都不该留
        with SessionLocal() as db:
            for model in (MeetingSegment, MeetingDocument, Minutes, MinutesItem):
                n = db.scalar(select(func.count()).select_from(model).where(model.meeting_id == m["id"]))
                assert n == 0, f"{model.__tablename__} 还剩 {n} 条"

        # 再删一次：明确报"找不到"，而不是假装成功
        assert c.delete(f"/api/v1/meetings/{m['id']}").status_code == 404


def test_create_with_given_participants():
    with _client() as c:
        m = _new(c, participants=["张老师", "李同学"])
        detail = c.get(f"/api/v1/meetings/{m['id']}").json()["data"]
        assert detail["meeting"]["participants"] == ["张老师", "李同学"]


def test_prefill_ignores_header_labels():
    """粘贴带"会议时间：…"表头的逐字稿，别把表头当成参会人。"""
    content = """会议时间：2026年12月11日 14:00
会议形式：线下
第一场会议：筹备讨论
陈晨：开始吧。
王悦：好。
"""
    with _client() as c:
        d = c.post("/api/v1/meetings/prefill", json={"content": content}).json()["data"]
        assert d["participants"] == ["陈晨", "王悦"]


def test_prefill_title_fallbacks():
    """名称自动填：第一行不是标题时，从"第X场会议：xxx"剥前缀，再退到日期兜底。"""
    from app.services.meetings import prefill_meeting

    r = prefill_meeting("第一场会议：AI 应用实践分享会筹备讨论\n陈晨：开始吧。")
    assert r["title"].startswith("AI 应用实践")

    r2 = prefill_meeting("场景：人到齐了\n会议时间：2026 年 12 月 1 日 15:00")
    assert r2["title"].startswith("2026-12-01")

    assert prefill_meeting("陈晨：随便说说。\n王悦：好。")["title"] == ""
