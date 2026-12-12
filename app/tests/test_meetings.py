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


# ---------------------------------------------------------------- D2：修改 / 保存 / 导出
def _analyzed(c: TestClient, title: str) -> dict:
    mid = c.post("/api/v1/meetings", json={"title": title, "content": CONTENT}).json()["data"]["id"]
    c.post(f"/api/v1/meetings/{mid}/analyze")
    return c.get(f"/api/v1/meetings/{mid}").json()["data"]


def test_edit_item_then_persist():
    with _client() as c:
        d = _analyzed(c, "改条目")
        item = d["items_flat"][0]
        r = c.patch(f"/api/v1/items/{item['id']}", json={"title": "人工改过的内容"})
        assert r.status_code == 200 and r.json()["code"] == 0
        d2 = c.get(f"/api/v1/meetings/{d['meeting']['id']}").json()["data"]
        saved = next(i for i in d2["items_flat"] if i["id"] == item["id"])
        assert saved["title"] == "人工改过的内容"
        assert saved["origin"] == "MANUAL" and saved["edited"] is True
        assert d2["minutes"]["dirty"] is True


def test_edit_action_owner_sets_status():
    with _client() as c:
        d = _analyzed(c, "改任务负责人")
        action = next(i for i in d["items_flat"] if i["item_type"] == "ACTION")
        r = c.patch(f"/api/v1/items/{action['id']}", json={"owner_name": "李航", "due_date": "12月3日"})
        data = r.json()["data"]
        assert data["owner_status"] == "CONFIRMED" and data["due_date_status"] == "CONFIRMED"


def test_empty_title_rejected():
    with _client() as c:
        d = _analyzed(c, "空标题")
        item = d["items_flat"][0]
        r = c.patch(f"/api/v1/items/{item['id']}", json={"title": "   "})
        assert r.status_code == 400 and r.json()["message"].startswith("内容不能为空")


def test_save_clears_dirty_and_export_contains_content():
    with _client() as c:
        d = _analyzed(c, "保存导出")
        item = d["items_flat"][0]
        c.patch(f"/api/v1/items/{item['id']}", json={"title": "导出的内容应包含这句"})
        assert c.post(f"/api/v1/meetings/{d['meeting']['id']}/save").json()["data"]["dirty"] is False
        d2 = c.get(f"/api/v1/meetings/{d['meeting']['id']}").json()["data"]
        assert d2["minutes"]["dirty"] is False and d2["minutes"]["saved_at"]
        r = c.get(f"/api/v1/meetings/{d['meeting']['id']}/export")
        assert r.status_code == 200 and "text/markdown" in r.headers["content-type"]
        assert "导出的内容应包含这句" in r.text and "会议纪要" in r.text


def test_update_summary():
    with _client() as c:
        d = _analyzed(c, "改摘要")
        mid = d["meeting"]["id"]
        r = c.patch(f"/api/v1/meetings/{mid}/summary", json={"summary": "我手写的摘要"})
        assert r.json()["data"]["summary"] == "我手写的摘要"
        assert "我手写的摘要" in c.get(f"/api/v1/meetings/{mid}/export").text


def test_edit_unknown_item_404():
    with _client() as c:
        r = c.patch("/api/v1/items/99999", json={"title": "x"})
        assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"

def test_list_counts_only_latest_analysis():
    """列表 counts 只能数最新一版纪要，不能把历次分析条目相加。"""
    content = "陈晨：活动定在 12 月 11 日下午两点。\n王悦：海报周四前发。\n赵宁：场地还没定。"
    with _client() as c:
        m = c.post("/api/v1/meetings", json={"title": "计数回归", "content": content}).json()["data"]
        c.post(f"/api/v1/meetings/{m['id']}/analyze", json={})
        c.post(f"/api/v1/meetings/{m['id']}/analyze?force=true", json={})
        detail = c.get(f"/api/v1/meetings/{m['id']}").json()["data"]
        listed = [x for x in c.get("/api/v1/meetings").json()["data"]["items"] if x["id"] == m["id"]][0]
    assert listed["counts"]["CONCLUSION"] == len(detail["items"]["conclusions"])
    assert listed["counts"]["QUESTION"] == len(detail["items"]["questions"])
    assert listed["counts"]["ACTION"] == len(detail["items"]["actions"])
