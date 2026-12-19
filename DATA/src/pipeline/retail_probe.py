"""Probe overseas retail sites for crawlability before any acquisition (FitMVP Issue #36).

For each site the probe sends a handful of polite requests with the DATA bot user agent:
robots.txt, the home page, the sitemap index, up to a few child sitemaps, and up to three
product pages. It records objective facts only:

- robots.txt: reachable, sitemaps listed, whether sampled product URLs are allowed, crawl-delay
- bot protection: HTTP status, challenge markers in the body, vendor fingerprints in headers
- product pages: whether price, currency, title and image are present in the static HTML and
  which extraction path found them (JSON-LD Product, Open Graph meta, microdata)
- brand overlap: which DATA library brands appear in same-site URLs or a sampled page's brand field.
  Names that are also ordinary words (yoke, sunflower...) count only as a whole URL segment; their
  other hits are kept separately as unconfirmed

It never bypasses robots.txt, WAF challenges, CAPTCHAs or logins, and never downloads images.
Sites whose terms forbid automated access are skipped, even when named with --sites. A good score is
not permission to collect: retail product data comes from affiliate feeds or written authorisation.
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import zlib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

from src.collectors.base import PoliteHttpClient, looks_like_waf_challenge
from src.config import BRAND_SPECS, DATA_DIR, USER_AGENT

RETAIL_PROBE_PATH = DATA_DIR / "retail_probe.json"
MAX_BODY_BYTES = 6 * 1024 * 1024
MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_CHILD_SITEMAPS = 4
MAX_PRODUCT_SAMPLES = 3


@dataclass(frozen=True)
class RetailSite:
    slug: str
    name: str
    category: str
    base_url: str
    sitemap_hint: str = ""  # substring of the child sitemap that lists product pages, when names are not obvious
    automation_prohibited: bool = False  # terms of service forbid automated access (read 2026-12-19)


RETAIL_SITES: Tuple[RetailSite, ...] = (
    # 综合奢侈品与设计师平台
    RetailSite("ssense", "SSENSE", "platform", "https://www.ssense.com/en-us", automation_prohibited=True),
    RetailSite("mytheresa", "Mytheresa", "platform", "https://www.mytheresa.com/us/en", "US_en_Part"),
    RetailSite("net_a_porter", "Net-a-Porter", "platform", "https://www.net-a-porter.com/en-us/"),
    RetailSite("mr_porter", "Mr Porter", "platform", "https://www.mrporter.com/en-us/"),
    RetailSite("luisaviaroma", "LuisaViaRoma", "platform", "https://www.luisaviaroma.com/en-us/"),
    RetailSite("cettire", "Cettire", "platform", "https://www.cettire.com/"),
    RetailSite("fwrd", "FWRD", "platform", "https://www.fwrd.com/"),
    RetailSite("moda_operandi", "Moda Operandi", "platform", "https://www.modaoperandi.com/"),
    RetailSite("24s", "24S", "platform", "https://www.24s.com/en-us/"),
    RetailSite("hbx", "HBX", "platform", "https://hbx.com/", automation_prohibited=True),
    # 用户 2026-12-19 追加，不在设计稿第五节的 29 个站里
    RetailSite("farfetch", "Farfetch", "platform", "https://www.farfetch.com/"),
    # 知名买手店
    RetailSite("end_clothing", "END. Clothing", "boutique", "https://www.endclothing.com/us"),
    RetailSite("antonioli", "Antonioli", "boutique", "https://www.antonioli.eu/en/US"),
    RetailSite("thedoublef", "TheDoubleF", "boutique", "https://www.thedoublef.com/us_en/"),
    RetailSite("ln_cc", "LN-CC", "boutique", "https://www.ln-cc.com/en/"),
    RetailSite("slam_jam", "Slam Jam", "boutique", "https://www.slamjam.com/"),
    RetailSite(
        "dover_street_market",
        "Dover Street Market",
        "boutique",
        "https://shop.doverstreetmarket.com/",
        automation_prohibited=True,
    ),
    RetailSite("lane_crawford", "Lane Crawford", "boutique", "https://www.lanecrawford.com/"),
    # 海外高端百货
    RetailSite("selfridges", "Selfridges", "department", "https://www.selfridges.com/US/en/"),
    RetailSite("harrods", "Harrods", "department", "https://www.harrods.com/en-us/"),
    RetailSite("saks", "Saks Fifth Avenue", "department", "https://www.saksfifthavenue.com/"),
    RetailSite("neiman_marcus", "Neiman Marcus", "department", "https://www.neimanmarcus.com/"),
    RetailSite("nordstrom", "Nordstrom", "department", "https://www.nordstrom.com/"),
    RetailSite("bergdorf_goodman", "Bergdorf Goodman", "department", "https://www.bergdorfgoodman.com/"),
    RetailSite("bloomingdales", "Bloomingdale's", "department", "https://www.bloomingdales.com/"),
    # 折扣与轻奢平台
    RetailSite("yoox", "YOOX", "off_price", "https://www.yoox.com/us/"),
    RetailSite("the_outnet", "The Outnet", "off_price", "https://www.theoutnet.com/en-us/"),
    RetailSite("shopbop", "Shopbop", "off_price", "https://www.shopbop.com/", "shopbop.com/sitemap.xml.gz"),
    RetailSite("gilt", "Gilt", "off_price", "https://www.gilt.com/"),
    RetailSite("saks_off_5th", "Saks OFF 5TH", "off_price", "https://www.saksoff5th.com/"),
)

# Header / cookie fingerprints of commercial bot-management products (objective presence only).
_VENDOR_FINGERPRINTS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("cloudflare", ("cf-ray", "__cf_bm", "cf_clearance", "server: cloudflare")),
    ("akamai", ("akamaighost", "_abck", "bm_sz", "ak_bmsc", "x-akamai")),
    ("datadome", ("x-datadome", "datadome=")),
    ("perimeterx", ("_pxhd", "_pxvid", "x-px")),
    ("incapsula", ("incap_ses", "visid_incap", "x-iinfo")),
    ("kasada", ("x-kpsdk",)),
    ("forter", ("forter",)),
)

# Path shapes of single-product pages seen across the probed sites (Shopify /products/<slug>, SFCC .html,
# /p/<designer>/<slug>/<id>, Nordstrom /s/<slug>/<id>, Shopbop /vp/, Lane Crawford product.lc).
_PRODUCT_PATH_RE = re.compile(
    r"(/product/[^/]+"
    r"|^/(?:men|women)/brands/[^/]+/[^/]+$"
    r"|-p\d{6,}$"
    r"|^/(?:[a-z]{2}(?:-[a-z]{2})?/)?products/[^/]+/?$"
    r"|/p/[^/]+/[^/]+/\d+"
    r"|^/s/[^/]+/\d+"
    r"|/vp/v=1/"
    r"|/pdp/"
    r"|product\.lc$"
    r"|-item-\d+\.aspx$"
    r"|/[a-z0-9-]*\d[a-z0-9-]*\.html?$)"
)
_NON_PRODUCT_PATH_MARKERS = ("/ci/", "/br/", "/category", "/sale", "/designers/", "/editorial", "/help")
_PRODUCT_SITEMAP_HINTS = ("product", "pdp", "item", "sku")
_NON_PRODUCT_SITEMAP_HINTS = ("filter", "navigation", "categor", "cat_level", "bio", "image", "static", "store")
_BRAND_SITEMAP_HINTS = ("designer", "brand", "collection")  # Shopify keeps brand pages in collections


# ---------------------------------------------------------------------------
# Pure parsing helpers (unit-tested offline)
# ---------------------------------------------------------------------------


def maybe_gunzip(raw: bytes) -> bytes:
    if raw[:2] == b"\x1f\x8b":
        # decompressobj keeps what a truncated stream holds, where gzip.decompress raises EOFError
        try:
            return zlib.decompressobj(wbits=31).decompress(raw, MAX_DECOMPRESSED_BYTES)
        except zlib.error:
            return b""
    return raw


def parse_robots(text: str) -> Dict[str, Any]:
    """Return sitemaps, crawl-delay and whether '*' and our bot are wholly disallowed."""
    rp = RobotFileParser()
    rp.parse(text.splitlines())
    sitemaps = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.lower().startswith("sitemap:")]
    delay = rp.crawl_delay(USER_AGENT) or rp.crawl_delay("*")
    return {
        "sitemaps": sitemaps,
        "crawl_delay": float(delay) if delay is not None else None,
        "root_allowed_for_star": rp.can_fetch("*", "/"),
        "root_allowed_for_bot": rp.can_fetch(USER_AGENT, "/"),
        "parser": rp,
    }


def detect_bot_vendors(headers: Dict[str, str], body_sample: str = "") -> List[str]:
    blob = "\n".join(f"{k.lower()}: {v.lower()}" for k, v in headers.items()) + "\n" + body_sample[:4000].lower()
    found = [vendor for vendor, marks in _VENDOR_FINGERPRINTS if any(m in blob for m in marks)]
    return found


def extract_sitemap_locs(xml_text: str) -> List[str]:
    """Return <loc> URLs with XML entities decoded (Shopify writes ``?from=1&amp;to=2``)."""
    out: List[str] = []
    for cdata, plain in re.findall(r"<loc>\s*(?:<!\[CDATA\[(.*?)\]\]>|(.*?))\s*</loc>", xml_text, flags=re.S):
        out.append(cdata.strip() if cdata else html_lib.unescape(plain.strip()))
    return out


def is_sitemap_index(xml_text: str) -> bool:
    return "<sitemapindex" in xml_text[:2000].lower()


def rank_child_sitemaps(locs: Sequence[str], hint: str = "") -> List[str]:
    """Order child sitemaps: one product sitemap, one brand sitemap (for overlap), other product ones, rest."""
    product: List[str] = []
    brand: List[str] = []
    rest: List[str] = []
    for u in locs:
        low = u.lower()
        if hint and hint.lower() in low:
            product.append(u)
        elif any(h in low for h in _BRAND_SITEMAP_HINTS) and "filter" not in low:
            brand.append(u)
        elif any(h in low for h in _PRODUCT_SITEMAP_HINTS) and not any(h in low for h in _NON_PRODUCT_SITEMAP_HINTS):
            product.append(u)
        else:
            rest.append(u)
    if hint:
        product.sort(key=lambda u: hint.lower() not in u.lower())
    return product[:1] + brand[:1] + product[1:] + brand[1:] + rest


def _bare_host(netloc: str) -> str:
    return netloc.lower().split(":")[0].removeprefix("www.")


def is_product_path(path: str) -> bool:
    low = path.lower()
    if any(m in low for m in _NON_PRODUCT_PATH_MARKERS):
        return False
    return bool(_PRODUCT_PATH_RE.search(low))


def pick_product_urls(urls: Iterable[str], base_host: str, limit: int = MAX_PRODUCT_SAMPLES) -> List[str]:
    picked: List[str] = []
    want = _bare_host(base_host)
    for u in urls:
        p = urlparse(u)
        if not p.netloc or _bare_host(p.netloc) != want:
            continue
        if is_product_path(p.path):
            u = u.split("#", 1)[0]
            if u not in picked:
                picked.append(u)
        if len(picked) >= limit * 20:
            break
    # spread samples across the list so we do not hit three variants of one product
    if len(picked) <= limit:
        return picked
    step = len(picked) // limit
    return [picked[i * step] for i in range(limit)]


# Retailer spellings of a library brand that the config name does not yield.
_EXTRA_BRAND_SEGMENTS: Dict[str, Tuple[str, ...]] = {
    "ralph_lauren": ("polo-ralph-lauren", "ralph-lauren-purple", "ralph-lauren-purple-label"),
    "noah": ("noah-ny",),
    "drakes": ("drake-s",),
}


# Brand names that are also garment terms, motifs, first names or other makers' product names
# ("gathered-yoke", "sunflower-print", "noah-jacket-nili-lotan", "aton-g2-car-seat").
AMBIGUOUS_BRANDS = frozenset({"yoke", "sunflower", "noah", "aton", "drakes"})


def brand_aliases(name: str, slug: str) -> List[str]:
    base = {slug.replace("_", "-"), slug.replace("_", "")}
    simple = re.sub(r"[^a-z0-9 ]", "", name.lower().replace("é", "e"))
    base.add(simple.replace(" ", "-"))
    base.add(simple.replace(" ", ""))
    base.update(_EXTRA_BRAND_SEGMENTS.get(slug, ()))
    return sorted(a for a in base if len(a) >= 4)


def library_brands() -> List[Tuple[str, str, List[str]]]:
    return [(s.slug, s.name, brand_aliases(s.name, s.slug)) for s in BRAND_SPECS]


def match_brands(text: str, brands: Sequence[Tuple[str, str, List[str]]]) -> List[str]:
    low = text.lower()
    hits = []
    for slug, _name, aliases in brands:
        if any(re.search(rf"(?<![a-z0-9]){re.escape(a)}(?![a-z0-9])", low) for a in aliases):
            hits.append(slug)
    return hits


def _normalise_segment(segment: str) -> str:
    seg = re.sub(r"\.(?:html?|aspx)$", "", segment.lower())
    seg = re.sub(r"--\d+$", "", seg)  # Nordstrom /brands/noah--12345
    return seg.removeprefix("designer-")  # Farfetch /men/designer-mfpen/


def match_brand_urls(urls: Iterable[str], brands: Sequence[Tuple[str, str, List[str]]]) -> List[str]:
    """Brands that own a whole path segment. The last segment of a product URL is the product's name, so skip it."""
    segments: set[str] = set()
    for u in urls:
        path = urlparse(u).path
        parts = [x for x in path.split("/") if x]
        if is_product_path(path):
            parts = parts[:-1]
        segments.update(_normalise_segment(x) for x in parts)
    return [slug for slug, _name, aliases in brands if segments.intersection(aliases)]


