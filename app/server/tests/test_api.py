"""临时库使用正式编译器；模型只按脚本发工具调用和文字，不访问网络。"""
from datetime import date
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx
from PIL import Image
from sqlalchemy import text

from app.server.main import ROOT, create_app
from app.server.model import ChatModel
from app.server.upload import MAX_IMAGE


def make_library(root):
    for folder in ("looks_db", "items_db", "concepts_db", "DATA/data/images"):
        (root / folder).mkdir(parents=True)
    for folder in ("prompts", "schema"):
        shutil.copytree(ROOT / folder, root / folder)
    (root / "CLAUDE.md").write_text("## 四、禁用词\n> 测试用词甲、测试用词乙\n")
    original = root / "DATA/data/images/look.jpg"
    Image.new("RGB", (20, 30), "red").save(original)
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    (root / "DATA/data/snapshot.json").write_text(json.dumps([
        {"id": "look", "sha256": digest, "image_path": "images/look.jpg",
         "curation_status": "approved", "source_page_url": "https://brand.test/look"}
    ]))
    index = "| ID | 风格 | 温区 | 文件路径 |\n|---|---|---|---|\n"
    for lid in ("061", "062", "063", "071"):
        path = f"looks_db/{lid}.md"
        index += f"| {lid} | 工装 | 10–18℃ | {path} |\n"
        fields = ""
        if lid == "061":
            fields = f"源ID: look\n原图: DATA/data/images/look.jpg\nsha256: {digest[:12]}\n"
        (root / path).write_text(f'---\nid: "{lid}"\ntype: look\ntitle: 工装 {lid}\n{fields}---\n原文 {lid}\n')
    (root / "looks_db/index.md").write_text(index)
    (root / "concepts_db/index.md").write_text("# 概念库\n")
    (root / "items_db/index.md").write_text("""| Item ID | 品类 | 单品描述（版型+特征） | 主色_色系 | 适用温区层 | 关联 Look IDs | 价格 | 购买链接 |
|---|---|---|---|---|---|---|---|
| ITM-204 | 外套 | 短夹克 | 藏青色系 | 外层·中厚 | 061 | — | — |
| ITM-205 | 内搭 | 圆领衫 | 黑色系 | 内层·轻薄 | 061 | 1280 CNY | https://brand.test/shirt |
| ITM-206 | 下装 | 直筒裤 | 黑色系 | 下装·中厚 | 062 | — | — |
""")
    for iid in ("ITM-204", "ITM-205", "ITM-206"):
        (root / f"items_db/{iid}.md").write_text(f"---\nid: {iid}\ntype: item\n---\n")
    subprocess.run([sys.executable, str(ROOT / "scripts/build_library.py"), "--root", str(root)],
                   capture_output=True, check=True)
    return digest


