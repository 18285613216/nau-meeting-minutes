"""配置：只从环境变量 / .env 读，代码里不出现任何密钥。

优先级：真实环境变量 > 进程同目录/上级目录的 .env > 默认值。
这样"启动只有一条命令"（README 要求）不需要额外安装 python-dotenv。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent          # app/
ROOT_DIR = APP_DIR.parent                                  # 项目根
WEB_DIR = APP_DIR / "web"
DATA_DIR = ROOT_DIR / "data"


def _load_dotenv() -> None:
    """把 .env 里的 KEY=VALUE 塞进 os.environ（不覆盖已存在的真实环境变量）。

    CAMP_NO_DOTENV=1 时不读 .env —— 测试要用 mock，不能被本机真实 Key 悄悄换掉 provider。
    """
    if os.environ.get("CAMP_NO_DOTENV") == "1":
        return
    for candidate in (ROOT_DIR / ".env", APP_DIR / ".env"):
        if not candidate.is_file():
            continue
        for raw in candidate.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and value and key not in os.environ:
                os.environ[key] = value
        break


_load_dotenv()


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Settings:
    app_name: str = "会议纪要助手"
    version: str = "1.10.0"
    host: str = _env("HOST", "127.0.0.1")
    port: int = int(_env("PORT", "8000") or 8000)
    db_url: str = _env("DATABASE_URL", f"sqlite:///{DATA_DIR / 'camp.db'}")
    # 模型：三件套缺任何一个就走 mock 模式（保证无 Key 也能演示、也能自测）
    llm_base_url: str = _env("LLM_BASE_URL")
    llm_api_key: str = _env("LLM_API_KEY")
    llm_model: str = _env("LLM_MODEL")
    llm_timeout: float = float(_env("LLM_TIMEOUT", "60") or 60)
    asr_mode: str = _env("ASR_MODE", "local")     # local | vendor | none
    data_dir: Path = field(default=Path(_env("CAMP_DATA_DIR", str(DATA_DIR))))

    @property
    def llm_ready(self) -> bool:
        return bool(self.llm_base_url and self.llm_api_key and self.llm_model)

    @property
    def llm_mode(self) -> str:
        return "live" if self.llm_ready else "mock"

    def public(self) -> dict:
        """能安全返回给前端/写进 /health 的部分（绝不含密钥）。"""
        return {
            "app_name": self.app_name,
            "version": self.version,
            "llm_mode": self.llm_mode,
            "llm_model": self.llm_model or "(mock)",
            "asr_mode": self.asr_mode,
            "db": "sqlite" if self.db_url.startswith("sqlite") else "mysql",
        }


settings = Settings()
settings.data_dir.mkdir(parents=True, exist_ok=True)
