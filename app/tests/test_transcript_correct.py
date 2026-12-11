"""v1.2.0 语音接入与校正：上传 → 转写 → 人工校对（原 ASR 留底）→ 原文替换。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services import asr

RAW = "晨晨：今天把分享会的事情过一下。王岳：场地定在教二楼 301。"
FIXED = "陈晨：今天把分享会的事情过一下。王悦：场地定在教二楼 301。"


def _fake(_path, language="zh", **kwargs):
    return {"text": RAW, "segments": [{"start": 0.0, "end": 2.5, "text": RAW}],
            "language": "zh", "duration_s": 12.5, "model": "fake-small", "cost_ms": 120}


def _voice_meeting(c: TestClient) -> tuple[int, dict]:
    mid = c.post("/api/v1/meetings", json={"content": "陈晨：先对一下时间。\n王悦：好。"}).json()["data"]["id"]
    r = c.post(f"/api/v1/meetings/{mid}/audio",
               files={"file": ("demo.wav", b"RIFF" + b"\0" * 64, "audio/wav")})
    assert r.status_code == 201, r.text
    return mid, r.json()["data"]


def test_correct_transcript_keeps_original_and_replaces_document(monkeypatch):
    monkeypatch.setattr(asr, "transcribe", _fake)
    with TestClient(app) as c:
        mid, audio = _voice_meeting(c)
        tid = audio["transcript_id"]

        rows = c.get(f"/api/v1/meetings/{mid}/transcripts").json()["data"]
        assert rows[0]["id"] == tid
        assert rows[0]["corrected"] is False
        assert rows[0]["preview"]

        r = c.patch(f"/api/v1/meetings/{mid}/transcripts/{tid}", json={"content": FIXED, "confirm": True})
        assert r.status_code == 200, r.text
        body = r.json()["data"]
        assert body["chars"] == len(FIXED)
        assert body["corrected"] is True and body["confirmed"] is True

        d = c.get(f"/api/v1/meetings/{mid}").json()["data"]
        assert d["content"] == FIXED
        assert d["char_count"] == len(FIXED)
        assert len(d["segments"]) >= 2  # 段落重建，否则溯源还在旧句子上

        rows = c.get(f"/api/v1/meetings/{mid}/transcripts").json()["data"]
        assert rows[0]["corrected"] is True
        assert rows[0]["original_chars"] > 0  # 原 ASR 结果留底


def test_correct_rejects_empty_missing_and_cross_meeting(monkeypatch):
    monkeypatch.setattr(asr, "transcribe", _fake)
    with TestClient(app) as c:
        mid, audio = _voice_meeting(c)
        tid = audio["transcript_id"]

        r = c.patch(f"/api/v1/meetings/{mid}/transcripts/{tid}", json={"content": "   "})
        assert r.status_code == 400
        assert r.json()["code"] == "TRANSCRIPT_EMPTY"
        assert "不能为空" in r.json()["message"]

        assert c.patch(f"/api/v1/meetings/{mid}/transcripts/99999", json={"content": "x"}).status_code == 404

        other = c.post("/api/v1/meetings", json={"content": "甲：别的会。\n乙：好。"}).json()["data"]["id"]
        r = c.patch(f"/api/v1/meetings/{other}/transcripts/{tid}", json={"content": "x"})
        assert r.status_code == 404
