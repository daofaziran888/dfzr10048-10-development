"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import resource, takeover

# 接班领域的固定路径要先于 /api/{module}/{entry_id} 注册，避免被动态段吞掉。
ROUTERS = [takeover, resource]
