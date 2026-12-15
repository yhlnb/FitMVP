"""OpenAI Chat Completions 流。逐段返回文字，按 index 重组工具调用。"""
import json
import os

import httpx


DEFAULT_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


class ChatModel:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.base_url = os.getenv("MODEL_BASE_URL", DEFAULT_URL).rstrip("/")
        self.name = os.getenv("MODEL_NAME", "gemini-3.8-flash")
        self.key = os.getenv("MODEL_API_KEY")
        if not self.key and self.base_url == DEFAULT_URL.rstrip("/"):
            self.key = os.getenv("GEMINI_API_KEY")

    async def stream(self, messages, tools):
        if not self.key:
            raise RuntimeError("缺少模型密钥")
        payload = {"model": self.name, "messages": messages, "tools": tools, "stream": True}
        headers = {"Authorization": f"Bearer {self.key}"}
        calls = {}
        finished = False
        async with self.client.stream("POST", self.base_url + "/chat/completions",
                                      headers=headers, json=payload) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    finished = True
                    break
                chunk = json.loads(data)
                if "error" in chunk:
                    raise RuntimeError("模型调用失败")
                if not chunk.get("choices"):
                    continue
                choice = chunk["choices"][0]
                reason = choice.get("finish_reason")
                if reason:
                    if reason not in ("stop", "tool_calls"):
                        raise RuntimeError("模型回答中断")
                    finished = True
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    yield delta["content"]
                for part in delta.get("tool_calls") or []:
                    idx = part.pop("index", 0)
                    fn = part.pop("function", None) or {}
                    call = calls.setdefault(idx, {"type": "function", "function": {"name": "", "arguments": ""}})
                    # 保留服务端返回的工具元数据，下一轮随 assistant 消息传回。
                    call.update({k: v for k, v in part.items() if v is not None})
                    for key in ("name", "arguments"):
                        call["function"][key] += fn.get(key) or ""
        if not finished:
            raise RuntimeError("模型流提前结束")
        if calls:
            yield [calls[i] for i in sorted(calls)]
