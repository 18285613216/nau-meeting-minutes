"""v1.3.0：语音逐字稿带发言人编号 + 会议音频播放接口。"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import asr

SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "voice_demo.wav"

NUMBERED = "1：我是陈晨。\n2：我是王悦。"


@pytest.fixture
def fake_asr(monkeypatch):
    def _fake(_path, language="zh", speakers=None):
        return {
            "text": NUMBERED,
            "plain_text": "我是陈晨。我是王悦。",
            "speaker_count": 2,
            "speaker_method": "test",
            "segments": [
                {"start": 0.0, "end": 1.0, "text": "我是陈晨。", "speaker": 1},
                {"start": 1.0, "end": 2.0, "text": "我是王悦。", "speaker": 2},
            ],
            "language": "zh",
            "duration_s": 2.0,
            "model": "small",
            "cost_ms": 1,
        }

    monkeypatch.setattr(asr, "transcribe", _fake)
    return _fake


def test_audio_upload_numbers_speakers_and_lists(fake_asr):
    with TestClient(app) as c:
        _test_body(c)


def _test_body(c):
    mid = c.post("/api/v1/meetings", json={"content": NUMBERED}).json()["data"]["id"]

    data = SAMPLE.read_bytes()
    r = c.post(f"/api/v1/meetings/{mid}/audio", files={"file": ("demo.wav", data, "audio/wav")})
    assert r.status_code == 201, r.text
    body = r.json()["data"]
    assert body["speaker_count"] == 2
    assert body["text"].splitlines()[0].startswith("1：")

    row = c.get(f"/api/v1/meetings/{mid}/transcripts/{body['transcript_id']}").json()["data"]
    for line in row["content"].splitlines():
        assert re.match(r"^\d+：", line), line

    rows = c.get(f"/api/v1/meetings/{mid}/audio").json()["data"]
    assert len(rows) == 1
    assert rows[0]["url"].endswith(f"/audio/{rows[0]['id']}/file")

    f = c.get(rows[0]["url"])
    assert f.status_code == 200
    assert len(f.content) == rows[0]["size_bytes"]

    other = c.post("/api/v1/meetings", json={"content": "别的会"}).json()["data"]["id"]
    assert c.get(f"/api/v1/meetings/{other}/audio/{rows[0]['id']}/file").status_code == 404


def test_audio_endpoints_404_for_missing_meeting():
    with TestClient(app) as c:
        assert c.get("/api/v1/meetings/999999/audio").status_code == 404
        assert c.get("/api/v1/meetings/999999/audio/1/file").status_code == 404
