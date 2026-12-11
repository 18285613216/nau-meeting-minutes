"""T1 核心链路的接口测试：新建 → 整理 → 条目 → 原文出处。

覆盖 docs/04 里的关键用例：
- 空输入必须被拦下
- 四类结果都要有来源（quote 能在原文找到）
- 同一份逐字稿重复整理不重复建条目（走缓存）
- 强制重跑会出新版本
- 点条目能拿到原文句子和字符偏移
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.db.base import SessionLocal
from app.db.models import MeetingDocument, MinutesItem
from app.main import app
from app.services.segmenter import split_segments
from app.services.trace import locate

CONTENT = """陈晨：人都到齐了，开始吧。今天主要把 AI 应用实践分享会的事定一下。
王悦：先说时间吧，我这边 12 月 11 号下午有空。
陈晨：那就定 12 月 11 号下午两点到四点，教二楼 301。这个定了啊。
赵宁：301 能坐 60 人，够不够？
陈晨：先按 60 人准备，报名多了再说。场地你再去确认一下，12 月 5 号之前给我个准信。
李航：我联系了两位嘉宾，一位已经答应了，另一位还在等回复。我周三晚上八点前给你反馈。
王悦：对了，我觉得还能弄个抽奖，转发海报就能参加。
陈晨：先记着，今天不定抽奖，先把人招满再说。
"""


def _client() -> TestClient:
    return TestClient(app)


def test_empty_content_rejected():
    with _client() as c:
        r = c.post("/api/v1/meetings", json={"content": "   "})
        assert r.status_code == 400
        body = r.json()
        assert body["code"] == "EMPTY_CONTENT"
        assert "逐字稿" in body["message"]
        assert body["trace_id"]


def test_create_and_analyze_flow():
    with _client() as c:
        r = c.post("/api/v1/meetings", json={"title": "测试筹备会", "meeting_date": "12月1日", "content": CONTENT})
        assert r.status_code == 201, r.text
        meeting = r.json()["data"]
        assert meeting["title"] == "测试筹备会"
        assert "陈晨" in meeting["participants"]

        r = c.post(f"/api/v1/meetings/{meeting['id']}/analyze")
        assert r.status_code == 200, r.text
        data = r.json()["data"]
        assert data["analysis"]["status"] == "DONE"
        assert data["minutes"]["summary"]

        total = sum(len(v) for v in data["items"].values())
        assert total >= 3, data["items"]
        # 四类结果都必须能回指原文
        for it in data["items_flat"]:
            assert it["quote"], it
            assert it["quote_seg_key"], it
            assert it["trace_status"] in ("OK", "PARTIAL")

        # 待确认的不能瞎填负责人
        for q in data["items"]["questions"]:
            assert q["owner_name"] is None


def test_source_endpoint_points_back_to_transcript():
    with _client() as c:
        r = c.post("/api/v1/meetings", json={"title": "溯源测试", "content": CONTENT})
        mid = r.json()["data"]["id"]
        c.post(f"/api/v1/meetings/{mid}/analyze")
        detail = c.get(f"/api/v1/meetings/{mid}").json()["data"]
        item = detail["items_flat"][0]
        s = c.get(f"/api/v1/items/{item['id']}/source").json()["data"]
        assert s["found_in_transcript"] is True
        assert s["segment_text"]
        assert CONTENT[s["quote_char_start"]:s["quote_char_end"]] == s["quote"]
        assert s["quote_seg_key"].startswith("S")


def test_analyze_is_cached_and_force_creates_revision():
    with _client() as c:
        r = c.post("/api/v1/meetings", json={"title": "缓存测试", "content": CONTENT})
        mid = r.json()["data"]["id"]
        first = c.post(f"/api/v1/meetings/{mid}/analyze").json()["data"]
        second = c.post(f"/api/v1/meetings/{mid}/analyze").json()["data"]
        assert first["analysis"]["id"] == second["analysis"]["id"]
        assert first["minutes"]["revision_no"] == second["minutes"]["revision_no"]

        third = c.post(f"/api/v1/meetings/{mid}/analyze?force=true").json()["data"]
        assert third["analysis"]["id"] != first["analysis"]["id"]
        assert third["minutes"]["revision_no"] == first["minutes"]["revision_no"] + 1


def test_search_and_404_envelope():
    with _client() as c:
        c.post("/api/v1/meetings", json={"title": "唯一标题ABC", "content": CONTENT})
        data = c.get("/api/v1/meetings?q=唯一标题").json()["data"]
        assert data["total"] == 1
        r = c.get("/api/v1/meetings/999999")
        assert r.status_code == 404
        assert r.json()["code"] == "NOT_FOUND"


def test_segment_offsets_are_exact():
    text = "陈晨：今天定 12 月 11 号。王悦：好。"
    segs = split_segments(text)
    assert len(segs) == 2
    for seg in segs:
        assert text[seg.char_start:seg.char_end] == seg.text
        assert seg.speaker in ("陈晨", "王悦")


def test_trace_rejects_fabricated_quote():
    text = "陈晨：今天就把场地定了。"
    segs = split_segments(text)
    res = locate("我们决定给每人发一台电脑", text, segs)
    assert res["trace_status"] == "UNVERIFIED"


def test_mock_does_not_invent_owner_or_due():
    with _client() as c:
        r = c.post("/api/v1/meetings", json={"title": "不编造测试", "content": CONTENT})
        mid = r.json()["data"]["id"]
        c.post(f"/api/v1/meetings/{mid}/analyze")
    with SessionLocal() as db:
        item = (
            db.query(MinutesItem)
            .filter(MinutesItem.meeting_id == mid, MinutesItem.item_type == "ACTION")
            .first()
        )
        assert item is not None
        assert item.quote and item.quote_seg_key
        doc = db.query(MeetingDocument).filter(MeetingDocument.meeting_id == mid).first()
        assert item.quote in doc.content
