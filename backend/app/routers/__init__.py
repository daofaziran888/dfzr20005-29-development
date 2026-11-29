"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import evidence, resource

# 取证路由含固定前缀 /api/evidence，必须先于通用 /api/{module}/{entry_id} 注册，
# 否则会被动态路径抢先匹配。
ROUTERS = [evidence, resource]
