"""按请求关联各轮耗时，日志不包含消息、模型参数、工具载荷或异常正文。"""
import logging
from secrets import token_hex
from time import perf_counter


logger = logging.getLogger("uvicorn.error.fitmvp")


class Timing:
    def __init__(self):
        self.trace = token_hex(6)
        self.start = perf_counter()
        self.first_delta_ms = None

    async def model_stream(self, number, stream):
        # 排除调用方消费流片段（包括向慢客户端发送 SSE）所花的时间。
        elapsed = 0
        ok = False
        start = perf_counter()
        try:
            async for chunk in stream:
                elapsed += perf_counter() - start
                try:
                    yield chunk
                finally:
                    start = perf_counter()
            ok = True
        finally:
            elapsed += perf_counter() - start
            logger.info("trace=%s round=%d model_ms=%.2f ok=%s", self.trace, number, elapsed * 1000, ok)

    def tool(self, number, name, start, ok):
        # 工具名也来自模型，未知名称不原样写入日志。
        label = name if name in ("match", "read_cards", "check") else "unknown"
        logger.info("trace=%s round=%d tool=%s tool_ms=%.2f ok=%s",
                    self.trace, number, label, (perf_counter() - start) * 1000, ok)

    def delta(self, text):
        if self.first_delta_ms is None and text.strip():
            self.first_delta_ms = round((perf_counter() - self.start) * 1000, 2)

    def finish(self, ok):
        logger.info("trace=%s first_delta_ms=%s total_ms=%.2f ok=%s", self.trace,
                    self.first_delta_ms, (perf_counter() - self.start) * 1000, ok)
