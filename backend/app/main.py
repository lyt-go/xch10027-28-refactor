"""海洋环境监测数据分析系统 后端服务入口。

启动：uvicorn app.main:app --host 127.0.0.1 --port 8000
健康检查：GET /api/health
"""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import ROUTERS
from app.routers.voyage_check import router as voyage_check_router
from app.routers.voyage_check import router_single as voyage_check_router_single
from app.store import store

app = FastAPI(title="海洋环境监测数据分析系统", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.get("/api/health")
def health() -> dict[str, object]:
    """健康检查：确认服务已经监听、示例数据已经就绪。"""
    return {"ok": True, "app": settings.app_name, "modules": len(store.module_names())}


@app.get("/api/overview")
def overview() -> dict[str, object]:
    """运营概览：把各业务模块的待处理量汇总成看板卡片。"""
    return store.overview()


# 航次核对接口必须先于资源路由注册：/api/voyage-checks 是独立核对族，
# 不能被 /api/{module} 当作未知模块吞掉。同一路由同时挂到分析族别名下。
for vc_router in (voyage_check_router, voyage_check_router_single):
    app.include_router(vc_router, prefix="/api")
    app.include_router(vc_router, prefix="/api/analysis")

# 资源路由含 /api/{module}，必须放在 health / overview 之后注册，
# 否则固定路径会被动态路径抢先匹配。
for module in ROUTERS:
    app.include_router(module.router)
