"""测试环境准备：用独立的 SQLite 文件，不碰演示库。"""
from __future__ import annotations

import os
from pathlib import Path

# 必须在 import app.* 之前设置，config 读环境变量
TEST_DB = Path(__file__).resolve().parent.parent / "data" / "test_camp.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ.setdefault("ASR_MODE", "none")   # 测试不加载语音模型
os.environ["CAMP_NO_DOTENV"] = "1"          # 不读 app/.env，避免真 Key 把测试变成真调用
os.environ.pop("LLM_API_KEY", None)         # 强制走 mock
os.environ.pop("LLM_BASE_URL", None)
os.environ.pop("LLM_MODEL", None)


def pytest_sessionstart(session):  # noqa: ARG001
    TEST_DB.parent.mkdir(parents=True, exist_ok=True)
    if TEST_DB.exists():
        TEST_DB.unlink()
