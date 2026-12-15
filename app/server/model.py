"""OpenAI Chat Completions 流。只接受文本输出。"""
import json
import os

import httpx


DEFAULT_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"


class ChatModel:
    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.base_url = os.getenv("MODEL_BASE_URL", DEFAULT_URL).rstrip("/")
        self.name = os.getenv("MODEL_NAME", "gemini-3.8-flash")
        gemini = self.base_url == DEFAULT_URL.rstrip("/")
        default = "gemini-3.1-flash-lite" if gemini and "MODEL_NAME" not in os.environ else self.name
        self.fast = os.getenv("UNDERSTAND_MODEL") or default
        self.effort = os.getenv("UNDERSTAND_REASONING_EFFORT", "low" if gemini else "")
        self.key = os.getenv("MODEL_API_KEY")
        if not self.key and gemini:
            self.key = os.getenv("GEMINI_API_KEY")

    async def stream(self, messages, *, understand=False):
        if not self.key:
            raise RuntimeError("缺少模型密钥")
        payload = {"model": self.name, "messages": messages, "stream": True}
        if understand:
            payload["model"] = self.fast
            if self.effort:
                payload["reasoning_effort"] = self.effort
        headers = {"Authorization": f"Bearer {self.key}"}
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
                    if reason != "stop":
                        raise RuntimeError("模型回答中断")
                    finished = True
                delta = choice.get("delta") or {}
                if delta.get("content"):
                    yield delta["content"]
                if delta.get("tool_calls"):
                    raise RuntimeError("模型意外返回工具调用")
        if not finished:
            raise RuntimeError("模型流提前结束")
