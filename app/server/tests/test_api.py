"""临时库使用正式编译器；模型只按脚本流式返回文本，不访问网络。"""
import asyncio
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

import fitcore
from fitcore.tables import load_looks
from app.server.catalog import load_json
from app.server.guards import ChatGuard
from app.server.guide import understand
from app.server.reply import ReplyFilter
from app.server.main import ROOT, create_app
from app.server.model import ChatModel
from app.server.upload import MAX_IMAGE


def make_library(root, *, all_images=False):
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
    # 从真实索引取编号，避免按配置生成虚构的入口 Look。
    for lid in sorted(load_looks()):
        path = f"looks_db/{lid}.md"
        index += f"| {lid} | 工装 | 10–18℃ | {path} |\n"
        fields = ""
        if all_images or lid == "061":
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


QUESTION = "周末 15℃ 怎么穿？"


def plan(recap="", category="外套", **constraints):
    query = {"look_query": {"温区": "15℃"}, "item_queries": [{"品类": category}] if category else [],
             "constraints": constraints}
    return [recap + "\n===QU", "ERY===\r\n", json.dumps(
        {"route": "recommend", "query": query, "image_notes": ""})]


MATCH = plan()
CHAT = ['===QUERY===\n{"route":"chat","image_notes":"图片里看不出服装"}']


def check(lid="061", **kwargs):
    return json.dumps({"look_ids": [lid], **kwargs})


def cards_of(events):
    return next(data for event, data in events if event == "cards")


