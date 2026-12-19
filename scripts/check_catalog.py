"""本机离线试算。只输出汇总；不会联网、写库、生成 ITM 编号或确认授权。"""

from collections import Counter, defaultdict
from datetime import date
import argparse
import csv
import re
from decimal import Decimal
from pathlib import Path
from urllib.parse import unquote, urlsplit

fields = "merchant market merchant_product_id brand style_code color category product_name product_url affiliate_url price_amount price_currency availability checked_on image_url rights_ref display_ok ai_ok link_ok image_ok ship_to_cn shipping_ref price_market evidence".split()


def problems(r, as_of=None):
    reasons = []
    if r["checked_on"] != (as_of or date.today()).isoformat():
        reasons.append("非核验当日报价")
    if r["evidence"] != "merchant_feed":
        reasons.append("缺商户供数凭据")
    if r["ship_to_cn"] != "yes" or not r["shipping_ref"]:
        reasons.append("单品直邮待核")
    if r["price_market"] != "CN":
        reasons.append("非中国区报价")
    if not all(
        r[k]
        for k in "merchant market merchant_product_id brand style_code color product_name checked_on".split()
    ):
        reasons.append("缺款色、地区、日期或商品标识")
    if r["category"] not in {"外套", "内搭", "下装", "鞋履", "包袋配饰"}:
        reasons.append("品类待映射")
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", r["price_amount"]) or not re.search(
        "[1-9]", r["price_amount"]
    ):
        reasons.append("缺有效正价")
    if r["price_currency"] not in {"CNY", "JPY", "USD", "EUR", "GBP"}:
        reasons.append("缺币种或现有卡片不支持")
    try:
        u = urlsplit(r["product_url"])
        if u.username is not None or any(c.isspace() for c in r["product_url"]):
            reasons.append("异常地址")
        if (u.hostname or "").rstrip(".") == "brandavenue.rakuten.co.jp":
            reasons.append("乐天时尚不直邮")
        path = unquote(u.path).strip("/").lower().split("/")
        if (
            u.scheme not in ("http", "https")
            or not u.hostname
            or not u.path.strip("/")
            or any(
                part in path
                for part in (
                    "blog",
                    "blogs",
                    "pages",
                    "lookbook",
                    "lookbooks",
                    "designers",
                    "search",
                    "category",
                    "categories",
                )
            )
            or ("collections" in path and "products" not in path)
        ):
            reasons.append("来源页或缺商品页")
    except ValueError:
        reasons.append("链接格式有误")
    if r["availability"] != "in_stock":
        reasons.append("库存待核或无货")
    if not r["rights_ref"] or any(
        r[k] != "yes" for k in ("display_ok", "ai_ok", "link_ok")
    ):
        reasons.append("授权待核")
    if r["image_url"] and r["image_ok"] != "yes":
        reasons.append("图片授权待核")
    return reasons


def check(rows, as_of=None):
    as_of = as_of or date.today()
    rejects = Counter()
    candidates = defaultdict(set)
    total = accepted = 0
    for raw in rows:
        total += 1
        if None in raw or any(v is None for v in raw.values()):
            raise ValueError(f"数据行 {total} 的列数不匹配")
        r = {k: (raw.get(k) or "").strip() for k in fields}
        reasons = problems(r, as_of)
        if reasons:
            rejects.update(reasons)
            continue
        accepted += 1
        key = tuple(r[k].casefold() for k in ("brand", "style_code", "color"))
        candidates[key].add(
            (
                r["merchant"],
                r["market"],
                Decimal(r["price_amount"]),
                r["price_currency"],
            )
        )
    print(
        f"共 {total} 行，初筛通过 {accepted} 行，合并同款同色后 {len(candidates)} 个候选，均须人工复核。"
    )
    for k, n in rejects.most_common():
        print(f"{k}　{n} 行")
    print("多报价款色", sum(len(v) > 1 for v in candidates.values()))
    return total, accepted, len(candidates)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path, help="已按模板整理的 CSV")
    args = parser.parse_args()
    try:
        with args.catalog.open(encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f, strict=True)
            header = reader.fieldnames or []
            if len(header) != len(set(header)):
                parser.error("列名重复")
            missing = set(fields) - set(header)
            if missing:
                parser.error("缺少列 " + ", ".join(sorted(missing)))
            check(reader)
    except (OSError, UnicodeError, csv.Error, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