def split_brand_hits(segment_hits: Iterable[str], loose_hits: Iterable[str]) -> Tuple[List[str], List[str]]:
    """(confirmed, unconfirmed): a loose whole-word hit is enough unless the brand name is an ordinary word."""
    loose = set(loose_hits)
    confirmed = set(segment_hits) | (loose - AMBIGUOUS_BRANDS)
    return sorted(confirmed), sorted(loose - confirmed)


def match_brand_name(value: Any, brands: Sequence[Tuple[str, str, List[str]]]) -> List[str]:
    """Match a page's structured brand field ("Our Legacy") as a whole name, not as a substring."""
    simple = re.sub(r"[^a-z0-9 ]", "", str(value or "").lower().replace("é", "e")).strip().replace(" ", "-")
    return [slug for slug, _name, aliases in brands if simple in aliases]


def _walk_jsonld(node: Any) -> Iterable[Dict[str, Any]]:
    if isinstance(node, list):
        for x in node:
            yield from _walk_jsonld(x)
    elif isinstance(node, dict):
        yield node
        for k in ("@graph", "itemListElement", "mainEntity"):
            if k in node:
                yield from _walk_jsonld(node[k])


def _is_product(node: Dict[str, Any]) -> bool:
    t = node.get("@type")
    types = t if isinstance(t, list) else [t]
    return any(str(x).lower() in ("product", "productgroup") for x in types)


