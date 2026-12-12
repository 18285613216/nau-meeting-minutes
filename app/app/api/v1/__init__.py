"""v1 路由汇总：新增业务模块只在这里挂一行。"""
from fastapi import APIRouter

from app.api.v1 import asr, items, materials, meetings, projects, qa, suggestions, tasks

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(asr.router)
api_router.include_router(meetings.router)
api_router.include_router(items.router)
api_router.include_router(projects.router)
api_router.include_router(materials.router)
api_router.include_router(tasks.router)
api_router.include_router(qa.router)
api_router.include_router(suggestions.router)
