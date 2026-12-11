from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.collectors.base import PoliteHttpClient
from src.config import WIKI_DIR

# Stores supporting public Shopify `/products.json`
SHOPIFY_STORES: Dict[str, str] = {
    "graphpaper": "https://graphpaper-tokyo.com",
    "ssstein": "https://ssstein.com",
    "mfpen": "https://mfpen.com",
    "lemaire": "https://www.lemaire.fr",
    "aime_leon_dore": "https://www.aimeleondore.com",
    "drakes": "https://www.drakes.com",
    "j_press": "https://jpress.com",
    "noah": "https://noahny.com",
    "studio_nicholson": "https://www.studionicholson.com",
    "yoke": "https://yoketokyo.com",
    "sunflower": "https://hellosunflower.com",
    "margaret_howell": "https://www.margarethowell.co.uk",
    "aton": "https://aton-tokyo.com",
}

CURRENCY_SYMBOLS: Dict[str, str] = {
    "JPY": "¥",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
    "DKK": "DKK ",
    "SEK": "SEK ",
}

CATEGORY_RULES: List[Tuple[str, Tuple[str, ...]]] = [
    ("外套/大衣", ("coat", "overcoat", "trench", "parka", "jacket", "blouson", "blazer", "anorak", "vest", "outer", "コート", "ジャケット", "ブルゾン", "アウター")),
    ("针织/毛衣", ("knit", "sweater", "cardigan", "pullover", "jumper", "crewneck", "hoodie", "sweatshirt", "ニット", "セーター", "カーディガン")),
    ("衬衫", ("shirt", "overshirt", "polo", "シャツ")),
    ("下装", ("trouser", "pant", "jean", "denim", "short", "skirt", "chino", "slack", "パンツ", "トラウザー", "スカート", "デニム")),
    ("鞋履/包袋", ("shoe", "boot", "loafer", "sneaker", "derby", "sandal", "bag", "tote", "pouch", "backpack", "シューズ", "ブーツ", "バッグ")),
]

IGNORE_ITEM_TOKENS: Tuple[str, ...] = (
    "gift card",
    "sock",
    "keychain",
    "candle",
    "book",
    "magazine",
    "tie ",
    "scarf",
    "beanie",
    "cap",
    "hat",
    "belt",
    "wallet",
    "pin",
)


def classify_product(title: str, ptype: str, tags: List[str]) -> str:
    hay = f"{title} {ptype} {' '.join(tags)}".lower()
    if any(tok in hay for tok in IGNORE_ITEM_TOKENS):
        return ""
    for cat, kws in CATEGORY_RULES:
        if any(kw in hay for kw in kws):
            return cat
    return ""