def _first_offer(offers: Any) -> Dict[str, Any]:
    if isinstance(offers, list):
        offers = offers[0] if offers else {}
    if isinstance(offers, dict) and "offers" in offers and not offers.get("price"):
        return _first_offer(offers["offers"])
    return offers if isinstance(offers, dict) else {}


def extract_product_facts(html: str) -> Dict[str, Any]:
    """Find title/brand/price/currency/image in static HTML; report which path found the price."""
    soup = BeautifulSoup(html, "lxml")
    facts: Dict[str, Any] = {
        "jsonld_product": False,
        "price": None,
        "currency": None,
        "price_source": None,
        "title": None,
        "brand": None,
        "image": None,
        "has_next_data": bool(soup.find("script", id="__NEXT_DATA__")),
    }
    for tag in soup.find_all("script", type=lambda v: v and "ld+json" in v.lower()):
        try:
            data = json.loads(tag.string or tag.get_text() or "")
        except (ValueError, TypeError):
            continue
        for node in _walk_jsonld(data):
            if not _is_product(node):
                continue
            facts["jsonld_product"] = True
            facts["title"] = facts["title"] or node.get("name")
            brand = node.get("brand")
            if isinstance(brand, dict):
                brand = brand.get("name")
            if isinstance(brand, list) and brand:
                brand = brand[0].get("name") if isinstance(brand[0], dict) else brand[0]
            facts["brand"] = facts["brand"] or brand
            img = node.get("image")
            if isinstance(img, list) and img:
                img = img[0]
            if isinstance(img, dict):
                img = img.get("url") or img.get("contentUrl")
            facts["image"] = facts["image"] or img
            offer = _first_offer(node.get("offers") or node.get("hasVariant") or {})
            price = offer.get("price") or offer.get("lowPrice")
            if price not in (None, "") and facts["price"] is None:
                facts["price"] = str(price)
                facts["currency"] = offer.get("priceCurrency")
                facts["price_source"] = "jsonld"

    def meta(*names: str) -> Optional[str]:
        for n in names:
            m = soup.find("meta", attrs={"property": n}) or soup.find("meta", attrs={"name": n})
            if m and m.get("content"):
                return str(m["content"]).strip()
        return None

    if facts["price"] is None:
        amount = meta("product:price:amount", "og:price:amount")
        if amount:
            facts["price"] = amount
            facts["currency"] = meta("product:price:currency", "og:price:currency")
            facts["price_source"] = "meta"
    if facts["price"] is None:
        el = soup.find(attrs={"itemprop": "price"})
        if el is not None:
            val = el.get("content") or el.get_text(strip=True)
            if val:
                facts["price"] = str(val)
                cur = soup.find(attrs={"itemprop": "priceCurrency"})
                facts["currency"] = cur.get("content") if cur is not None else None
                facts["price_source"] = "microdata"
    facts["title"] = facts["title"] or meta("og:title")
    facts["image"] = facts["image"] or meta("og:image")
    return facts


