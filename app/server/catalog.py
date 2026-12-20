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
    def __init__(self, build, *, remote_images=False):
        self.library = load_json(build / "library.json")
        self.remote_images = remote_images
        self.entrances = load_json(Path(__file__).with_name("entrances.json"))
        self.front = {}
        # 清单可能保留未获准展示的素材。直接请求图片时也要遵守回表结果。
        ready = set()
        for group, key in (("looks", "look_ids"), ("items", "item_ids")):
            ids = list(self.library[group])
            if not ids:
                continue
            result = fitcore.run_check({key: ids}, hydrate=True)
            if not result["ok"]:
                raise ValueError(f"{group} 校验失败：{result['reasons']}")
            for row in result["hydrated"][group]:
                if row.get("data_ready") and row.get("sha256"):
                    ready.add(row["sha256"][:12])
                if group == "looks":
                    self.front[row["id"]] = row
        for entry in self.entrances:
            lid = entry["look_id"]
            if lid not in self.front:
                raise ValueError(f"入口 Look 无效：{lid}")

        hashes = {}
        for entry in load_json(build / "images.json"):
            digest = entry["sha256"]
            if re.fullmatch("[a-f0-9]{64}", digest) and digest[:12] in ready:
                hashes.setdefault(digest[:12], set()).add(digest)
        self.hashes = {prefix: next(iter(matches)) for prefix, matches in hashes.items()
                       if len(matches) == 1}

    def image(self, row):
        if not row.get("data_ready"):
            return None
        if not self.remote_images and not row.get("image_exists"):
            return None
        prefix = row.get("sha256", "")
        digest = self.hashes.get(prefix[:12])
        if not digest or not digest.startswith(prefix):
            return None
        image = {f"w{size}": local_url(size, digest) for size in WIDTHS}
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