def detect_store_currency(client: PoliteHttpClient, base_url: str, sample_prices: List[float]) -> str:
    """Detect real active currency returned by Shopify `/products.json`.

    Lesson learned from 2026-12 scrape:
    - Shopify International Markets may convert `/products.json` prices into shopper-region USD
      even on JP/UK/EU domains (e.g., yoke, aton, mfpen, margaret_howell).
    - Meanwhile JPY base stores (graphpaper, ssstein) return prices > 5,000 even when homepage
      JS switches to USD, and Danish stores (sunflower) return DKK (1,500–5,000).
    Checking both median magnitude and homepage currency metadata prevents currency mislabeling.
    """
    median_p = sorted(sample_prices)[len(sample_prices) // 2] if sample_prices else 0.0
    if median_p > 8000:
        return "JPY"

    r, err = client.get(f"{base_url.rstrip('/')}/", check_robots=False)
    if not err and r is not None:
        m = re.search(r'"active"\s*:\s*"([A-Z]{3})"', r.text) or re.search(
            r'"priceCurrency"\s*:\s*"([A-Z]{3})"', r.text
        )
        if m:
            code = m.group(1).upper()
            if code in CURRENCY_SYMBOLS:
                return code

    if median_p > 1200 and ".com" in base_url:
        return "DKK"
    if base_url.endswith(".co.uk"):
        return "GBP"
    if base_url.endswith(".fr"):
        return "EUR"
    return "USD"


def format_amount(val: float, currency: str) -> str:
    n = int(round(val))
    if currency in ("DKK", "SEK"):
        return f"{n:,} {currency}"
    sym = CURRENCY_SYMBOLS.get(currency, f"{currency} ")
    return f"{sym}{n:,}"


def fetch_brand_prices(client: PoliteHttpClient, slug: str, base_url: str) -> Dict[str, Any]:
    api_url = f"{base_url.rstrip('/')}/products.json?limit=250"
    r, err = client.get(api_url, check_robots=False)
    if err or r is None:
        return {"slug": slug, "ok": False, "error": err or "request_failed", "source_url": f"{base_url.rstrip('/')}/collections/all"}
    try:
        payload = r.json()
    except Exception:
        return {"slug": slug, "ok": False, "error": "invalid_json", "source_url": f"{base_url.rstrip('/')}/collections/all"}

    products = payload.get("products") or []
    by_cat: Dict[str, List[float]] = defaultdict(list)
    for prod in products:
        title = str(prod.get("title") or "")
        ptype = str(prod.get("product_type") or "")
        raw_tags = prod.get("tags")
        tags = raw_tags if isinstance(raw_tags, list) else str(raw_tags or "").split(",")
        cat = classify_product(title, ptype, [str(t) for t in tags])
        if not cat:
            continue
        prices: List[float] = []
        for var in prod.get("variants") or []:
            try:
                p = float(var.get("price") or 0)
                if p > 0:
                    prices.append(p)
            except (TypeError, ValueError):
                continue
        if prices:
            by_cat[cat].append(min(prices))

    all_prices = [p for vals in by_cat.values() for p in vals]
    if not all_prices:
        return {"slug": slug, "ok": False, "error": "no_categorized_prices", "source_url": f"{base_url.rstrip('/')}/collections/all"}

    currency = detect_store_currency(client, base_url, all_prices)
    categories: Dict[str, Dict[str, Any]] = {}
    parts: List[str] = []
    for cat, _ in CATEGORY_RULES:
        vals = sorted(by_cat.get(cat) or [])
        if not vals:
            continue
        lo, hi = vals[0], vals[-1]
        lo_s, hi_s = format_amount(lo, currency), format_amount(hi, currency)
        rng = lo_s if lo_s == hi_s else f"{lo_s}–{hi_s}"
        categories[cat] = {"count": len(vals), "min": lo, "max": hi, "range": rng}
        parts.append(f"{cat} {rng}（{len(vals)}款）")

    month_tag = datetime.now().strftime("%Y-%m")
    source_url = f"{base_url.rstrip('/')}/collections/all"
    trait_line = f"- 官网在售商品价格带（{currency}，采样 {len(products)} 款）：{'；'.join(parts)}｜来源：{source_url}（{month_tag} 抓取）"
    return {
        "slug": slug,
        "ok": True,
        "currency": currency,
        "products_fetched": len(products),
        "source_url": source_url,
        "categories": categories,
        "trait_line": trait_line,
    }


def write_price_trait(brand_md: Path, trait_line: str) -> bool:
    if not brand_md.exists():
        return False
    text = brand_md.read_text(encoding="utf-8")
    pat = re.compile(r"(### 价格带\n)(.*?)(\n### 拍摄惯例)", re.DOTALL)
    m = pat.search(text)
    if not m:
        return False
    new_text = text[: m.start()] + m.group(1) + trait_line + "\n" + m.group(3) + text[m.end() :]
    brand_md.write_text(new_text, encoding="utf-8")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch verified official store price ranges and optionally update wiki/brands/{slug}.md.")
    parser.add_argument("--brands", nargs="*", help="Brand slugs to fetch (defaults to all configured Shopify stores)")
    parser.add_argument("--write", action="store_true", help="Write fetched price ranges into wiki/brands/{slug}.md")
    parser.add_argument("--out", type=Path, help="Optional JSON path to save raw price fetch report")
    args = parser.parse_args()

    selected = args.brands or list(SHOPIFY_STORES.keys())
    report: Dict[str, Any] = {}
    with PoliteHttpClient() as client:
        for slug in selected:
            base = SHOPIFY_STORES.get(slug)
            if not base:
                report[slug] = {"slug": slug, "ok": False, "error": "not_configured_shopify_store"}
                continue
            res = fetch_brand_prices(client, slug, base)
            report[slug] = res
            if res.get("ok") and args.write:
                wrote = write_price_trait(WIKI_DIR / "brands" / f"{slug}.md", res["trait_line"])
                res["wiki_updated"] = wrote

    if args.out:
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