class Script:
    def __init__(self):
        self.steps = []
        self.requests = []

    async def stream(self, messages, *, understand):
        self.requests.append((messages.copy(), understand))
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        for part in step:
            if isinstance(part, Exception):
                raise part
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
        # 结果块和正文属于同一次调用，分隔行特意跨片段。
        self.model.steps = list(steps)
        if len(steps) >= 3 and isinstance(steps[-2], str):
            self.model.steps[-2:] = [[steps[-2], "\n===ANS", "WER===\n", *steps[-1]]]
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

    async def test_trimmed_message_limit(self):
        message = "衣" * 1000
        events = await self.chat(CHAT, ["好的。"], message=(None, f" {message}\n"))
        self.assertEqual(self.app.state.store.history(events[0][1]["conversation_id"])[0]["content"], message)
        for extra in ({}, {"image": ("invalid.png", b"invalid")}):
            response = await self.client.post("/api/chat", files={"message": (None, message + "服"), **extra})
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.json()["detail"], "需求请控制在 1000 字以内。")

    async def test_sixth_request_limited_even_with_spoofed_forwarding(self):
        with patch("app.server.guards.monotonic", return_value=0) as clock:
            for _ in range(5):
                await self.chat(CHAT, ["好的。"])
            clock.return_value = 1.5
            response = await self.client.post("/api/chat", files={"message": (None, QUESTION)},
                                              headers={"X-Forwarded-For": "192.0.2.1"})
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers["retry-after"], "59")
            clock.return_value = 60
            await self.chat(CHAT, ["好的。"])

    async def test_daily_limit_and_trusted_proxy(self):
        with patch.dict(os.environ, TRUSTED_PROXY="127.0.0.1", CHAT_PER_DAY="1", CHAT_PER_MINUTE="1"):
            self.app.state.guard = ChatGuard()
        async def send(chain):
            self.model.steps = [CHAT, ["好的。"]]
            return await self.client.post("/api/chat", files={"message": (None, QUESTION)},
                                          headers={"X-Forwarded-For": chain})
        with patch("app.server.guards.monotonic", return_value=0) as clock:
            self.assertEqual((await send("192.0.2.1")).status_code, 200)
            denied = await send("192.0.2.2, 192.0.2.1")
            self.assertEqual(denied.status_code, 429)
            self.assertEqual(denied.headers["retry-after"], "86400")
            self.assertEqual((await send("192.0.2.2")).status_code, 200)
            clock.return_value = 86400
            self.assertEqual((await send("192.0.2.1")).status_code, 200)
            self.assertEqual(len(self.app.state.guard.hits), 1)

    async def test_concurrent_followup_and_cancel(self):
        first = await self.chat(CHAT, ["好的。"])
        cid = first[0][1]["conversation_id"]
        fields = {"conversation_id": (None, cid)}
        started = asyncio.Event()

        async def stalled(*args, **kwargs):
            started.set()
            await asyncio.Event().wait()
            yield "不会到达"

        with patch.object(self.model, "stream", stalled):
            task = asyncio.create_task(self.chat(**fields))
            try:
                await asyncio.wait_for(started.wait(), 3)
                denied = await self.client.post("/api/chat", files={"message": (None, QUESTION), **fields})
                self.assertEqual(denied.status_code, 409)
                self.assertEqual(denied.json()["detail"], "上一条还在回答，请稍等。")
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task
        self.assertEqual(len(self.app.state.store.history(cid)), 2)
        self.assertEqual((await self.chat(CHAT, ["好的。"], **fields))[-1][0], "done")

    async def test_guide_timeout_after_partial_text(self):
        with patch.dict(os.environ, GUIDE_TIMEOUT_SECONDS="0.05"):
            self.app.state.guard = ChatGuard()
        closed = asyncio.Event()

        async def stalled(*args, **kwargs):
            try:
                yield "先看外套。"
                await asyncio.Event().wait()
            finally:
                closed.set()

        with patch.object(self.model, "stream", stalled):
            events = await asyncio.wait_for(self.chat(), 3)
        self.assertEqual(events[-1], ("error", {"message": "回答超时，请重试。"}))
        self.assertTrue(closed.is_set())
        cid = events[0][1]["conversation_id"]
        self.assertEqual(self.app.state.store.history(cid), [])
        self.assertNotIn(cid, self.app.state.guard.active)

    async def test_full_guide(self):
        events = await self.chat(plan("周末穿工装。"),
                                 check(item_ids=["ITM-205"], anchor_item_ids=["ITM-204"]),
                                 ["**#061 工装**。", "选圆领衫。"])
        self.assertEqual([e for e, _ in events if e != "status"],
                         ["meta", "delta", "cards", "delta", "delta", "done"])
        self.assertEqual(events[0][1]["message_id"], events[-1][1]["message_id"])
        self.assertEqual([r[1] for r in self.model.requests], [True, False])
        first, second = [r[0][0]["content"] for r in self.model.requests]
        self.assertIn(date.today().isoformat(), first)
        self.assertIn("测试用词甲、测试用词乙", first)
        self.assertIn("===QUERY===", first)
        self.assertNotIn("===ANSWER===", first)
        self.assertIn("===ANSWER===", second)
        self.assertNotIn("{{", first + second)
        look_cards = self.model.result(1)["look_cards"]
        self.assertEqual(len(look_cards), 6)
        self.assertIn("原文 061", str(look_cards))
        self.assertNotIn("原文 074", str(look_cards))
        cards = cards_of(events)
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

    async def test_styling_notes_follow_selected_looks(self):
        notes = {"062": "外套敞开穿。", "061": "  把衬衫下摆收进裤腰。  ", "063": "未选中的说明。"}
        block = check(look_ids=["061", "062"], styling_notes=notes)
        events = await self.chat(plan("周末穿工装。"), block, ["搭配建议。"])
        looks = cards_of(events)["looks"]
        self.assertEqual({row["id"]: row["styling_note"] for row in looks},
                         {"061": "把衬衫下摆收进裤腰。", "062": "外套敞开穿。"})
        self.assertNotIn("未选中的说明", str(events))
        self.assertEqual([event for event, _ in events if event != "status"],
                         ["meta", "delta", "cards", "delta", "done"])
        self.assertEqual(len(self.model.requests), 2)

    async def test_styling_note_limit_after_trimming(self):
        note = "把下摆收进裤腰。" * 10
        self.assertEqual(len(note), 80)
        block = check(look_ids=["061", "062"], styling_notes={"061": f" {note} ", "062": note + "长"})
        events = await self.chat(MATCH, block, ["搭配建议。"])
        looks = {row["id"]: row for row in cards_of(events)["looks"]}
        self.assertEqual(looks["061"]["styling_note"], note)
        self.assertNotIn("styling_note", looks["062"])

    async def test_bad_styling_note_is_omitted_individually(self):
        self.app.state.guard.minute = 30  # 多组独立的过滤样例
        for note in ("#061", "061", "ITM-204", "测试用词甲", "https://fake.test", "预算 500 元。",
                     "===QUERY===", "  ", 7, ["外套敞开穿。"]):
            with self.subTest(note=note):
                block = check(look_ids=["061", "062"], styling_notes={"061": note, "062": "10℃ 时加件开衫。"})
                events = await self.chat(MATCH, block, ["搭配建议。"], message=(None, "预算 500 元。"))
                looks = {row["id"]: row for row in cards_of(events)["looks"]}
                self.assertNotIn("styling_note", looks["061"])
                self.assertEqual(looks["062"]["styling_note"], "10℃ 时加件开衫。")

    async def test_styling_notes_optional_and_scoped_to_valid_attempt(self):
        for block in (check(), check(styling_notes=["加件针织衫。"])):
            events = await self.chat(MATCH, block, ["搭配建议。"])
            self.assertNotIn("styling_note", cards_of(events)["looks"][0])
        failed = check(look_ids=["061", "074"], styling_notes={"061": "无效结果的说明。"})
        events = await self.chat(MATCH, [failed + "\n===ANSWER===\n"], check(), ["搭配建议。"])
        self.assertNotIn("无效结果的说明", str(events))
        self.assertNotIn("styling_note", cards_of(events)["looks"][0])

    async def test_retry_then_last_passed_check_only(self):
        events = await self.chat(MATCH, [check("074") + "\n===ANSWER===\n丢弃。"], check("062", item_ids=["ITM-206"]),
                                 ["#062 直筒裤。"])
        self.assertEqual(self.model.requests[2][0][-2]["role"], "assistant")
        self.assertIn("074", self.model.requests[2][0][-2]["content"])
        self.assertIn("look_cards", str(self.model.requests[2][0][-1]))
        self.assertNotIn("丢弃", str(events))
        self.assertEqual([e for e, _ in events].count("cards"), 1)
        cards = cards_of(events)
        self.assertEqual([r["id"] for r in cards["looks"]], ["062"])
        item = cards["items"][0]
        self.assertEqual((item["price_label"], item["link_label"]), ("价格待补", "链接待补"))
        self.assertIsNone(item["product_url"])
        self.assertIsNone(item["image"])

    async def test_alt_and_model_cannot_supply_purchase_data(self):
        events = await self.chat(plan(色系=["白色系"]),
                                 check(alt_item_ids=["ITM-204"], price_amount=7, product_url="https://fake.test"),
                                 ["近似色。", "款号ITM-", "999。售价 7", "元。", "https:", "//fake.test"])
        self.assertNotIn("fake.test", str(events))
        self.assertNotIn("ITM-999", str(events))
        self.assertNotIn("7元", str(events))
        cards = cards_of(events)
        self.assertTrue(cards["gaps"])
        self.assertEqual(cards["items"][0]["role"], "alt")
        self.assertIsNone(cards["items"][0]["price_amount"])

    async def test_no_candidates(self):
        events = await self.chat(plan(category=None, 温区="42℃"), '{"look_ids":[]}', ["暂无合适款。"])
        self.assertTrue(cards_of(events)["gaps"])
        self.assertEqual(events[-1][0], "done")
        self.assertTrue(self.model.result(1)["candidates"]["empty"])

    async def test_shared_retry_and_no_leaks(self):
        bad = ["先看周末。\n===QUERY===\n{"]
        for steps in ((bad, bad), (bad, MATCH, check("099"), ["不应显示。"]),
                      (MATCH, [check("099")+"\n===ANSWER===\n"], check("099"), ["不应显示。"])):
            self.model.requests.clear()
            events = await self.chat(*steps)
            self.assertLessEqual(len(self.model.requests), 3)
            self.assertEqual(events[-1][0], "error")
            self.assertLessEqual(str(events).count("先看周末"), 1)
            for hidden in ("不应显示", "===QUERY", "099", "库内缺口"):
                self.assertNotIn(hidden, str(events))

    async def test_hard_constraints_and_cap(self):
        for block in (check(constraints={}), check(look_ids=["061", "062", "063", "071"])):
            first = plan(温区="42℃") if "constraints" in block else MATCH
            events = await self.chat(first, [block+"\n===ANSWER===\n"], '{"look_ids":[]}', ["暂无。"])
            self.assertFalse(cards_of(events)["looks"])
            self.assertEqual(events[-1][0], "done")

    async def test_repair_match_once_without_repeating_recap(self):
        events = await self.chat(plan("复述。", category="未知品类"), plan("重复。"), check(), ["回答。"])
        self.assertEqual([v["text"] for k, v in events if k == "delta"], ["复述。", "\n\n回答。"])
        self.assertEqual(self.model.result(-1)["recap"], "复述。")
        retry_assistant = self.model.requests[1][0][-2]
        self.assertEqual(retry_assistant["role"], "assistant")
        self.assertEqual(json.loads(retry_assistant["content"])["query"]["item_queries"], [{"品类": "未知品类"}])
        self.assertNotIn("复述", retry_assistant["content"])
        self.assertIn("未知品类", str(self.model.requests[1][0][-1]))

    async def test_empty_item_queries_caps_look_cards(self):
        events = await self.chat(plan(category=None), [check("074") + "\n===ANSWER===\n丢弃。"], check("061"), ["好。"])
        look_cards = self.model.result(1)["look_cards"]
        self.assertLessEqual(len(look_cards), 6)
        self.assertEqual(len(look_cards), 6)
        self.assertNotIn("原文 074", str(look_cards))
        self.assertEqual([r["id"] for r in cards_of(events)["looks"]], ["061"])
        self.assertEqual(events[-1][0], "done")

    async def test_drop_braces_or_protocol_after_cards(self):
        events = await self.chat(MATCH, check(), ["夹克到胯。", "尺码按 {M} 选。", "后面。"])
        self.assertEqual(events[-1][0], "done")
        answer = "".join(d["text"] for e, d in events if e == "delta")
        self.assertEqual(answer, "夹克到胯。后面。")
        self.assertNotIn("{", answer)
        stored = self.app.state.store.history(events[0][1]["conversation_id"])
        self.assertEqual(stored[-1]["content"], answer)

    async def test_blank_body_errors_and_leading_blank_lines_trimmed(self):
        blank = await self.chat(plan("复述。"), check(), ["\n\n"])
        self.assertEqual(blank[-1][0], "error")
        self.assertEqual([d["text"] for e, d in blank if e == "delta"], ["复述。"])
        self.assertFalse(self.app.state.store.history(blank[0][1]["conversation_id"]))

        leading = await self.chat(plan("复述。"), check(), ["\n\n", "第一句。"])
        self.assertEqual(leading[-1][0], "done")
        self.assertEqual([d["text"] for e, d in leading if e == "delta"], ["复述。", "\n\n第一句。"])

    async def test_chat_drops_braces_after_first_delta(self):
        events = await self.chat(CHAT, ["好的，谢谢。", "比如 {M} 码。", "还有别的吗？"])
        self.assertEqual(events[-1][0], "done")
        answer = "".join(d["text"] for e, d in events if e == "delta")
        self.assertEqual(answer, "好的，谢谢。还有别的吗？")

    async def test_fenced_json_in_both_stages(self):
        fenced_plan = [
            "周末穿工装。\n===QUERY===\n```json\n"
            + json.dumps({"route": "recommend", "image_notes": "",
                          "query": {"look_query": {"温区": "15℃"}, "item_queries": [], "constraints": {}}})
            + "\n```"
        ]
        fenced_block = f"```json\n{check('061')}\n```"
        events = await self.chat(fenced_plan, fenced_block, ["短夹克到胯。"])
        self.assertEqual(events[-1][0], "done")
        self.assertEqual(len(self.model.requests), 2)
        self.assertEqual([r["id"] for r in cards_of(events)["looks"]], ["061"])
        self.assertEqual([d["text"] for e, d in events if e == "delta"], ["周末穿工装。", "\n\n短夹克到胯。"])

    async def test_no_unlisted_item_or_relaxed_budget(self):
        for first, block in [(MATCH, check(look_ids=[], item_ids=["ITM-205"])),
                             (plan(价格上限="500"), check(item_ids=["ITM-205"], constraints={}))]:
            events = await self.chat(first, [block + "\n===ANSWER===\n"], check(), ["好。"])
            self.assertEqual(cards_of(events)["items"], [])
            self.assertEqual(events[-1][0], "done")

    async def test_chat_protocol_leak(self):
        events = await self.chat(CHAT, ['{"look_ids":["061"]}\n===ANSWER===\n内容。'])
        self.assertEqual(events[-1][0], "error")
        self.assertNotIn("look_ids", str(events))

    async def test_recap_filter_and_chat(self):
        events = await self.chat(plan("预算 1500 元。#061。测试用词甲。"), check(), ["好。"],
                                 message=(None, "预算1500元"))
        self.assertEqual([d["text"] for k, d in events if k == "delta"], ["预算 1500 元。", "\n\n好。"])
        follow = await self.chat(CHAT, ["上次的 #061。#062。"],
                                 conversation_id=(None, events[0][1]["conversation_id"]))
        self.assertIn("#061", str(follow))
        self.assertNotIn("#062", str(follow))
        self.assertNotIn("candidates", self.model.result(-1))
        self.assertEqual(cards_of(follow), {"looks": [], "items": [], "gaps": []})

    async def test_interrupted_after_cards_not_persisted(self):
        events = await self.chat(MATCH, check(), ["半句。", RuntimeError()])
        self.assertEqual(events[-1][0], "error")
        self.assertFalse(self.app.state.store.history(events[0][1]["conversation_id"]))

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
            self.assertEqual(json.loads(saved), cards_of(events))
        follow = await self.chat(CHAT, ["好的。"], conversation_id=(None, meta["conversation_id"]), message=(None, "换一套"))
        self.assertEqual(follow[0][1]["conversation_id"], meta["conversation_id"])
        self.assertEqual([m["content"] for m in self.model.requests[-2][0][1:]], [QUESTION, "工装。", "换一套"])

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
        self.assertEqual(cards_of(events)["items"][0]["price_label"], "价格待补")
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
        self.assertEqual([r["id"] for r in cards_of(follow)["looks"]], ["061"])
        self.assertEqual(cards_of(follow)["items"], [])
        history = self.model.requests[-1][0][1:3]
        self.assertTrue(all(set(row) == {"role", "content"} for row in history))

    async def test_timing_logs_exclude_content_and_errors(self):
        with self.assertLogs("uvicorn.error.fitmvp", level="INFO") as logs:
            await self.chat(MATCH, check(), ["合成回答。"])
            await self.chat(RuntimeError("private error"))
        output = "\n".join(logs.output)
        self.assertIn("round=1 model_ms=", output)
        self.assertIn("round=1 tool=match tool_ms=", output)
        self.assertIn("round=2 tool=check tool_ms=", output)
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
            events = await self.chat(CHAT, ["请换一张图片？"], message=(None, ""), image=("demo.png", data, "image/png"))
            r = await self.client.post("/api/chat", files={"image": ("large.png", data + b"x")})
            self.assertEqual(r.status_code, 413)
        self.assertNotIn("base64", str(self.model.requests[-1]))
        self.assertEqual(self.model.result(-1)["image_notes"], "图片里看不出服装")
        content = self.model.requests[-2][0][-1]["content"]
        self.assertTrue(content[0]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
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

    async def test_health_invalid_image_width_and_error(self):
        self.assertTrue((await self.client.get("/api/health")).json()["ok"])
        self.assertEqual((await self.client.get(f"/api/images/900/{self.digest}.webp")).status_code, 404)
        events = await self.chat(RuntimeError("private error"))
        self.assertEqual([k for k, _ in events], ["meta", "status", "error"])
        self.assertNotIn("private error", str(events))


class EntranceTest(unittest.IsolatedAsyncioTestCase):
    async def test_entrances_with_both_image_sizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_library(root, all_images=True)
            app = create_app(root=root, db_url="sqlite://")
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                    transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                entries = (await client.get("/api/entrances")).json()
                self.assertTrue(8 <= len(entries) <= 12)
                by_look = {entry["look_id"]: entry for entry in entries}
                self.assertEqual(by_look["069"]["chips"]["场景"], "城市日常")
                self.assertEqual(by_look["075"]["subtitle"], "暗黑廓形，适合 0–8℃")
                for key in ("id", "look_id", "title"):
                    self.assertEqual(len({entry[key] for entry in entries}), len(entries))
                for entry in entries:
                    self.assertIn(entry["look_id"], app.state.catalog.library["looks"])
                    self.assertIn(entry["title"], entry["prompt"].format(**entry["chips"]))
                    for key in ("w480", "w1200"):
                        response = await client.get(entry["image"][key])
                        self.assertEqual(response.headers["content-type"], "image/webp")
                        self.assertEqual(Image.open(BytesIO(response.content)).format, "WEBP")

    async def test_invalid_entrance_prevents_startup(self):
        def invalid_config(path):
            if path.name == "entrances.json":
                return [{"look_id": "999"}]
            return load_json(path)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            make_library(root)
            app = create_app(root=root, db_url="sqlite://")
            self.addCleanup(fitcore.set_root, ROOT)
            with patch("app.server.catalog.load_json", side_effect=invalid_config):
                with self.assertRaisesRegex(ValueError, "入口 Look 无效：999"):
                    async with app.router.lifespan_context(app):
                        self.fail("无效的入口不应启动成功")


class ProtocolTest(unittest.IsolatedAsyncioTestCase):
    async def test_first_sentence_precedes_query(self):
        progress = []

        async def chunks():
            yield "周末穿什么？"
            progress.append("query")
            yield "\n===QUERY===\n{}"

        events = understand(chunks(), ReplyFilter("", set(), []), False)
        self.assertEqual(await anext(events), ("delta", {"text": "周末穿什么？"}))
        self.assertFalse(progress)
        self.assertEqual(await anext(events), ("query", "{}"))
        await events.aclose()

    def test_model_defaults_and_custom_endpoint(self):
        with patch.dict(os.environ, {}, clear=True):
            model = ChatModel(None)
            self.assertEqual((model.fast, model.name, model.effort),
                             ("gemini-3.1-flash-lite", "gemini-3.8-flash", "low"))
            os.environ.update(MODEL_BASE_URL="https://example.test/v1", MODEL_NAME="custom",
                              GEMINI_API_KEY="private")
            model = ChatModel(None)
            self.assertEqual((model.fast, model.name, model.effort, model.key),
                             ("custom", "custom", "", None))

    async def test_text_protocol(self):
        def respond(request):
            payload = json.loads(request.content)
            self.assertNotIn("tools", payload)
            self.assertEqual(payload["model"], "fast")
            self.assertEqual(payload["reasoning_effort"], "low")
            return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"好"}}]}\n\ndata: [DONE]\n')

        with patch.dict(os.environ, MODEL_API_KEY="test", MODEL_BASE_URL="https://model.test/v1",
                        UNDERSTAND_MODEL="fast", UNDERSTAND_REASONING_EFFORT="low"):
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                self.assertEqual([c async for c in ChatModel(client).stream([], understand=True)], ["好"])