# ---------------------------------------------------------------------------
# Network probe
# ---------------------------------------------------------------------------


def _fetch(client: PoliteHttpClient, url: str, *, check_robots: bool = True) -> Dict[str, Any]:
    """GET with throttle and robots check, streaming up to MAX_BODY_BYTES; never retries a block."""
    out: Dict[str, Any] = {"url": url, "status": None, "error": None, "headers": {}, "body": b"", "truncated": False}
    if check_robots and not client.is_allowed(url):
        out["error"] = "disallowed_by_robots_txt"
        return out
    try:
        client._throttle(url)
        with client._client.stream("GET", url) as resp:
            out["status"] = resp.status_code
            out["final_url"] = str(resp.url)
            out["headers"] = {k: v for k, v in resp.headers.items()}
            chunks: List[bytes] = []
            size = 0
            for chunk in resp.iter_bytes():
                chunks.append(chunk)
                size += len(chunk)
                if size >= MAX_BODY_BYTES:
                    out["truncated"] = True
                    break
            out["body"] = b"".join(chunks)
    except Exception as exc:  # network errors are facts to record, not to retry around
        out["error"] = f"error:{type(exc).__name__}"
    return out


def _text(fetched: Dict[str, Any]) -> str:
    return maybe_gunzip(fetched["body"]).decode("utf-8", errors="replace")


