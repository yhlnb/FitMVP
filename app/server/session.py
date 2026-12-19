"""v0.1 单人口令会话。登录限额与 ChatGuard 一样按单进程计算。"""
from collections import OrderedDict, deque
import hashlib
import hmac
import json
import math
import os
import re
import secrets
from time import monotonic, time

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders


COOKIE = "__Host-fitmvp"
COOKIE_FLAGS = dict(secure=True, httponly=True, samesite="strict", path="/")
LIFETIME = 30 * 86400
WINDOW = 15 * 60


def derive(passphrase, salt):
    return hashlib.pbkdf2_hmac("sha256", passphrase.encode(), salt, 600_000)


def hash_passphrase(passphrase):
    if not passphrase or len(passphrase.encode()) > 1024:
        raise ValueError("口令长度须为 1 到 1024 字节")
    salt = secrets.token_bytes(16)
    return f"pbkdf2-sha256:600000:{salt.hex()}:{derive(passphrase, salt).hex()}"


def origin(name):
    value = os.getenv(name, "")
    if value and not re.fullmatch(r"https?://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", value):
        raise ValueError(f"{name} 应为完整来源，不能含路径")
    return value


class Sessions:
    def __init__(self, production):
        self.origin = origin("PUBLIC_ORIGIN")
        encoded = os.getenv("ACCESS_PASSPHRASE_HASH")
        self.enabled = bool(encoded)
        if not self.enabled:
            if production:
                raise ValueError("生产环境必须配置 ACCESS_PASSPHRASE_HASH")
            return
        match = re.fullmatch(r"pbkdf2-sha256:600000:([0-9a-f]{32}):([0-9a-f]{64})", encoded)
        if not match:
            raise ValueError("ACCESS_PASSPHRASE_HASH 格式错误")
        self.salt, self.expected = map(bytes.fromhex, match.groups())
        secret = os.getenv("SESSION_SECRET", "").encode()
        if len(secret) < 32:
            raise ValueError("SESSION_SECRET 至少需要 32 字节")
        if not self.origin or (production and not self.origin.startswith("https://")):
            raise ValueError("启用口令需配置 PUBLIC_ORIGIN，生产环境须使用 HTTPS")
        # 换口令或签名密钥时，已签发的会话一起失效。
        self.key = hmac.digest(secret, encoded.encode(), "sha256")
        self.attempts = OrderedDict()

    def sign(self, payload):
        return hmac.digest(self.key, payload.encode(), "sha256").hex()

    def valid(self, token):
        match = re.fullmatch(r"([0-9]{1,12}\.[0-9a-f]{32})\.([0-9a-f]{64})", token)
        if not match:
            return False
        payload, signature = match.groups()
        return (hmac.compare_digest(self.sign(payload), signature)
                and int(payload.split(".")[0]) > time())

    async def verify(self, client, passphrase):
        now = monotonic()
        while self.attempts and next(iter(self.attempts.values()))[-1] <= now - WINDOW:
            self.attempts.popitem(last=False)
        times = self.attempts.setdefault(client, deque())
        while times and times[0] <= now - WINDOW:
            times.popleft()
        if len(times) >= 10:
            wait = math.ceil(times[0] + WINDOW - now)
            raise HTTPException(429, "尝试次数过多，请稍后再试。", headers={"Retry-After": str(wait)})
        # 在线程池校验前先占位，防止并发请求同时通过限额检查。成功不计入失败数。
        times.append(now)
        self.attempts.move_to_end(client)
        actual = await run_in_threadpool(derive, passphrase, self.salt)
        if not hmac.compare_digest(actual, self.expected):
            raise HTTPException(401, "口令不正确。")
        times.remove(now)
        if not times:
            del self.attempts[client]

    async def login(self, request: Request):
        response = JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})
        if self.enabled:
            # 不把错误输入连同口令回显到 FastAPI 校验错误中。
            try:
                raw = bytearray()
                async for chunk in request.stream():
                    if len(raw) + len(chunk) > 8192:
                        raise HTTPException(413, "登录请求过大。")
                    raw.extend(chunk)
                body = json.loads(raw)
                phrase = body.get("passphrase") if isinstance(body, dict) else None
                if not isinstance(phrase, str) or len(phrase.encode()) > 1024:
                    raise ValueError
            except (ValueError, RecursionError):
                raise HTTPException(400, "请用 JSON 提交口令。") from None
            await self.verify(request.app.state.guard.client(request), phrase)
            payload = f"{int(time()) + LIFETIME}.{secrets.token_hex(16)}"
            response.set_cookie(COOKIE, f"{payload}.{self.sign(payload)}", max_age=LIFETIME, **COOKIE_FLAGS)
        return response

    async def logout(self):
        response = JSONResponse({"ok": True}, headers={"Cache-Control": "no-store"})
        response.delete_cookie(COOKIE, **COOKIE_FLAGS)
        return response

    def reject(self, request):
        path = request.scope["path"]
        if not path.startswith("/api/"):
            return None
        if self.enabled and path not in ("/api/health", "/api/session"):
            if not self.valid(request.cookies.get(COOKIE, "")):
                return JSONResponse({"detail": "请先输入访问口令。"}, status_code=401)
        if self.origin and request.method in ("POST", "DELETE"):
            if request.headers.getlist("origin") != [self.origin]:
                return JSONResponse({"detail": "请求来源不匹配。"}, status_code=403)
        return None


class SecurityMiddleware:
    """只改响应起始帧，不读取上传内容或缓冲 SSE。"""
    def __init__(self, app, sessions, headers):
        self.app = app
        self.sessions = sessions
        self.headers = headers

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_headers(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(self.headers)
            await send(message)

        response = self.sessions.reject(Request(scope))
        await (response or self.app)(scope, receive, send_headers)


def install_sessions(app, production):
    sessions = Sessions(production)
    images = ("data: " + origin("IMAGE_ORIGIN")).rstrip()
    headers = {
        "Content-Security-Policy": (
            f"default-src 'self'; img-src 'self' {images}; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        ),
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "X-Robots-Tag": "noindex, nofollow",
    }
    app.add_middleware(SecurityMiddleware, sessions=sessions, headers=headers)
    app.post("/api/session")(sessions.login)
    app.delete("/api/session")(sessions.logout)

    # Starlette 的未处理异常响应由最外层 ServerErrorMiddleware 发送。
    @app.exception_handler(Exception)
    async def internal_error(request, exc):
        return JSONResponse({"detail": "服务暂时不可用。"}, status_code=500, headers=headers)
