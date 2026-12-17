"""单进程、单事件循环的对话请求保护。"""
from collections import OrderedDict, deque
from ipaddress import ip_address
import math
import os
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException, Request

from .upload import read_chat


DAY = 86_400


class ChatGuard:
    def __init__(self):
        self.minute = int(os.getenv("CHAT_PER_MINUTE", "5"))
        self.day = int(os.getenv("CHAT_PER_DAY", "100"))
        self.timeout = float(os.getenv("GUIDE_TIMEOUT_SECONDS", "90"))
        if min(self.minute, self.day) <= 0 or not math.isfinite(self.timeout) or self.timeout <= 0:
            raise ValueError("对话限额与总时限必须为正数")
        proxy = os.getenv("TRUSTED_PROXY")
        self.proxy = str(ip_address(proxy)) if proxy else None
        self.hits = OrderedDict()
        self.active = set()

    def client(self, request):
        peer = request.client.host if request.client else "unknown"
        if peer == self.proxy:
            # 只有最后一跳可信，取它追加或覆盖的地址，忽略左侧客户端自填内容。
            value = request.headers.get("x-forwarded-for", "").rsplit(",", 1)[-1].strip()
            try:
                return str(ip_address(value))
            except ValueError:
                pass
        return peer

    def admit(self, key):
        now = monotonic()
        # 按最后一次放行时间排列，清除整天未活动的 IP。
        while self.hits and next(iter(self.hits.values()))[-1] <= now - DAY:
            self.hits.popitem(last=False)
        times = self.hits.setdefault(key, deque())
        while times and times[0] <= now - DAY:
            times.popleft()
        wait = 0
        for limit, window in ((self.minute, 60), (self.day, DAY)):
            if len(times) >= limit:
                wait = max(wait, times[-limit] + window - now)
        if wait > 0:
            raise HTTPException(429, "提问太频繁，请稍后再试。",
                                headers={"Retry-After": str(math.ceil(wait))})
        times.append(now)
        self.hits.move_to_end(key)


async def guarded_chat(request: Request):
    guard = request.app.state.guard
    guard.admit(guard.client(request))
    existing, message, content = await read_chat(request)
    cid = existing or str(uuid4())
    if cid in guard.active:
        raise HTTPException(409, "上一条还在回答，请稍等。")
    # 请求级依赖覆盖查历史、整个 SSE 响应和入库，断连或异常也会退出。
    guard.active.add(cid)
    try:
        yield cid, bool(existing), message, content
    finally:
        guard.active.remove(cid)