def _blocked(fetched: Dict[str, Any]) -> Optional[str]:
    if fetched["error"]:
        return fetched["error"]
    status = fetched["status"]
    if status in (401, 403, 406, 429, 451) or (status and status >= 500):
        return f"http_{status}"
    if status == 200 and looks_like_waf_challenge(_text(fetched)[:4000]):
        return "waf_challenge"
    if status != 200:
        return f"http_{status}"
    return None


def probe_site(client: PoliteHttpClient, site: RetailSite, brands: Sequence[Tuple[str, str, List[str]]]) -> Dict[str, Any]:
    parsed = urlparse(site.base_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    host = parsed.netloc
    res: Dict[str, Any] = {
        "slug": site.slug,
        "name": site.name,
        "category": site.category,
        "base_url": site.base_url,
        "probed_on": date.today().isoformat(),
        "robots": {"status": None},
        "home": {},
        "sitemap": {"fetched": [], "product_urls_found": 0},
        "products": [],
        "bot_vendors": [],
        "library_brands_seen": [],
        "requests": 0,
    }
    vendors: set[str] = set()

    # 1. robots.txt
    rob = _fetch(client, f"{origin}/robots.txt", check_robots=False)
    res["requests"] += 1
    res["robots"]["status"] = rob["status"] if not rob["error"] else rob["error"]
    robots_info: Optional[Dict[str, Any]] = None
    if rob["status"] == 200 and "<html" not in _text(rob)[:300].lower():
        robots_info = parse_robots(_text(rob))
        res["robots"].update({k: v for k, v in robots_info.items() if k != "parser"})
    vendors.update(detect_bot_vendors(rob["headers"]))

    # 2. home page
    home = _fetch(client, site.base_url)
    res["requests"] += 1
    home_text = _text(home) if home["body"] else ""
    res["home"] = {"status": home["status"], "blocked": _blocked(home), "bytes": len(home["body"])}
    vendors.update(detect_bot_vendors(home["headers"], home_text))
    final = urlparse(home.get("final_url") or site.base_url)
    if final.netloc and final.netloc != parsed.netloc:
        origin = f"{final.scheme}://{final.netloc}"
        host = final.netloc
        res["home"]["final_host"] = host
        rob2 = _fetch(client, f"{origin}/robots.txt", check_robots=False)
        res["requests"] += 1
        res["robots"] = {"status": rob2["status"] if not rob2["error"] else rob2["error"], "host": host}
        if rob2["status"] == 200 and "<html" not in _text(rob2)[:300].lower():
            robots_info = parse_robots(_text(rob2))
            res["robots"].update({k: v for k, v in robots_info.items() if k != "parser"})

    # 3. sitemaps: index -> ranked children, collecting product URLs and brand evidence
    sitemap_urls = list((robots_info or {}).get("sitemaps") or []) or [f"{origin}/sitemap.xml"]
    queue: List[str] = sitemap_urls[:2]
    product_urls: List[str] = []
    home_links: List[str] = []
    if home_text and not res["home"]["blocked"]:
        home_url = home.get("final_url") or site.base_url
        soup = BeautifulSoup(home_text, "lxml")
        home_links = [urljoin(home_url, a["href"]) for a in soup.find_all("a", href=True)]
    own_links = [u for u in home_links if _bare_host(urlparse(u).netloc) == _bare_host(host)]
    brand_hits: set[str] = set(match_brand_urls(own_links, brands))
    loose_hits: set[str] = set(match_brands("\n".join(own_links), brands))
    fetched_count = 0
    while queue and fetched_count < 1 + MAX_CHILD_SITEMAPS:
        sm_url = queue.pop(0)
        sm = _fetch(client, sm_url)
        res["requests"] += 1
        fetched_count += 1
        blocked = _blocked(sm)
        entry = {"url": sm_url, "status": sm["status"], "blocked": blocked, "truncated": sm["truncated"]}
        res["sitemap"]["fetched"].append(entry)
        if blocked:
            continue
        text = _text(sm)
        locs = extract_sitemap_locs(text)
        entry["locs"] = len(locs)
        brand_hits.update(match_brand_urls(locs, brands))
        loose_hits.update(match_brands("\n".join(locs), brands))
        if is_sitemap_index(text):
            children = [c for c in rank_child_sitemaps(locs, site.sitemap_hint) if c not in queue]
            queue = children + queue
        else:
            product_urls.extend(pick_product_urls(locs, host, limit=MAX_PRODUCT_SAMPLES * 5))
        if len(product_urls) >= MAX_PRODUCT_SAMPLES * 5 and len(brand_hits) and fetched_count >= 3:
            break
    res["sitemap"]["product_urls_found"] = len(product_urls)

    # 4. product pages
    samples = pick_product_urls(product_urls, host, limit=MAX_PRODUCT_SAMPLES)
    if not samples and home_links:
        samples = pick_product_urls(home_links, host, limit=MAX_PRODUCT_SAMPLES)
        res["sitemap"]["product_sample_source"] = "home_links"
    for url in samples:
        allowed = client.is_allowed(url)
        rec: Dict[str, Any] = {"url": url, "robots_allowed": allowed}
        if not allowed:
            rec["blocked"] = "disallowed_by_robots_txt"
            res["products"].append(rec)
            continue
        pg = _fetch(client, url, check_robots=False)
        res["requests"] += 1
        rec["status"] = pg["status"]
        rec["blocked"] = _blocked(pg)
        body = _text(pg) if pg["body"] else ""
        vendors.update(detect_bot_vendors(pg["headers"], body))
        if not rec["blocked"]:
            facts = extract_product_facts(body)
            rec.update({k: facts[k] for k in ("jsonld_product", "price", "currency", "price_source", "brand", "has_next_data")})
            rec["title"] = (facts["title"] or "")[:90]
            rec["has_image"] = bool(facts["image"])
            brand_hits.update(match_brand_name(facts["brand"], brands))
        res["products"].append(rec)

    res["library_brands_seen"], res["library_brands_unconfirmed"] = split_brand_hits(brand_hits, loose_hits)
    res["bot_vendors"] = sorted(vendors)
    res["summary"] = summarize(res)
    return res


def summarize(res: Dict[str, Any]) -> Dict[str, Any]:
    """Objective rollup + a 0–5 crawlability score used only for ranking."""
    products = res["products"]
    fetched_ok = [p for p in products if not p.get("blocked")]
    priced = [p for p in fetched_ok if p.get("price")]
    sources = {p.get("price_source") for p in priced}
    robots_ok = res["robots"].get("status") == 200 and res["robots"].get("root_allowed_for_bot") is not False and all(
        p.get("robots_allowed", True) for p in products
    )
    home_ok = not res["home"].get("blocked")
    s = {
        "robots_reachable": res["robots"].get("status") == 200,
        "robots_allow_products": bool(products) and robots_ok,
        "home_ok": home_ok,
        "product_pages_sampled": len(products),
        "product_pages_ok": len(fetched_ok),
        "price_in_html": f"{len(priced)}/{len(products)}" if products else "0/0",
        "price_sources": sorted(x for x in sources if x),
        "structure_stable": bool(priced) and len(priced) == len(products) and len(sources) == 1,
        "library_brand_hits": len(res["library_brands_seen"]),
    }
    score = 0
    score += 1 if s["robots_allow_products"] else 0
    score += 1 if home_ok else 0
    score += 1 if fetched_ok else 0
    score += 1 if priced else 0
    score += 1 if s["structure_stable"] else 0
    s["crawlability_score"] = score
    return s


def _save(results: Dict[str, Dict[str, Any]], out_path: Path) -> List[Dict[str, Any]]:
    order = {s.slug: i for i, s in enumerate(RETAIL_SITES)}
    rows = sorted(results.values(), key=lambda r: order.get(r["slug"], 999))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    return rows


def select_sites(slugs: Optional[Sequence[str]] = None) -> Tuple[List[RetailSite], List[RetailSite]]:
    """(to probe, skipped because their terms forbid automated access)."""
    wanted = [s for s in RETAIL_SITES if not slugs or s.slug in slugs]
    return [s for s in wanted if not s.automation_prohibited], [s for s in wanted if s.automation_prohibited]


def run(slugs: Optional[Sequence[str]] = None, *, out_path: Path = RETAIL_PROBE_PATH, interval: float = 2.0) -> List[Dict[str, Any]]:
    sites, skipped = select_sites(slugs)
    for site in skipped:
        print(f"[skip] {site.name}: terms of service forbid automated access", flush=True)
    brands = library_brands()
    existing: Dict[str, Dict[str, Any]] = {}
    if out_path.exists():
        existing = {r["slug"]: r for r in json.loads(out_path.read_text(encoding="utf-8"))}
    rows = list(existing.values())
    with PoliteHttpClient(min_interval=interval, timeout=20.0, max_retries=0) as client:
        for site in sites:
            r = probe_site(client, site, brands)
            existing[site.slug] = r
            rows = _save(existing, out_path)  # after every site, so a crash keeps finished probes
            s = r["summary"]
            print(
                f"[{s['crawlability_score']}/5] {site.name:20s} robots={r['robots'].get('status')} "
                f"home={r['home'].get('status')}/{r['home'].get('blocked') or 'ok'} "
                f"pdp_ok={s['product_pages_ok']}/{s['product_pages_sampled']} price={s['price_in_html']} "
                f"{','.join(s['price_sources'])} vendors={','.join(r['bot_vendors']) or '-'} "
                f"brands={s['library_brand_hits']} req={r['requests']}",
                flush=True,
            )
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description="Probe overseas retail sites for crawlability (robots, WAF, price in HTML).")
    ap.add_argument("--sites", nargs="*", help="Only these site slugs (default: all)")
    ap.add_argument("--interval", type=float, default=2.0, help="Seconds between requests to one host")
    ap.add_argument("--list", action="store_true", help="List site slugs and exit")
    args = ap.parse_args()
    if args.list:
        for s in RETAIL_SITES:
            print(f"{s.slug:22s} {s.category:10s} {s.base_url}")
        return
    run(args.sites, interval=args.interval)


if __name__ == "__main__":
    main()
