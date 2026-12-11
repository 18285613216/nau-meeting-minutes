"""FastAPI 入口：统一响应信封 + 链路追踪 + 静态页面托管。

启动（Windows）：
    .venv\\Scripts\\python.exe run.py
    .venv\\Scripts\\python.exe -m uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1 import api_router
from app.config import WEB_DIR, settings
from app.db.base import init_db, table_names
from app.envelope import fail, ok, trace_id_ctx
from app.errors import ApiError

START_AT = time.time()
ASR_STATE: dict = {"ready": None, "detail": "未预热"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动即预热语音模型（后台线程，不阻塞首个请求）。失败只记状态，不影响服务启动。"""
    import threading

    from app.services import asr

    def _warm():
        ready, detail = asr.warmup()
        ASR_STATE.update(ready=ready, detail=detail)
        print(f"[ASR] {detail}")

    init_db()   # 建表（幂等），评委拿到代码第一次启动就能用
    if settings.asr_mode != "none":
        threading.Thread(target=_warm, name="asr-warmup", daemon=True).start()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.version,
    description="AI 训练营 T1（逐字稿→纪要→任务）+ T2（多材料问答 / 语音）",
    lifespan=lifespan,
)


# ---------------------------------------------------------------- 中间件
@app.middleware("http")
async def trace_middleware(request: Request, call_next):
    """每个请求一个 trace_id，既回写响应头也进信封，排障时能对上日志。"""
    tid = request.headers.get("X-Trace-Id") or uuid.uuid4().hex[:16]
    token = trace_id_ctx.set(tid)
    started = time.perf_counter()
    try:
        response = await call_next(request)
    finally:
        cost = (time.perf_counter() - started) * 1000
        trace_id_ctx.reset(token)
    response.headers["X-Trace-Id"] = tid
    response.headers["X-Cost-Ms"] = f"{cost:.1f}"
    return response


# ---------------------------------------------------------------- 异常兜底
@app.exception_handler(StarletteHTTPException)
async def http_exc_handler(request: Request, exc: StarletteHTTPException):
    # 静态资源 404 保持原样，接口 404/405 用信封，前端只需处理一种格式
    if not request.url.path.startswith("/api"):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
    return JSONResponse(fail(exc.status_code, str(exc.detail)), status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(x) for x in first.get("loc", []) if x != "body")
    msg = f"参数有误：{where} {first.get('msg', '请检查输入')}"
    return JSONResponse(fail(422, msg, {"errors": exc.errors()[:3]}), status_code=422)


@app.exception_handler(ApiError)
async def api_error_handler(request: Request, exc: ApiError):
    # 业务错误：已带用户能看懂的提示，原样回传（不包 500）
    return JSONResponse(fail(exc.code, exc.message, exc.data), status_code=exc.status_code)


@app.exception_handler(Exception)
async def unhandled_handler(request: Request, exc: Exception):
    # 不把堆栈丢给前端；细节写服务端日志
    print(f"[ERROR] {request.method} {request.url.path} -> {type(exc).__name__}: {exc}")
    return JSONResponse(fail(500, "服务器开小差了，请稍后重试"), status_code=500)


# ---------------------------------------------------------------- 接口
@app.get("/api/v1/health", summary="健康检查：启动脚本与评委先看这个")
async def health():
    try:
        tables = table_names()
        db_ok = "camp.db" in " ".join(tables) or "meeting" in tables
        db_info = {"status": "ok" if db_ok else "empty", "tables": len(tables)}
    except Exception as exc:  # 数据库坏了也要能回一个可读的健康检查
        db_info = {"status": "error", "detail": str(exc)[:200]}
    return ok(
        {
            **settings.public(),
            "asr_ready": ASR_STATE["ready"],
            "asr_detail": ASR_STATE["detail"],
            "db_detail": db_info,
            "uptime_s": round(time.time() - START_AT, 1),
        }
    )


@app.get("/api/v1/time", summary="联调冒烟接口")
async def server_time():
    now = time.time()
    return ok(
        {
            "server_time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
            "timestamp": int(now),
            "uptime_s": round(now - START_AT, 1),
            "version": settings.version,
        }
    )


app.include_router(api_router)


# ---------------------------------------------------------------- 静态页面
# 放在最后注册：/api/* 先匹配，其余交给 web/ 下的静态文件（无需 Node 构建）
if WEB_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(WEB_DIR), html=True), name="web")
else:  # web/ 缺失时也能起来，方便纯接口调试
    @app.get("/", include_in_schema=False)
    async def no_web():
        return ok({"hint": "web/ 目录不存在，仅接口可用"})
