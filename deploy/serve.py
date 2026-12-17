"""镜像入口。API 路由优先，静态目录只包含前端构建产物。"""
from fastapi.staticfiles import StaticFiles

from .main import ROOT, app

app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="client")
