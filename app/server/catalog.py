"""从编译库读取正文，用通过校验的回表行生成展示数据。"""
import json
from pathlib import Path
import re

import fitcore
from .images import WIDTHS


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def local_url(width, digest):
    return f"/api/images/{width}/{digest}.webp"


class Catalog:
    def __init__(self, build, image_url=local_url):
        self.library = load_json(build / "library.json")
        self.image_url = image_url
        self.hashes = {}
        for entry in load_json(build / "images.json"):
            digest = entry["sha256"]
            if re.fullmatch("[a-f0-9]{64}", digest):
                self.hashes.setdefault(digest[:12], set()).add(digest)
        self.entrances = load_json(Path(__file__).with_name("entrances.json"))
        self.front = {}
        for entry in self.entrances:
            lid = entry["look_id"]
            result = fitcore.run_check({"look_ids": [lid]}, hydrate=True)
            if lid not in self.library["looks"] or not result["ok"]:
                raise ValueError(f"入口 Look 无效：{lid}")
            self.front[lid] = result["hydrated"]["looks"][0]

    def image(self, row):
        if not row.get("data_ready"):
            return None
        # 镜像没有原图。远端两档图由发布前的清单同步保证。
        if self.image_url is local_url and not row.get("image_exists"):
            return None
        prefix = row.get("sha256", "")
        matches = self.hashes.get(prefix[:12], set())
        if len(matches) != 1:
            return None
        digest = next(iter(matches))
        if not digest.startswith(prefix):
            return None
        image = {f"w{size}": self.image_url(size, digest) for size in WIDTHS}
        image["alt"] = row.get("display_hint") or f"#{row['id']} 原图"
        if row.get("fallback_look_id"):
            image["from_look"] = row["fallback_look_id"]
        return image

    def home(self):
        return [{**e, "image": self.image(self.front[e["look_id"]])} for e in self.entrances]

    def item(self, row, role):
        price, currency = row["price_amount"], row["price_currency"]
        if isinstance(price, float) and price.is_integer():
            price = int(price)
        price = None if price in (None, "") else str(price)
        url = row["product_url"] if row["link_ready"] else None
        kind = row["link_kind"]
        label = "商品页" if kind == "product" else "品牌页（同款待找）"
        return {
            "id": row["id"], "role": role, "category": row["category"],
            "name": row.get("product_name") or row["description"], "brand": row["brand"],
            "price_amount": price, "price_currency": currency,
            "price_label": f"{price} {currency}".strip() if price else "价格待补",
            "product_url": url, "link_kind": kind, "link_label": label if url else "链接待补",
            "image": self.image(row),
        }

    def cards(self, hydrated, marks):
        groups = (("items", "item"), ("alts", "alt"), ("anchors", "anchor"))
        items = [self.item(row, role) for key, role in groups for row in hydrated[key]]
        looks = []
        for row in hydrated["looks"]:
            lid = row["id"]
            looks.append({
                "id": lid, "title": self.library["looks"][lid]["title"],
                "image": self.image(row), "source_page_url": row["source_page_url"],
                "temp_mark": marks.get(lid, "–"),
                "item_ids": [item["id"] for key, _ in groups for item in hydrated[key]
                             if lid in item["linked_looks"]],
            })
        gaps = ["当前单品库缺口：没有符合指定色系的单品，列出的是近似色。"] if hydrated["alts"] else []
        return {"looks": looks, "items": items, "gaps": gaps}
