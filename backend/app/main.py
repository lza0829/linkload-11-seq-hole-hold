from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import seed
from app.routers import api
from app.modules.序空洞搁置.seq_hole_gate import 挂载空洞路由

app = FastAPI(title="链装", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def _启动():
    seed.初始化库()


app.include_router(api)
# 序空洞搁置工程袋：/api/空洞* 与 /api/缺口账* 独立成袋，权威账为专簿「序空洞账」
挂载空洞路由(app)
