"""引擎 / 会话 / 建表。

一句话：所有表都由 models.py 里的 ORM 定义，启动时 create_all；
已有库不会被覆盖，加字段才需要手动迁移（第一版不需要 Alembic）。
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

# 确保 data 目录存在（sqlite 不会自己建目录）
DB_URL = settings.db_url
DB_PATH = Path(DB_URL.replace("sqlite:///", ""))
if DB_URL.startswith("sqlite:///"):
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    DB_URL,
    connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {},
    future=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_conn, _record):  # pragma: no cover - 连接级副作用
    """SQLite 默认不校验外键，打开它；顺便 WAL 提升并发读。"""
    if DB_URL.startswith("sqlite"):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


class Base(DeclarativeBase):
    """所有表的基类。"""


def get_db() -> Iterator[Session]:
    """FastAPI 依赖：每个请求一个会话，用完必关。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _migrate(conn) -> None:
    """SQLite 老库补列，避免升级后打不开。"""
    cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(minutes)")}
    if "saved_at" not in cols:
        conn.exec_driver_sql("ALTER TABLE minutes ADD COLUMN saved_at DATETIME")
    if "dirty" not in cols:
        conn.exec_driver_sql("ALTER TABLE minutes ADD COLUMN dirty BOOLEAN DEFAULT 1")


def init_db() -> None:
    """建表（幂等）。"""
    from app.db import models  # noqa: F401  保证模型已注册到 metadata

    Base.metadata.create_all(bind=engine)


def table_names() -> list[str]:
    from sqlalchemy import inspect

    return sorted(inspect(engine).get_table_names())
