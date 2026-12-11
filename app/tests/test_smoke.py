"""冒烟测试：不需要起服务也能跑，验证信封、trace_id、异常兜底三件事。

    .venv\\Scripts\\python.exe -m pytest tests -q
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_time_envelope():
    r = client.get("/api/v1/time")
    assert r.status_code == 200
    body = r.json()
    assert body["code"] == 0 and body["message"] == "ok"
    assert body["data"]["timestamp"] > 0
    assert body["trace_id"] and r.headers["X-Trace-Id"] == body["trace_id"]


def test_trace_id_echo():
    r = client.get("/api/v1/time", headers={"X-Trace-Id": "abc123"})
    assert r.headers["X-Trace-Id"] == "abc123"
    assert r.json()["trace_id"] == "abc123"


def test_unknown_api_404_envelope():
    r = client.get("/api/v1/not-exist")
    assert r.status_code == 404
    body = r.json()
    assert body["code"] == 404 and "trace_id" in body


def test_health_no_secret_leak():
    r = client.get("/api/v1/health")
    text = r.text.lower()
    assert r.status_code == 200
    assert "api_key" not in text and "sk-" not in text
