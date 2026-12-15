"""一次回答有独立的候选集、读卡额度和校验结果；不把工具输出直接推给前端。"""
from datetime import date
import json
import re
from time import perf_counter

from starlette.concurrency import run_in_threadpool

import fitcore
from fitcore.check import load_banned
from .catalog import load_json


GUIDE_FILES = ("00-role.md", "10-understand.md", "20-retrieve.md", "30-validate.md",
               "40-answer.md", "50-output-web.md")
MAX_ROUNDS = 12
MAX_RETRIES = 2
GAP = "当前库内缺口：没有找到符合这些条件的搭配。"


class Prompts:
    def __init__(self, root):
        guide = root / "prompts/guide"
        sections = [(guide / name).read_text(encoding="utf-8").strip() for name in GUIDE_FILES]
        self.banned = load_banned()
        self.template = "\n\n".join(sections).replace("{{banned_words}}", "、".join(self.banned))
        self.tools = load_json(root / "prompts/tools.json")

    def system(self):
        return self.template.replace("{{today}}", date.today().isoformat())


def failure(reason):
    return {"ok": False, "reasons": [reason]}


class Turn:
    def __init__(self, catalog):
        self.catalog = catalog
        self.marks = {}
        self.candidates = set()
        self.read_looks = set()
        self.cards = None
        self.failures = 0
        self.empty = False

    def match(self, args):
        result = fitcore.run_match(args)
        if result["ok"]:
            self.empty = result["empty"]
            self.marks.update({hit["look"]["ID"]: hit["temp_mark"] for hit in result["looks"]})
            self.candidates.update(self.marks)
            for group in result["items"]:
                self.candidates.update(hit["item"]["Item ID"] for hit in group["candidates"])
        return result

    def read_cards(self, args):
        ids = args.get("ids")
        if not isinstance(ids, list) or not 1 <= len(ids) <= 8 or not all(isinstance(i, str) for i in ids):
            return failure("ids 必须是 1–8 个编号组成的列表")
        if not self.candidates.issuperset(ids):
            return failure("只能读取本轮 match 返回过的编号")
        library = self.catalog.library
        looks = self.read_looks.union(i for i in ids if i in library["looks"])
        if len(looks) > 3:
            return failure("一次回答最多读取 3 张不同的 Look")
        self.read_looks = looks
        return {"ok": True, "cards": [library["looks"].get(i) or library["items"][i] for i in ids]}

    def check(self, args):
        result = fitcore.run_check(args, hydrate=True)
        if not result["ok"]:
            return result
        rows = result["hydrated"]
        if any(r["id"] not in self.marks for r in rows["looks"]):
            return failure("只能选择本轮 match 返回过的 Look")
        if len(rows["looks"]) > 3 or len(rows["items"]) > 5 or len(rows["alts"]) > 2:
            return failure("最多推荐 3 套 Look、5 件单品和 2 件近似替代")
        # 已选 Look 中用来补位的单品可能不属于最初的单品查询。
        for group in ("items", "anchors", "alts"):
            for item in rows[group]:
                if item["id"] not in self.candidates and not any(
                    look["id"] in item["linked_looks"] for look in rows["looks"]
                ):
                    return failure("只能从 match 候选或选中的 Look 中选单品")
        self.cards = self.catalog.cards(rows, self.marks)
        return result

    def invoke(self, fn):
        name = fn["name"]
        handlers = {"match": self.match, "read_cards": self.read_cards, "check": self.check}
        if name not in handlers:
            return failure("未知工具")
        try:
            args = json.loads(fn["arguments"])
            if not isinstance(args, dict):
                raise ValueError
            result = handlers[name](args)
        except (ValueError, TypeError, AttributeError, KeyError):
            result = failure("工具参数格式错误，请按工具定义修正")
        if name == "check" and not result["ok"]:
            self.failures += 1
        return result


async def guide(model, prompts, catalog, history, content, reply, timing):
    messages = [{"role": "system", "content": prompts.system()}, *history,
                {"role": "user", "content": content}]
    turn = Turn(catalog)
    yield "status", {"stage": "understanding"}
    for number in range(1, MAX_ROUNDS + 1):
        calls = []
        pending = ""
        writing = False
        async for chunk in timing.model_stream(number, model.stream(messages, prompts.tools)):
            if isinstance(chunk, list):
                calls = chunk
            elif turn.cards is not None:
                if not writing:
                    yield "status", {"stage": "writing"}
                    writing = True
                pending += chunk
                while boundary := re.search(r"[。！？\n]", pending):
                    end = boundary.end()
                    yield "delta", {"text": reply.checked_text(pending[:end], turn.cards)}
                    pending = pending[end:]
        if writing:
            if calls:
                raise ValueError("回答中不能切换工具")
            if pending:
                yield "delta", {"text": reply.checked_text(pending, turn.cards)}
            yield "cards", turn.cards
            return
        if not calls:
            break
        messages.append({"role": "assistant", "content": None, "tool_calls": calls})
        for call in calls:
            fn = call["function"]
            yield "status", {"stage": "checking" if fn["name"] == "check" else "matching"}
            start = perf_counter()
            ok = False
            try:
                result = await run_in_threadpool(turn.invoke, fn)
                ok = result["ok"]
            finally:
                timing.tool(number, fn["name"], start, ok)
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": json.dumps(result, ensure_ascii=False)})
            if turn.failures > MAX_RETRIES or turn.empty:
                break
        if turn.failures > MAX_RETRIES or turn.empty:
            break

    yield "status", {"stage": "writing"}
    yield "delta", {"text": GAP}
    yield "cards", {"looks": [], "items": [], "gaps": [GAP]}
