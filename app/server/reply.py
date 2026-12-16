"""在 SSE 输出和存储之前逐句检查正文。"""
from decimal import Decimal
import re

from fitcore.tables import CURRENCIES, CURRENCY_WORDS


UNITS = {**CURRENCY_WORDS, "块": "CNY", "块钱": "CNY",
         "¥": "CNY", "￥": "CNY", "$": "USD", "€": "EUR", "£": "GBP"}
UNIT = "|".join(map(re.escape, sorted(CURRENCIES | UNITS.keys(), key=len, reverse=True)))
AMOUNT = re.compile(
    rf"(?:(?P<before>{UNIT})\s*)?(?P<number>\d+(?:,\d{{3}})*(?:\.\d+)?)"
    rf"(?:\s*(?P<after>{UNIT}))?", re.I)
BUDGET_BEFORE = re.compile(r"(?:预算|价格上限|预算上限|价位)[为是到在：:约\s*]*$")
LIMIT_BEFORE = re.compile(r"(?:不超过|最多|控制在|你说的|你提的)[\s*]*$")
# 只在数字独立结束或接预算用语时推断金额，避免把「最多 3 套」「你说的 15℃」记成预算。
BARE_LIMIT_END = re.compile(r"^[ \t*]*(?:$|[，。！？、；：,.!?;:）)\n]|左右|的|以内|以下|之内)")
BUDGET_AFTER = re.compile(r"^[\s*]*(?:以内|以下|之内|内(?!搭|层|里)|的?预算|的?上限)")
LINK = re.compile(r"https?://|!\[|\]\(|<img\b|DATA/data/|data:image/", re.I)


def amounts(text):
    """识别前后置币种和「预算 1500」等无单位写法，排除温度、尺码、编号等普通数字。"""
    for match in AMOUNT.finditer(text):
        before, number, after = match.groups()
        left = text[max(0, match.start() - 24):match.start()]
        right = text[match.end():match.end() + 24]
        limit = LIMIT_BEFORE.search(left)
        budget = bool(BUDGET_BEFORE.search(left))
        if before or after:
            budget = budget or bool(limit or BUDGET_AFTER.match(right))
        elif limit and BARE_LIMIT_END.match(right):
            budget = True
        elif not budget and not re.match(r"^\s*(?:以内|的?预算)", right):
            continue
        else:
            budget = True
        unit = (after or before or "CNY").upper()
        currency = UNITS.get(unit, unit)
        yield (Decimal(number.replace(",", "")), currency), budget


class ReplyFilter:
    def __init__(self, question, history_ids, banned):
        self.amounts = {value for value, _ in amounts(question)}
        self.history_ids = history_ids
        self.banned = banned

    def checked_text(self, text, cards, *, recap=False, styling=False):
        # 逐套说明禁止编号和协议标记，允许温度、衣长等穿法细节。
        if styling and re.search(r"(?:#|Look|ITM-)\s*\d+|(?<!\d)0\d{2}(?!\d)|===|[{}]|```", text, re.I):
            return ""
        # 历史编号只供正文对比，不参与本轮工具选款或卡片组装。
        ids = {r["id"] for group in ("looks", "items") for r in cards[group]}
        if not recap:
            ids.update(self.history_ids)
        refs = re.findall(r"(?:#|Look\s*)([0-9]{3,})|(ITM-\d+)", text)
        if any((look or item) not in ids for look, item in refs):
            return "" if recap or styling else "具体款式见下方卡片。"
        if LINK.search(text) or any(word in text for word in self.banned):
            return "" if recap or styling else "详情见下方卡片。"
        # 即使数字相同，用户给的预算也不能用作商品报价。
        if any(styling or not budget or value not in self.amounts for value, budget in amounts(text)):
            return "" if recap or styling else "详情见下方卡片。"
        return text
