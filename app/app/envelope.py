"""统一响应信封：所有接口只返回这一种结构，前端只写一次解析。

{ "code": 0, "message": "ok", "data": ..., "trace_id": "..." }
code=0 表示成功；非 0 表示业务/系统错误，message 一定是给人看的中文。
"""
from __future__ import annotations

from contextvars import ContextVar

trace_id_ctx: ContextVar[str] = ContextVar("trace_id", default="")


def ok(data=None, message: str = "ok") -> dict:
    return {"code": 0, "message": message, "data": data, "trace_id": trace_id_ctx.get()}


def fail(code: int, message: str, data=None) -> dict:
    return {"code": code, "message": message, "data": data, "trace_id": trace_id_ctx.get()}
