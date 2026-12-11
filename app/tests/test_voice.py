"""T2：语音转写接入（上传音频 → 逐字稿新版本 → 原文同步）。

模型本身是重依赖，测试里一律 monkeypatch 掉 asr.transcribe，
只验证"上传-落库-版本-原文替换-错误分支"这些业务逻辑。
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services import asr
from app.services import meetings as svc

TEXT = "陈晨：今天把分享会的事过一下。\n王悦：场地定在教二楼 301。"


def _fake(_path, language="zh", **kwargs):
    return {
        "text": TEXT,
        "segments": [{"start": 0.0, "end": 2.5, "text": TEXT}],
        "language": "zh",
        "duration_s": 12.5,
        "model": "small",
        "cost_ms": 900,
    }


def _new_meeting(c: TestClient) -> int:
    r = c.post("/api/v1/meetings", json={"content": "陈晨：先记一下，今天不定抽奖。", "meeting_date": "2026-12-11 14:00"})
    assert r.status_code == 201
    return r.json()["data"]["id"]


def test_upload_creates_transcript_and_replaces_content(monkeypatch):
    monkeypatch.setattr(asr, "transcribe", _fake)
    with TestClient(app) as c:
        mid = _new_meeting(c)
        r = c.post(f"/api/v1/meetings/{mid}/audio",
                   files={"file": ("meeting.wav", b"RIFF" + b"\0" * 64, "audio/wav")})
        assert r.status_code == 201, r.text
        data = r.json()["data"]
        assert data["text"] == TEXT
        assert data["revision_no"] == 1
        assert data["duration_s"] == 12.5

        d = c.get(f"/api/v1/meetings/{mid}").json()["data"]
        assert d["content"] == TEXT
        assert d["char_count"] == len(TEXT)
        # 原文换成语音内容后要重新切句，否则溯源还在旧句子上
        assert len(d["segments"]) >= 2

        # 再传一次，版本号要递增（第 1 版、第 2 版…）
        r2 = c.post(f"/api/v1/meetings/{mid}/audio",
                    files={"file": ("again.wav", b"RIFF" + b"\0" * 64, "audio/wav")})
        assert r2.status_code == 201
        assert r2.json()["data"]["revision_no"] == 2
        rows = c.get(f"/api/v1/meetings/{mid}/transcripts").json()["data"]
        assert [x["revision_no"] for x in rows] == [2, 1]


def test_rejects_bad_input(monkeypatch):
    monkeypatch.setattr(asr, "transcribe", _fake)
    with TestClient(app) as c:
        mid = _new_meeting(c)
        assert c.post(f"/api/v1/meetings/{mid}/audio",
                      files={"file": ("a.txt", b"hello", "text/plain")}).status_code == 400
        assert c.post(f"/api/v1/meetings/{mid}/audio",
                      files={"file": ("a.wav", b"", "audio/wav")}).status_code == 400
        assert c.post("/api/v1/meetings/999999/audio",
                      files={"file": ("a.wav", b"RIFF" + b"\0" * 8, "audio/wav")}).status_code == 404


def test_size_limit(monkeypatch):
    monkeypatch.setattr(asr, "transcribe", _fake)
    monkeypatch.setattr(svc, "AUDIO_MAX_BYTES", 10)
    with TestClient(app) as c:
        mid = _new_meeting(c)
        r = c.post(f"/api/v1/meetings/{mid}/audio",
                   files={"file": ("big.wav", b"RIFF" + b"\0" * 100, "audio/wav")})
        assert r.status_code == 413


def test_asr_failure_keeps_old_content(monkeypatch):
    def boom(_path, language="zh", **kwargs):
        raise asr.AsrError("模型没装")

    monkeypatch.setattr(asr, "transcribe", boom)
    with TestClient(app) as c:
        mid = _new_meeting(c)
        old = c.get(f"/api/v1/meetings/{mid}").json()["data"]["content"]
        r = c.post(f"/api/v1/meetings/{mid}/audio",
                   files={"file": ("a.wav", b"RIFF" + b"\0" * 8, "audio/wav")})
        assert r.status_code == 503
        assert "模型没装" in r.json()["message"]
        # 转写失败不能把原逐字稿弄丢
        assert c.get(f"/api/v1/meetings/{mid}").json()["data"]["content"] == old
