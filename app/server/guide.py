"""先理解，再选款写作。模型只输出文本，检索与回表均由服务端执行。"""
from contextlib import aclosing
from datetime import date
import json
import re
from time import perf_counter

from starlette.concurrency import run_in_threadpool

import fitcore
from fitcore.check import load_banned


UNDERSTAND = ("00-role", "10-understand", "15-output-understand-web")
WRITE = ("00-role", "20-retrieve", "25-candidates-web", "30-validate", "40-answer", "50-output-web")
EMPTY = {"looks": [], "items": [], "gaps": []}
GAP = "当前库内缺口：没有找到符合这些条件的搭配。"
SENTENCE = re.compile(r"[。！？\n]")
ANSWER = re.compile(r"(?m)^===ANSWER===\r?\n")
FENCE = re.compile(r"^```(?:json)?[ \t]*\r?\n?(.*?)\r?\n?```$", re.S | re.I)


class Prompts:
    def __init__(self, root):
        guide = root / "prompts/guide"
        self.banned = load_banned()
        self.sections = {k: (guide / f"{k}.md").read_text(encoding="utf-8").strip()
                         for k in set(UNDERSTAND + WRITE)}

    def system(self, files):
        text = "\n\n".join(self.sections[k] for k in files)
        return text.replace("{{banned_words}}", "、".join(self.banned)).replace(
            "{{today}}", date.today().isoformat())


class Invalid(Exception):
    """可修复的模型输出错误。已发复述保留，卡片下发后不再补调。"""


def parse_object(raw):
    text = raw.strip()
    if fenced := FENCE.match(text):
        text = fenced.group(1).strip()
    try:
        value = json.loads(text)
    except ValueError:
        raise Invalid("请按约定输出合法 JSON 对象") from None
    if not isinstance(value, dict):
        raise Invalid("需要 JSON 对象")
    return value


def search(raw, catalog):
    plan = parse_object(raw)
    route, notes = plan.get("route"), plan.get("image_notes")
    if not isinstance(notes, str) or route not in ("recommend", "chat"):
        raise Invalid("请检查 route 和 image_notes")
    context = {"route": route, "image_notes": notes}
    if route == "chat":
        if "query" in plan:
            raise Invalid("chat 不应包含 query")
        return context
    q = plan.get("query")
    if not (isinstance(q, dict) and set(q) == {"constraints", "look_query", "item_queries"}
            and isinstance(q["constraints"], dict)
            and isinstance(q.get("look_query"), dict) and isinstance(q.get("item_queries"), list)
            and all(isinstance(row, dict) for row in q["item_queries"])):
        raise Invalid("查询需要 constraints、look_query 对象和 item_queries 数组")
    try:
        result = fitcore.run_match(q, top_looks=6)
    except (ValueError, TypeError, AttributeError, KeyError):
        raise Invalid("查询字段格式错误") from None
    if not result["ok"]:
        raise Invalid("、".join(result["reasons"]))
    result["looks"] = result["looks"][:6]
    cards = [catalog.library["looks"][hit["look"]["ID"]] for hit in result["looks"]]
    return dict(context, query=q, candidates=result, look_cards=cards)


def select(raw, context, catalog, reply):
    block = parse_object(raw)
    keys = ("look_ids", "item_ids", "alt_item_ids", "anchor_item_ids")
    for key in keys:
        ids = block.get(key, [])
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise Invalid(f"{key} 需要字符串数组")
    if "look_ids" not in block or block.get("entity_ids"):
        raise Invalid("需要 look_ids，不能选择其他领域编号")
    if not any(block.get(k) for k in keys):
        return dict(EMPTY, gaps=[GAP])
    if (len(block["look_ids"]) > 3 or len(block.get("item_ids", [])) > 5
            or len(block.get("alt_item_ids", [])) > 2):
        raise Invalid("最多推荐 3 套 Look、5 件单品和 2 件近似替代")
    result = context["candidates"]
    marks = {hit["look"]["ID"]: hit["temp_mark"] for hit in result["looks"]}
    if not set(block["look_ids"]) <= marks.keys():
        raise Invalid("只允许选择 look_cards 中的 Look")
    allowed = {hit["item"]["Item ID"] for group in result["items"] for hit in group["candidates"]}
    # 仅接受编号，校验条件来自理解阶段，购买信息来自回表。
    payload = {k: block.get(k, []) for k in keys}
    payload["constraints"] = context["query"]["constraints"]
    checked = fitcore.run_check(payload, hydrate=True)
    if not checked["ok"]:
        raise Invalid("、".join(checked["reasons"]))
    rows = checked["hydrated"]
    for group in ("items", "anchors", "alts"):
        for item in rows[group]:
            if item["id"] not in allowed and not set(block["look_ids"]).intersection(item["linked_looks"]):
                raise Invalid("只能选择候选或已选 Look 中的单品")
    cards = catalog.cards(rows, marks)
    notes = block.get("styling_notes")
    if isinstance(notes, dict):
        for look in cards["looks"]:
            note = notes.get(look["id"])
            if isinstance(note, str) and len(note.strip()) <= 80:
                text = reply.checked_text(note.strip(), cards, styling=True)
                if text:
                    look["styling_note"] = text
    return cards


