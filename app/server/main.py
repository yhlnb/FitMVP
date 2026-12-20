"""FitMVP v0 API. Run from the repository root with uvicorn app.server.main:app."""
import asyncio
from contextlib import aclosing, asynccontextmanager
import json
import os
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
import httpx
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

import fitcore
from .catalog import Catalog
from .db import Store, database_url
from .guards import guarded_chat, ChatGuard
from .guide import Prompts, guide
from .images import WIDTHS, cdn_signer
from .model import ChatModel
from .reply import ReplyFilter
from .session import install_sessions, origin
from .timing import Timing


ROOT = Path(__file__).resolve().parents[2]


class Feedback(BaseModel):
    message_id: str
    vote: Literal["up", "down"]


def event(name, data):
    return f"event: {name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def create_app(*, root=ROOT, model=None, db_url=None, image_url=None):
    @asynccontextmanager
    async def lifespan(app):
        app.state.guard = ChatGuard()
        fitcore.set_root(root)
        app.state.prompts = Prompts(root)
        app.state.catalog = Catalog(root / "build", remote_images=sign_image is not None)
        store = app.state.store = Store(db_url or database_url())
        try:
            await run_in_threadpool(store.migrate)
            async with httpx.AsyncClient(timeout=httpx.Timeout(30, connect=10)) as client:
                app.state.model = model or ChatModel(client)
                yield
        finally:
            store.engine.dispose()
            fitcore.set_root(ROOT)

    production = os.getenv("ENV") == "production"
    docs = dict(docs_url=None, redoc_url=None, openapi_url=None) if production else {}
    app = FastAPI(lifespan=lifespan, **docs)
    install_sessions(app, production)
    sign_image = image_url or cdn_signer(origin("IMAGE_ORIGIN"))

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/entrances")
    def entrances(response: Response):
        response.headers["Cache-Control"] = "private, no-store"
        return app.state.catalog.home()

    @app.get("/api/images/{width}/{digest}.webp")
    def image(width: int, digest: str):
        hashes = app.state.catalog.hashes
        if width not in WIDTHS or hashes.get(digest[:12]) != digest:
            raise HTTPException(404, "找不到图片。")
        if sign_image:
            # 点击大图时才签名。浏览器复用跳转的时间要短于 CDN 的 300 秒有效期。
            return RedirectResponse(sign_image(width, digest), status_code=302,
                                    headers={"Cache-Control": "private, max-age=240"})
        path = root / "build/images" / str(width) / f"{digest}.webp"
        if not path.is_file():
            raise HTTPException(404, "找不到图片。")
        return FileResponse(path, media_type="image/webp")

    @app.post("/api/feedback")
    def feedback(body: Feedback):
        if not app.state.store.vote(body.message_id, body.vote):
            raise HTTPException(404, "找不到这条回答。")
        return {"ok": True}

    @app.post("/api/chat")
    async def chat(turn=Depends(guarded_chat)):
        timing = Timing()
        cid, existing, message, content = turn
        store = app.state.store
        history = []
        history_ids = set()
        if existing:
            history = await run_in_threadpool(store.history, cid)
            if not history:
                raise HTTPException(404, "找不到这段对话。")
            history_ids = await run_in_threadpool(store.card_ids, cid)
        reply = ReplyFilter(message, history_ids, app.state.prompts.banned)
        mid = str(uuid4())

        async def stream():
            yield event("meta", {"conversation_id": cid, "message_id": mid})
            cards = None
            answer = []
            ok = False
            try:
                events = guide(app.state.model, app.state.prompts, app.state.catalog,
                               history, content, reply, timing)
                async with asyncio.timeout(app.state.guard.timeout), aclosing(events):
                    async for name, data in events:
                        if name == "delta":
                            timing.delta(data["text"])
                            answer.append(data["text"])
                        if name == "cards":
                            cards = data
                        yield event(name, data)
                if cards is None:
                    raise ValueError("缺少结果")
                await run_in_threadpool(store.save_turn, cid, mid, message, "".join(answer), cards)
                ok = True
                yield event("done", {"message_id": mid})
            except (TimeoutError, httpx.TimeoutException):
                yield event("error", {"message": "回答超时，请重试。"})
            except Exception:
                # 模型和数据库异常可能含请求内容或凭据，不转发异常正文。
                yield event("error", {"message": "这次搭配没能完成，请稍后重试。"})
            finally:
                timing.finish(ok)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "private, no-store", "X-Accel-Buffering": "no"})

    return app


app = create_app()