def call(name, **args):
    return {"id": name, "type": "function",
            "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}


MATCH = call("match", look_query={"温区": "15℃"}, item_queries=[{"品类": "外套"}])
EMPTY = call("match", constraints={"温区": "42℃"}, look_query={})
QUESTION = "周末 15℃ 怎么穿？"


def check(lid="061", **kwargs):
    return call("check", query=QUESTION, input_type="文字", look_ids=[lid],
                constraints=kwargs.pop("constraints", {}), **kwargs)


class Script:
    def __init__(self):
        self.steps = []
        self.requests = []

    async def stream(self, messages, tools):
        self.requests.append((messages.copy(), tools))
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        if isinstance(step, dict):
            yield [step]
        else:
            for part in step:
                yield part

    def result(self, request_index):
        return json.loads(self.requests[request_index][0][-1]["content"])


class ApiTest(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.digest = make_library(cls.root)

    async def asyncSetUp(self):
        self.model = Script()
        self.app = create_app(root=self.root, model=self.model, db_url=os.getenv("TEST_DATABASE_URL", "sqlite://"))
        await self.enterAsyncContext(self.app.router.lifespan_context(self.app))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url="http://test"))

    async def chat(self, *steps, **fields):
        self.model.steps = list(steps)
        files = {"message": (None, QUESTION), **fields}
        response = await self.client.post("/api/chat", files=files)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("text/event-stream", response.headers["content-type"])
        events = []
        for block in response.text.strip().split("\n\n"):
            event, data = block.splitlines()
            events.append((event.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
        self.assertEqual(events[0][0], "meta")
        return events

    async def test_full_guide(self):
        events = await self.chat(MATCH, call("read_cards", ids=["061", "ITM-204"]),
                                 check(item_ids=["ITM-205"], anchor_item_ids=["ITM-204"]),
                                 ["**#061 工装**。", "选圆领衫。"])
        self.assertEqual([e for e, _ in events], ["meta"] + ["status"] * 5 + ["delta"] * 2 + ["cards", "done"])
        self.assertEqual([d["stage"] for e, d in events if e == "status"],
                         ["understanding", "matching", "matching", "checking", "writing"])
        self.assertEqual(events[0][1]["message_id"], events[-1][1]["message_id"])
        messages, tools = self.model.requests[0]
        self.assertEqual([t["function"]["name"] for t in tools], ["match", "read_cards", "check"])
        system = messages[0]["content"]
        for value in (date.today().isoformat(), "测试用词甲、测试用词乙", "输出格式 · 产品线"):
            self.assertIn(value, system)
        self.assertNotIn("{{", system)
        self.assertEqual(self.model.result(2)["cards"][0]["body"], "原文 061")
        cards = events[-2][1]
        look = cards["looks"][0]
        self.assertEqual(look["temp_mark"], "✔")
        self.assertEqual(look["item_ids"], ["ITM-205", "ITM-204"])
        self.assertEqual(look["image"]["w480"], f"/api/images/480/{self.digest}.webp")
        item, anchor = cards["items"]
        self.assertEqual((item["role"], item["link_label"], item["product_url"]),
                         ("item", "商品页", "https://brand.test/shirt"))
        self.assertEqual(item["price_label"], "1280 CNY")
        self.assertEqual((anchor["role"], anchor["link_label"]), ("anchor", "品牌页（同款待找）"))
        self.assertEqual(anchor["image"]["from_look"], "061")

    async def test_retry_then_last_passed_check_only(self):
        events = await self.chat(MATCH, check("099"), check(), check("062", item_ids=["ITM-206"]),
                                 ["#062 直筒裤。"])
        self.assertIn("099", self.model.result(2)["reasons"][0])
        self.assertEqual([e for e, _ in events].count("cards"), 1)
        cards = events[-2][1]
        self.assertEqual([r["id"] for r in cards["looks"]], ["062"])
        item = cards["items"][0]
        self.assertEqual((item["price_label"], item["link_label"]), ("价格待补", "链接待补"))
        self.assertIsNone(item["product_url"])
        self.assertIsNone(item["image"])

    async def test_alt_and_model_cannot_supply_purchase_data(self):
        events = await self.chat(MATCH, check(alt_item_ids=["ITM-204"], constraints={"色系": ["白色系"]},
                                              price_amount=7, product_url="https://fake.test"),
                                 ["近似色。", "款号ITM-", "999。售价 7", "元。", "https:", "//fake.test"])
        self.assertNotIn("fake.test", str(events))
        self.assertNotIn("ITM-999", str(events))
        self.assertNotIn("7元", str(events))
        cards = events[-2][1]
        self.assertTrue(cards["gaps"])
        self.assertEqual(cards["items"][0]["role"], "alt")
        self.assertIsNone(cards["items"][0]["price_amount"])

    async def test_no_candidates_or_exhausted_retries(self):
        for steps in ([EMPTY], [MATCH, check("099"), check("099"), check("099")], [["推荐 #099"]]):
            with self.subTest(steps=steps):
                self.model.requests.clear()
                events = await self.chat(*steps)
                self.assertEqual(len(self.model.requests), len(steps))
                self.assertEqual(events[-1][0], "done")
                self.assertEqual(events[-2][1]["items"], [])
                self.assertEqual(events[-2][1]["looks"], [])
                self.assertIn("库内缺口", str(events))
                self.assertNotIn("099", str([v for k, v in events if k == "delta"]))

    async def test_read_cards_restricted_across_calls(self):
        await self.chat(MATCH, call("read_cards", ids=["ITM-205"]), call("read_cards", ids=["061", "062"]),
                        call("read_cards", ids=["061", "063"]), call("read_cards", ids=["071"]),
                        check(), ["工装。"])
        self.assertFalse(self.model.result(2)["ok"])
        self.assertTrue(self.model.result(3)["ok"])
        self.assertTrue(self.model.result(4)["ok"])
        self.assertFalse(self.model.result(5)["ok"])

    async def test_change_vote_and_follow_up(self):
        events = await self.chat(MATCH, check(), ["工装。"])
        meta = events[0][1]
        mid = meta["message_id"]
        for vote in ("up", "down"):
            r = await self.client.post("/api/feedback", json={"message_id": mid, "vote": vote})
            self.assertEqual(r.status_code, 200)
        with self.app.state.store.engine.connect() as conn:
            self.assertEqual(conn.execute(text("SELECT vote FROM feedback WHERE message_id=:id"),
                                          {"id": mid}).scalars().all(), ["down"])
            saved = conn.execute(text("SELECT cards FROM messages WHERE id=:id"), {"id": mid}).scalar()
            self.assertEqual(json.loads(saved), events[-2][1])
        follow = await self.chat(EMPTY, conversation_id=(None, meta["conversation_id"]), message=(None, "换一套"))
        self.assertEqual(follow[0][1]["conversation_id"], meta["conversation_id"])
        self.assertEqual([m["content"] for m in self.model.requests[-1][0][1:]], [QUESTION, "工装。", "换一套"])

    async def test_budget_explanation_survives_streaming_but_quotes_do_not(self):
        explanation = "你说的 1500 元以内，这几件价格还没补上，暂时保证不了。"
        events = await self.chat(
            MATCH, check(item_ids=["ITM-204"], constraints={"价格上限": "1500元"}),
            ["你说的 15", "00 元以内，这几件价格还没补上，暂时保证不了。",
             "这件售价人民币 ", "999。", "CNY 1500 是商品售价。", "你说的 1500 美元以内。", "售价 15 元。",
             "预算 1500 元，但这件只要 999 元。", "测试用", "词甲。"],
            message=(None, "15℃ 穿什么，预算 1500元？"))
        answer = "".join(d["text"] for e, d in events if e == "delta")
        self.assertTrue(answer.startswith(explanation))
        self.assertEqual(answer.count("1500"), 1)
        for bad in ("999", "美元", "售价", "测试用词甲"):
            self.assertNotIn(bad, answer)
        self.assertEqual(events[-2][1]["items"][0]["price_label"], "价格待补")
        stored = self.app.state.store.history(events[0][1]["conversation_id"])
        self.assertEqual(stored[-1]["content"], answer)

    async def test_currency_normalization_and_non_price_numbers(self):
        valid = "你说的 15℃，#061 内搭选 ITM-205。预算 1,500 CNY 暂时保证不了。"
        events = await self.chat(MATCH, check(item_ids=["ITM-205"]),
                                 [valid, "你说的 500 元以内。", "你说的 15 元以内。"],
                                 message=(None, "预算￥1500，气温 15℃"))
        answer = "".join(d["text"] for e, d in events if e == "delta")
        self.assertTrue(answer.startswith(valid))
        self.assertNotIn("元以内", answer)

    async def test_unitless_limit_preserves_budget_but_not_counts_or_temperature(self):
        valid = "单件 1500 元以内这条暂时保证不了。最多 3 套，气温不超过 15℃。"
        events = await self.chat(
            MATCH, check(), [valid, "预算 1200 元。", "预算 3 元。", "预算 15 元。"],
            message=(None, "周六去看展，单件不超过 1500，最多 3 套，气温不超过 15℃"))
        answer = "".join(d["text"] for e, d in events if e == "delta")
        self.assertTrue(answer.startswith(valid))
        self.assertNotIn("预算", answer)

    async def test_colloquial_cny_budget_and_item_prices(self):
        valid = "你说的 1500 元以内。预算 1500 块钱。"
        events = await self.chat(
            MATCH, check(item_ids=["ITM-205"]),
            [valid, "ITM-205 要 1200 块。", "ITM-205 要 1500 块", "钱。", "预算 1200 块。"],
            message=(None, "预算 1500 块，想买件内搭"))
        answer = "".join(d["text"] for e, d in events if e == "delta")
        self.assertTrue(answer.startswith(valid))
        self.assertNotIn("ITM-205", answer)
        self.assertNotIn("1200", answer)

    async def test_budget_only_from_current_user_message(self):
        first = await self.chat(MATCH, check(), ["预算 1500 元暂时保证不了。"],
                                message=(None, "预算1500，搭一套"))
        self.assertIn("1500 元", str(first))
        later = await self.chat(MATCH, check(constraints={"价格上限": "1500元"}),
                                ["你说的 1500 元以内暂时保证不了。"],
                                conversation_id=(None, first[0][1]["conversation_id"]))
        self.assertNotIn("1500 元", str(later))

    async def test_follow_up_references_only_saved_cards_in_this_conversation(self):
        first = await self.chat(MATCH, check("062", item_ids=["ITM-206"]), ["选直筒裤。"],
                                message=(None, "看看 #071 怎么搭"))
        await self.chat(MATCH, check("063"), ["换一套。"])  # 另一个对话
        comparison = "这套比上一套（#062）更正式，也能配 ITM-206。"
        follow = await self.chat(MATCH, check("061"), ["这套比上一套（#0", "62）更正式，也能配 ITM-",
                                                      "206。", "看看 #063。", "上一套 #071。", "#999。"],
                                 conversation_id=(None, first[0][1]["conversation_id"]))
        answer = "".join(d["text"] for e, d in follow if e == "delta")
        self.assertIn(comparison, answer)
        for other in ("#063", "#071", "#999"):
            self.assertNotIn(other, answer)
        self.assertEqual([r["id"] for r in follow[-2][1]["looks"]], ["061"])
        self.assertEqual(follow[-2][1]["items"], [])
        history = self.model.requests[-1][0][1:3]
        self.assertTrue(all(set(row) == {"role", "content"} for row in history))

    async def test_timing_logs_exclude_content_and_errors(self):
        with self.assertLogs("uvicorn.error.fitmvp", level="INFO") as logs:
            await self.chat(MATCH, call("private-tool"), check(), ["合成回答。"])
            await self.chat(RuntimeError("private error"))
        output = "\n".join(logs.output)
        self.assertIn("round=1 model_ms=", output)
        self.assertIn("round=1 tool=match tool_ms=", output)
        self.assertIn("round=3 tool=check tool_ms=", output)
        self.assertIn("first_delta_ms=", output)
        self.assertIn("total_ms=", output)
        self.assertIn("ok=False", output)
        for private in (QUESTION, "合成回答", "private-tool", "private error", "ITM-204", "look_query"):
            self.assertNotIn(private, output)

    async def test_upload_only_in_memory(self):
        buf = BytesIO()
        Image.new("RGB", (20, 30)).save(buf, "PNG")
        data = buf.getvalue().ljust(MAX_IMAGE, b"\0")
        with patch.object(tempfile.SpooledTemporaryFile, "rollover", side_effect=AssertionError):
            events = await self.chat(EMPTY, message=(None, ""), image=("demo.png", data, "image/png"))
            r = await self.client.post("/api/chat", files={"image": ("large.png", data + b"x")})
            self.assertEqual(r.status_code, 413)
        content = self.model.requests[-1][0][-1]["content"]
        self.assertTrue(content[0]["image_url"]["url"].startswith("data:image/png;base64,"))
        history = self.app.state.store.history(events[0][1]["conversation_id"])
        self.assertNotIn("base64", str(history))
        self.assertEqual(history[0]["content"], "")
        r = await self.client.post("/api/chat", files={"image": ("fake.png", b"invalid", "image/png")})
        self.assertEqual(r.status_code, 415)

    async def test_unavailable_media_and_url_provider(self):
        catalog = self.app.state.catalog
        row = catalog.front["061"]
        self.assertIsNone(catalog.image({**row, "data_ready": False}))
        self.assertIsNone(catalog.image({**row, "image_exists": False}))
        catalog.image_url = lambda size, digest: f"https://cdn.test/{digest}/{size}"
        self.assertEqual(catalog.image(row)["w1200"], f"https://cdn.test/{self.digest}/1200")

    async def test_reject_unknown_conversation_and_invalid_vote(self):
        r = await self.client.post("/api/chat", files={"message": (None, QUESTION),
                                                      "conversation_id": (None, "unknown")})
        self.assertEqual(r.status_code, 404)
        for vote, code in (("up", 404), ("invalid", 422)):
            r = await self.client.post("/api/feedback", json={"message_id": "unknown", "vote": vote})
            self.assertEqual(r.status_code, code)

    async def test_health_entrances_local_webp_and_error(self):
        self.assertTrue((await self.client.get("/api/health")).json()["ok"])
        entries = (await self.client.get("/api/entrances")).json()
        self.assertTrue(all(e["look_id"] in self.app.state.catalog.library["looks"] for e in entries))
        for key in ("w480", "w1200"):
            url = next(e["image"][key] for e in entries if e["look_id"] == "061")
            r = await self.client.get(url)
            self.assertEqual(r.headers["content-type"], "image/webp")
            self.assertEqual(Image.open(BytesIO(r.content)).format, "WEBP")
        self.assertEqual((await self.client.get(f"/api/images/900/{self.digest}.webp")).status_code, 404)
        events = await self.chat(RuntimeError("private error"))
        self.assertEqual([k for k, _ in events], ["meta", "status", "error"])
        self.assertNotIn("private error", str(events))


class ProtocolTest(unittest.IsolatedAsyncioTestCase):
    async def test_streamed_tool_arguments_and_metadata(self):
        def respond(request):
            self.assertEqual(str(request.url), "https://model.test/v1/chat/completions")
            self.assertEqual(request.headers["authorization"], "Bearer test")
            self.assertTrue(json.loads(request.content)["stream"])
            parts = [{"index": 0, "id": "c", "function": {"name": "match", "arguments": "{"}},
                     {"index": 0, "function": {"arguments": "}"}, "extra_content": {"token": "test"}}]
            lines = [json.dumps({"choices": [{"delta": {"tool_calls": [p]}}]}) for p in parts]
            return httpx.Response(200, text="".join(f"data: {line}\n\n" for line in lines + ["[DONE]"]))

        with patch.dict(os.environ, MODEL_API_KEY="test", MODEL_BASE_URL="https://model.test/v1"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                chunks = [c async for c in ChatModel(client).stream([], [])]
        self.assertEqual(chunks[0][0]["function"], {"name": "match", "arguments": "{}"})
        self.assertEqual(chunks[0][0]["extra_content"], {"token": "test"})
