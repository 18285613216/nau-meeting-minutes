"""测试环境准备：每次跑测试用一个**新的**临时 SQLite 文件，不碰演示库。

为什么不用固定路径再 unlink：
pytest 先收集（import 测试模块、可能已经建好引擎连接），再执行 sessionstart，
固定文件被"删了重建"时，旧连接还握着已删除的 inode，跨次运行会掺进上次的数据
（真实踩过：搜索用例断言 total==1，实际 2、3 逐次递增）。
改成唯一文件名后，旧数据不可能混进来。
"""
from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

TEST_DB = Path(tempfile.gettempdir()) / f"camp_test_{uuid.uuid4().hex[:10]}.db"

# 必须在 import app.* 之前设置，config 读环境变量
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ.setdefault("ASR_MODE", "none")   # 测试不加载语音模型
os.environ["CAMP_NO_DOTENV"] = "1"
os.environ["CAMP_DATA_DIR"] = str(Path(tempfile.gettempdir()) / f"camp_data_{uuid.uuid4().hex[:8]}")          # 不读 app/.env，避免真 Key 把测试变成真调用
os.environ.pop("LLM_API_KEY", None)         # 强制走 mock
os.environ.pop("LLM_BASE_URL", None)
os.environ.pop("LLM_MODEL", None)


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    """跑完把临时库删掉，不在 %TEMP% 里留垃圾（删不掉也不影响结果）。"""
    try:
        TEST_DB.unlink(missing_ok=True)
        Path(str(TEST_DB) + "-wal").unlink(missing_ok=True)
        Path(str(TEST_DB) + "-shm").unlink(missing_ok=True)
    except OSError:
        pass
