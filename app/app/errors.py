"""业务错误：统一带 code，交给 main.py 的处理器转成 {code,message,data,trace_id}。

code 约定：400 参数/内容问题、404 找不到、502 外部依赖（模型）失败。
"""
from __future__ import annotations

from typing import Any


class ApiError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400, data: Any = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.data = data or {}


class NotFound(ApiError):
    def __init__(self, what: str = "资源"):
        super().__init__("NOT_FOUND", f"{what}不存在", 404)