async def local(timing, number, fn, *args):
    start = perf_counter()
    ok = False
    try:
        result = await run_in_threadpool(fn, *args)
        ok = True
        return result
    finally:
        timing.tool(number, "match" if fn is search else "check", start, ok)


async def understand(stream, reply, emitted):
    # 分隔符和复述都可能跨片段。复述结束后只收集 JSON。
    pending = ""
    internal = False
    line_start = True
    async for chunk in stream:
        pending += chunk
        if internal:
            continue
        while boundary := SENTENCE.search(pending):
            part, pending = pending[:boundary.end()], pending[boundary.end():]
            if part.strip() == "===QUERY===" and line_start:
                internal = True
                break
            line_start = part.endswith("\n")
            if any(c in part for c in ("===", "{", "}", "```")):
                raise Invalid("复述与查询之间需要独占一行的 ===QUERY===")
            if not emitted and part.strip():
                text = reply.checked_text(part.strip(), EMPTY, recap=True)
                if text:
                    yield "delta", {"text": text}
    if not internal:
        raise Invalid("缺少 ===QUERY=== 分隔行")
    yield "query", pending


def public_text(part, reply, cards, *, strict=False):
    if any(marker in part for marker in ("===QUERY===", "===ANSWER===", "{", "}")):
        if strict:
            raise ValueError("正文中出现内部协议")
        return ""
    return reply.checked_text(part, cards)


async def capture(stream, parts):
    async for chunk in stream:
        parts.append(chunk)
        yield chunk


async def write(stream, context, catalog, reply, timing, number, has_recap=False):
    chat = context["route"] == "chat"
    cards = EMPTY if chat else None
    pending = ""
    wrote = False
    need_sep = has_recap

    def emit(part):
        nonlocal wrote, need_sep
        text = public_text(part, reply, cards, strict=chat and not wrote)
        if not text or (not wrote and not text.strip()):
            return None
        if need_sep:
            text = "\n\n" + text
            need_sep = False
        wrote = True
        return text

    async for chunk in stream:
        pending += chunk
        if cards is None:
            boundary = ANSWER.search(pending)
            if not boundary:
                continue
            yield "status", {"stage": "checking"}
            cards = await local(timing, number, select, pending[:boundary.start()], context, catalog, reply)
            pending = pending[boundary.end():]
            yield "cards", cards
            yield "status", {"stage": "writing"}
        while end := SENTENCE.search(pending):
            part, pending = pending[:end.end()], pending[end.end():]
            if text := emit(part):
                yield "delta", {"text": text}
    if cards is None:
        raise Invalid("缺少 ===ANSWER=== 分隔行")
    if pending.strip():
        if text := emit(pending):
            yield "delta", {"text": text}
    if not wrote:
        raise ValueError("正文为空")
    if chat:
        yield "cards", cards


async def guide(model, prompts, catalog, history, content, reply, timing):
    recap = ""
    message = content if isinstance(content, str) else next(
        (part["text"] for part in content if part["type"] == "text"), "")
    messages = [{"role": "system", "content": prompts.system(UNDERSTAND)}, *history,
                {"role": "user", "content": content}]
    context = None
    # 两阶段共用一次修复。第一阶段重试后必须给第二阶段留一次调用。
    for number in range(1, 4):
        first = context is None
        if first or context["route"] == "chat":
            yield "status", {"stage": "understanding" if first else "writing"}
        raw = []
        query_raw = None
        try:
            async with aclosing(model.stream(messages, understand=first)) as source:
                async with aclosing(timing.model_stream(number, source)) as timed:
                    stream = capture(timed, raw)
                    if first:
                        async for event, data in understand(stream, reply, bool(recap)):
                            if event == "delta":
                                recap += data["text"]
                                yield event, data
                            else:
                                query_raw = data
                                yield "status", {"stage": "matching"}
                                context = await local(timing, number, search, data, catalog)
                    else:
                        async for event in write(stream, context, catalog, reply, timing, number, bool(recap)):
                            yield event
                        return
        except Invalid as exc:
            if number >= (2 if first else 3):
                raise
            previous = query_raw if (first and query_raw is not None) else "".join(raw)
            if previous.strip():
                messages.append({"role": "assistant", "content": previous})
            messages.append({"role": "user", "content": f"上次输出未通过，请修正后重新输出：{exc}"})
            continue
        context.update(user_text=message, recap=recap)
        messages = [{"role": "system", "content": prompts.system(WRITE)}, *history,
                    {"role": "user", "content": json.dumps(context, ensure_ascii=False, separators=(",", ":"))}]
