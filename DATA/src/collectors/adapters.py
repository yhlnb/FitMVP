from __future__ import annotations

import re
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import parse_qs, urlencode, urljoin, urlparse, urlunparse

from bs4 import BeautifulSoup, Tag

from src.collectors.base import CandidateLook, PoliteHttpClient, looks_like_waf_challenge
from src.config import BRAND_MAP, BrandSpec
from src.pipeline.prefilter import check_candidate_url_noise, iter_primary_card_images

JUNK_URL_TOKENS = (
    ".svg",
    ".gif",
    "data:image",
    "logo",
    "icon",
    "favicon",
    "sprite",
    "badge",
    "payment",
    "arrow",
    "flag",
    "nav_",
    "menubanner",
    "search_panel",
    "footer",
    "header",
    "social",
    "qrcode",
    "avatar",
    "placeholder",
    "loading",
    "spinner",
    "tittle_",
    "title_",
    "_50x",
    "1x1",
)

NON_OUTFIT_TOKENS = (
    "candle",
    "perfume",
    "fragrance",
    "wallet",
    "keychain",
    "jewellery",
    "jewelry",
    "earring",
    "necklace",
    "bracelet",
    "sock",
    "umbrella",
    "towel",
    "blanket",
    "mug",
    "bottle",
    "poster",
    "book",
    "magazine",
    "incense",
    "gift-card",
    "giftcard",
    "objects-furniture",
)

GARMENT_KEYWORDS = {
    "coat": "coat",
    "trench": "coat",
    "overcoat": "coat",
    "parka": "outerwear",
    "jacket": "jacket",
    "blouson": "jacket",
    "blazer": "blazer",
    "suit": "suiting",
    "tailor": "tailoring",
    "shirt": "shirt",
    "overshirt": "overshirt",
    "knit": "knitwear",
    "sweater": "knitwear",
    "cardigan": "knitwear",
    "cashmere": "knitwear",
    "wool": "wool",
    "denim": "denim",
    "jean": "denim",
    "trouser": "trousers",
    "pant": "trousers",
    "chino": "trousers",
    "dress": "dress",
    "skirt": "skirt",
    "polo": "polo",
    "rugby": "ivy_prep",
    "oxford": "ivy_prep",
    "tweed": "heritage",
    "leather": "leather",
    "runway": "runway",
    "lookbook": "lookbook",
}


def normalize_season(text: str) -> str:
    low = text.lower()
    # Explicit patterns like aw-26, 26aw, fw25, 2025-autumn-winter, spring-2026
    patterns = [
        (r"(?:aw|fw)[-_ ]?20?(\d{2})\b", "AW"),
        (r"\b20?(\d{2})[-_ ]?(?:aw|fw)\b", "AW"),
        (r"(?:autumn|fall|winter)[-_ /]*(?:winter[-_ /]*)?20(\d{2})", "AW"),
        (r"20(\d{2})[-_ /]*(?:autumn|fall|winter)", "AW"),
        (r"ss[-_ ]?20?(\d{2})\b", "SS"),
        (r"\b20?(\d{2})[-_ ]?ss\b", "SS"),
        (r"(?:spring|summer)[-_ /]*(?:summer[-_ /]*)?20(\d{2})", "SS"),
        (r"20(\d{2})[-_ /]*(?:spring|summer)", "SS"),
        (r"holiday[-_ /]*20(\d{2})", "AW"),
        (r"resort[-_ /]*20(\d{2})", "SS"),
        (r"pre[-_ ]?fall[-_ /]*20(\d{2})", "AW"),
    ]
    for pat, prefix in patterns:
        m = re.search(pat, low)
        if m:
            return f"{prefix}{m.group(1)}"
    m_yr = re.search(r"\b(202[2-7])\b", low)
    if m_yr:
        return m_yr.group(1)
    return "curated"


def infer_gender(text: str, default: str = "unisex") -> str:
    low = text.lower()
    has_w = any(k in low for k in ("women", "womens", "woman", "lady", "ladies", "female"))
    has_m = any(k in low for k in ("/men", "mens", "men-", "_men", "menswear", "gentlemen"))
    if has_w and not has_m:
        return "womenswear"
    if has_m and not has_w:
        return "menswear"
    return default


def extract_context_tags(text: str) -> List[str]:
    low = text.lower()
    found: List[str] = []
    for kw, tag in GARMENT_KEYWORDS.items():
        if kw in low and tag not in found:
            found.append(tag)
    return found[:6]


def upgrade_image_url(raw_url: str, page_url: str) -> Optional[str]:
    if not raw_url:
        return None
    raw_url = raw_url.strip()
    if raw_url.startswith("data:"):
        return None
    if raw_url.startswith("//"):
        url = "https:" + raw_url
    else:
        url = urljoin(page_url, raw_url)

    low = url.lower()
    if any(tok in low for tok in JUNK_URL_TOKENS):
        return None

    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        return None

    # Upgrade Shopify CDN responsive width query parameter to crisp 1200px
    if "/cdn/shop/" in parsed.path or "cdn.shopify.com" in parsed.netloc:
        qs = parse_qs(parsed.query, keep_blank_values=False)
        if "width" in qs:
            try:
                w = int(qs["width"][0])
                if w < 1000:
                    qs["width"] = ["1200"]
            except ValueError:
                qs["width"] = ["1200"]
            # Remove forced crop/height if we changed width
            qs.pop("height", None)
            qs.pop("crop", None)
            new_query = urlencode(qs, doseq=True)
            url = urlunparse(parsed._replace(query=new_query))
        # Also upgrade Shopify legacy filename sizing like _400x.jpg -> _1200x.jpg
        url = re.sub(r"_(\d{2,3})x(\.(?:jpg|jpeg|png|webp))", r"_1200x\2", url, flags=re.I)

    # Upgrade Sanity CDN images (Our Legacy) to 1200px wide
    if "cdn.sanity.io" in parsed.netloc:
        qs = parse_qs(parsed.query, keep_blank_values=False)
        qs["w"] = ["1200"]
        qs["auto"] = ["format"]
        qs.pop("h", None)
        url = urlunparse(parsed._replace(query=urlencode(qs, doseq=True)))

    return url


def best_img_url(img: Tag, page_url: str) -> Optional[str]:
    # Check srcset / data-srcset first for highest width variant
    for attr in ("data-srcset", "srcset"):
        srcset = img.get(attr)
        if isinstance(srcset, str) and srcset.strip():
            best_u = None
            best_w = -1
            for part in srcset.split(","):
                tokens = part.strip().split()
                if not tokens:
                    continue
                cand = tokens[0]
                w = 0
                if len(tokens) > 1:
                    m = re.match(r"(\d+)(w|x)", tokens[1].lower())
                    if m:
                        w = int(m.group(1)) * (1000 if m.group(2) == "x" else 1)
                if w >= best_w:
                    best_w = w
                    best_u = cand
            if best_u:
                upgraded = upgrade_image_url(best_u, page_url)
                if upgraded:
                    return upgraded

    for attr in ("data-src", "data-original", "data-lazy-src", "src"):
        val = img.get(attr)
        if isinstance(val, str) and val.strip():
            upgraded = upgrade_image_url(val, page_url)
            if upgraded:
                return upgraded
    return None


def extract_images_from_soup(
    soup: BeautifulSoup,
    page_url: str,
    spec: BrandSpec,
    *,
    season: str,
    collection: str,
    gender: Optional[str] = None,
    url_must_contain: Optional[Tuple[str, ...]] = None,
    url_must_not_contain: Optional[Tuple[str, ...]] = None,
    extra_deny_patterns: Optional[Tuple[re.Pattern[str], ...]] = None,
    skip_non_outfit: bool = True,
    primary_per_product_card: bool = False,
    max_per_page: int = 80,
) -> List[CandidateLook]:
    out: List[CandidateLook] = []
    seen: Set[str] = set()
    page_gender = gender or infer_gender(f"{page_url} {collection}", spec.default_gender)

    img_iter = iter_primary_card_images(soup) if primary_per_product_card else soup.find_all("img")
    for img in img_iter:
        # Skip header/footer/nav containers where possible
        if img.find_parent(["header", "footer", "nav"]):
            continue
        url = best_img_url(img, page_url)
        if not url or url in seen:
            continue
        low_url = url.lower()
        alt = str(img.get("alt") or "").strip()
        low_ctx = f"{low_url} {alt.lower()}"

        if url_must_contain and not any(tok in low_url for tok in url_must_contain):
            continue
        if url_must_not_contain and any(tok in low_url for tok in url_must_not_contain):
            continue
        if skip_non_outfit and any(tok in low_ctx for tok in NON_OUTFIT_TOKENS):
            continue
        if check_candidate_url_noise(url, alt, extra_deny_patterns=extra_deny_patterns):
            continue

        seen.add(url)
        look_num = None
        m_look = re.search(r"look[-_ ]?0*(\d{1,3})", low_url)
        if m_look:
            look_num = int(m_look.group(1))
        else:
            look_num = len(out) + 1

        img_season = season if season != "curated" else normalize_season(f"{page_url} {url} {alt}")
        img_gender = infer_gender(f"{low_url} {alt}", page_gender)
        extra_tags = extract_context_tags(f"{collection} {alt} {low_url}")
        if "lookbook" not in extra_tags and "runway" not in extra_tags:
            extra_tags.append("lookbook")

        out.append(
            CandidateLook(
                brand=spec.name,
                brand_slug=spec.slug,
                source=spec.source,
                image_url=url,
                source_page_url=page_url,
                season=img_season,
                collection=collection,
                look_number=look_num,
                gender=img_gender,
                extra_tags=extra_tags,
            )
        )
        if len(out) >= max_per_page:
            break
    return out


# ---------------- Brand-specific Lookbook Collectors ----------------


def collect_auralee(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Auralee official seasonal runway & collection archives (auralee.jp/collection/*)."""
    resp, err = client.get("https://auralee.jp/collection/")
    if err or resp is None:
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    season_urls: List[str] = []
    for a in soup.find_all("a", href=True):
        full = urljoin(str(resp.url), str(a["href"]))
        if re.search(r"/collection/(?:aw|ss)-\d{2}$", full.rstrip("/")):
            if full not in season_urls:
                season_urls.append(full)

    results: List[CandidateLook] = []
    for page_url in season_urls[:5]:  # Latest 5 seasons (~300+ looks available)
        r, e = client.get(page_url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        season = normalize_season(page_url)
        title = (s.title.string.strip() if s.title and s.title.string else f"Auralee {season}")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season=season,
            collection=title,
            url_must_contain=("/photo/page/collection/",),
            max_per_page=45,
        )
        results.extend(looks)
    return results


def collect_our_legacy(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Our Legacy official runway archives (ourlegacy.com/runways -> /spring-*, /fall-*)."""
    resp, err = client.get("https://www.ourlegacy.com/runways")
    if err or resp is None:
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    season_urls: List[str] = []
    for a in soup.find_all("a", href=True):
        full = urljoin(str(resp.url), str(a["href"]))
        # Skip known glass-window showcase season (spring-2025: 17/17 rejected for glare/multi-person)
        if full.rstrip("/").endswith("/spring-2025"):
            continue
        if re.search(r"/(?:spring|fall|autumn|winter|summer)-202\d$", full.rstrip("/")):
            if full not in season_urls:
                season_urls.append(full)

    results: List[CandidateLook] = []
    for page_url in season_urls[:8]:
        r, e = client.get(page_url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        season = normalize_season(page_url)
        title = (s.title.string.strip() if s.title and s.title.string else f"Our Legacy {season}")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season=season,
            collection=title,
            url_must_contain=("cdn.sanity.io/images/",),
            max_per_page=35,
        )
        results.extend(looks)
    return results


def collect_graphpaper(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Graphpaper seasonal collection lookbooks."""
    resp, err = client.get("https://graphpaper-tokyo.com/")
    if err or resp is None:
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    pages: List[str] = []
    for a in soup.find_all("a", href=True):
        full = urljoin(str(resp.url), str(a["href"]))
        if "/pages/collection-202" in full.lower() and full not in pages:
            pages.append(full)

    results: List[CandidateLook] = []
    for page_url in pages[:4]:
        r, e = client.get(page_url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        season = normalize_season(page_url)
        title = (s.title.string.strip() if s.title and s.title.string else f"Graphpaper {season}")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season=season,
            collection=title,
            url_must_contain=("/cdn/shop/", "cdn.shopify.com"),
            max_per_page=40,
        )
        results.extend(looks)
    return results


def collect_ssstein(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """ssstein seasonal runway & lookbook pages."""
    resp, err = client.get("https://ssstein.com/")
    if err or resp is None:
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    pages: List[str] = []
    for a in soup.find_all("a", href=True):
        full = urljoin(str(resp.url), str(a["href"]))
        low = full.lower()
        if "/pages/" in low and any(k in low for k in ("runway", "look", "26fw", "26ss", "25aw", "25ss")):
            if full not in pages:
                pages.append(full)

    results: List[CandidateLook] = []
    for page_url in pages[:3]:
        r, e = client.get(page_url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        season = normalize_season(page_url)
        title = (s.title.string.strip() if s.title and s.title.string else f"ssstein {season}")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season=season,
            collection=title,
            url_must_contain=("/cdn/shop/",),
            url_must_not_contain=("menubanner",),
            max_per_page=30,
        )
        results.extend(looks)
    return results


def collect_noah(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Noah official lookbooks blog (noahny.com/blogs/lookbooks)."""
    resp, err = client.get("https://noahny.com/blogs/lookbooks")
    if err or resp is None or looks_like_waf_challenge(resp.text):
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    results = extract_images_from_soup(
        soup,
        str(resp.url),
        spec,
        season="curated",
        collection="Noah Lookbooks",
        gender="menswear",
        url_must_contain=("/cdn/shop/", "cdn.shopify.com"),
        max_per_page=110,
    )
    return results


def collect_aime_leon_dore(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Aimé Leon Dore official lookbooks & editorial blog."""
    resp, err = client.get("https://www.aimeleondore.com/blogs/news")
    if err or resp is None or looks_like_waf_challenge(resp.text):
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    results = extract_images_from_soup(
        soup,
        str(resp.url),
        spec,
        season="curated",
        collection="Aimé Leon Dore Lookbooks & Editorials",
        url_must_contain=("/cdn/shop/articles/", "/cdn/shop/files/"),
        max_per_page=110,
    )
    return results


def collect_drakes(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Drake's editorial & seasonal lookbook articles."""
    resp, err = client.get("https://www.drakes.com/blogs/news")
    if err or resp is None or looks_like_waf_challenge(resp.text):
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    results: List[CandidateLook] = []

    # Discover individual editorial/lookbook articles under /blogs/news/*
    articles: List[str] = []
    for a in soup.find_all("a", href=True):
        full = urljoin(str(resp.url), str(a["href"]))
        if "/blogs/news/" in full and full not in articles and full.rstrip("/") != "https://www.drakes.com/blogs/news":
            articles.append(full)

    # First grab lookbook hero shots from index
    results.extend(
        extract_images_from_soup(
            soup,
            str(resp.url),
            spec,
            season="curated",
            collection="Drake's Editorial & Lookbooks",
            gender="menswear",
            url_must_contain=("/cdn/shop/",),
            max_per_page=20,
        )
    )
    for art_url in articles[:5]:
        r, e = client.get(art_url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        season = normalize_season(art_url)
        title = (s.title.string.strip() if s.title and s.title.string else "Drake's Lookbook")
        results.extend(
            extract_images_from_soup(
                s,
                str(r.url),
                spec,
                season=season,
                collection=title,
                gender="menswear",
                url_must_contain=("/cdn/shop/",),
                max_per_page=18,
            )
        )
    return results


def collect_j_press(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """J.Press official styled tailoring/sweater/outerwear looks (jpress.com)."""
    pages = [
        ("https://jpress.com/collections/sport-coats-blazers", "J.Press Sport Coats & Blazers"),
        ("https://jpress.com/collections/suits", "J.Press Suits"),
        ("https://jpress.com/collections/shaggy-dog-sweaters", "J.Press Shaggy Dog Sweaters"),
        ("https://jpress.com/collections/sweaters", "J.Press Sweaters"),
        ("https://jpress.com/collections/sport-shirts", "J.Press Sport Shirts"),
        ("https://jpress.com/collections/new-arrivals", "J.Press New Arrivals"),
    ]
    results: List[CandidateLook] = []
    for url, coll in pages:
        r, e = client.get(url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season="curated",
            collection=coll,
            gender="menswear",
            url_must_contain=("/cdn/shop/", "cdn.shopify.com"),
            max_per_page=30,
        )
        results.extend(looks)
    return results


def collect_j_press_jp(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """J.Press Originals Japan official site looks."""
    pages = [
        ("https://www.jpress.jp/", "J.Press Originals Lookbook"),
        ("https://www.jpress.jp/pages/24ss_mechanical/", "J.Press Originals SS24"),
    ]
    results: List[CandidateLook] = []
    for url, coll in pages:
        r, e = client.get(url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season=normalize_season(url),
            collection=coll,
            gender="menswear",
            url_must_contain=("cdn",),
            url_must_not_contain=("banner",),
            max_per_page=35,
        )
        results.extend(looks)
    return results


def collect_ralph_lauren(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Ralph Lauren public collection & campaign pages."""
    pages = [
        ("https://www.ralphlauren.com/brands-ralph-lauren-collection-hub", "Ralph Lauren Collection Hub"),
        ("https://www.ralphlauren.com/campaign-feat", "Ralph Lauren Campaign"),
        (
            "https://www.ralphlauren.com/brands-polo-ralph-lauren-women-holiday-winter-cg",
            "Polo Ralph Lauren Holiday Winter",
        ),
    ]
    results: List[CandidateLook] = []
    for url, coll in pages:
        r, e = client.get(url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season=normalize_season(f"{url} {coll}"),
            collection=coll,
            url_must_not_contain=("navimage", "nav_", "home-", "baby-", "bedding"),
            max_per_page=30,
        )
        results.extend(looks)
    return results


def collect_lemaire(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Lemaire seasonal ready-to-wear collection & editorial styled looks."""
    pages = [
        ("https://www.lemaire.fr/collections/autumn-winter-2026-collection", "Lemaire AW26 Collection", "AW26"),
        ("https://www.lemaire.fr/collections/ready-to-wear-new-arrivals", "Lemaire Ready-to-Wear", "AW26"),
        ("https://www.lemaire.fr/collections/new-arrivals-men-unisex", "Lemaire Men & Unisex", "AW26"),
        ("https://www.lemaire.fr/collections/new-arrivals-women-unisex", "Lemaire Women & Unisex", "AW26"),
    ]
    results: List[CandidateLook] = []
    for url, coll, season in pages:
        r, e = client.get(url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        # Exclude Lemaire bags/footwear/small-leather-goods SKUs (BG*, SL*, AC*, JW*, FO*)
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season=season,
            collection=coll,
            url_must_contain=("/cdn/shop/",),
            url_must_not_contain=("nav_", "/bg0", "/sl0", "/jw0", "/ac0", "/fo0"),
            primary_per_product_card=True,
            max_per_page=30,
        )
        results.extend(looks)
    return results


def collect_mfpen(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """mfpen styled full-body minimalist looks (outerwear, suiting, new arrivals)."""
    pages = [
        ("https://mfpen.com/collections/mens-new-arrivals", "mfpen New Arrivals"),
        ("https://mfpen.com/collections/outerwear", "mfpen Outerwear"),
        ("https://mfpen.com/collections/suiting", "mfpen Suiting"),
        ("https://mfpen.com/collections/knitwear", "mfpen Knitwear"),
    ]
    results: List[CandidateLook] = []
    for url, coll in pages:
        r, e = client.get(url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season="AW26",
            collection=coll,
            gender="menswear",
            url_must_contain=("/cdn/shop/",),
            url_must_not_contain=("-a426-", "-bag-"),
            primary_per_product_card=True,
            max_per_page=25,
        )
        results.extend(looks)
    return results


def collect_studio_nicholson(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Studio Nicholson modular wardrobe styled looks."""
    pages = [
        ("https://www.studionicholson.com/collections/winter-module-26", "Studio Nicholson Winter Module 26"),
        ("https://www.studionicholson.com/collections/womens-new-collection", "Studio Nicholson Womens Collection"),
        ("https://www.studionicholson.com/collections/new-arrivals", "Studio Nicholson New Arrivals"),
        ("https://www.studionicholson.com/collections/womens-jackets-outerwear", "Studio Nicholson Outerwear"),
    ]
    results: List[CandidateLook] = []
    for url, coll in pages:
        r, e = client.get(url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season="AW26",
            collection=coll,
            url_must_contain=("/cdn/shop/", "cdn.shopify.com", "studionicholson"),
            max_per_page=30,
        )
        results.extend(looks)
    return results


def collect_comoli(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """COMOLI official seasonal lookbook gallery (comoli.jp)."""
    resp, err = client.get("https://www.comoli.jp/")
    if err or resp is None or looks_like_waf_challenge(resp.text):
        return []
    soup = BeautifulSoup(resp.text, "lxml")
    results = extract_images_from_soup(
        soup,
        str(resp.url),
        spec,
        season="AW26",
        collection="COMOLI 26AW Official Lookbook",
        gender="unisex",
        url_must_contain=("/images/top/", "ctfassets.net"),
        url_must_not_contain=("logo", "icon_"),
        max_per_page=40,
    )
    return results


def collect_aton(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """ATON seasonal lookbook pages (aton-tokyo.com/pages/2026-fw & 2026-ss)."""
    pages = [
        ("https://aton-tokyo.com/pages/2026-fw", "ATON 2026 FW Lookbook", "AW26"),
        ("https://aton-tokyo.com/pages/2026-ss", "ATON 2026 SS Lookbook", "SS26"),
    ]
    results: List[CandidateLook] = []
    seen: Set[str] = set()
    url_re = re.compile(
        r"(?:https?:)?//(?:cdn\.shopify\.com|aton-tokyo\.com/cdn/shop)/[^\"'\s<>]+?(?:\.jpg|\.jpeg|\.png|\.webp)(?:\?[^\"'\s<>]*)?",
        re.I,
    )
    for page_url, coll, season in pages:
        r, e = client.get(page_url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        idx = 0
        for raw_u in url_re.findall(r.text):
            upgraded = upgrade_image_url(raw_u, str(r.url))
            if not upgraded or upgraded in seen:
                continue
            low = upgraded.lower()
            if any(tok in low for tok in ("logo", "favicon", "icon", "badge", "banner")):
                continue
            seen.add(upgraded)
            idx += 1
            results.append(
                CandidateLook(
                    brand_slug=spec.slug,
                    brand=spec.name,
                    source=spec.source,
                    season=season,
                    collection=coll,
                    gender="unisex",
                    image_url=upgraded,
                    source_page_url=str(r.url),
                    look_number=idx,
                    extra_tags=["lookbook"],
                )
            )
            if idx >= 35:
                break
    return results


def collect_yoke(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """YOKE official seasonal lookbook blog articles (yoketokyo.com/blogs/collections/*)."""
    pages = [
        ("https://yoketokyo.com/blogs/collections/2026-fall-winter-look", "YOKE 2026 FW Lookbook", "AW26", "menswear"),
        ("https://yoketokyo.com/blogs/collections/2026-fall-winter-women-look", "YOKE 2026 FW Women Lookbook", "AW26", "womenswear"),
        ("https://yoketokyo.com/blogs/collections/2026-spring-summer-look", "YOKE 2026 SS Lookbook", "SS26", "unisex"),
    ]
    results: List[CandidateLook] = []
    for url, coll, season, gender in pages:
        r, e = client.get(url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season=season,
            collection=coll,
            gender=gender,
            url_must_contain=("/cdn/shop/", "cdn.shopify.com"),
            max_per_page=25,
        )
        results.extend(looks)
    return results


def collect_sunflower(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Sunflower Scandinavian menswear styled collections (hellosunflower.com)."""
    pages = [
        ("https://hellosunflower.com/collections/suiting", "Sunflower Suiting", "AW26"),
        ("https://hellosunflower.com/collections/jackets", "Sunflower Jackets", "AW26"),
        ("https://hellosunflower.com/collections/knit", "Sunflower Knitwear", "AW26"),
        ("https://hellosunflower.com/collections/denim", "Sunflower Denim", "AW26"),
    ]
    results: List[CandidateLook] = []
    for url, coll, season in pages:
        r, e = client.get(url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season=season,
            collection=coll,
            gender="menswear",
            url_must_contain=("/cdn/shop/", "cdn.shopify.com"),
            extra_deny_patterns=(re.compile(r"^[A-Z0-9]+-[A-Z0-9-]+_\d{3}_\d\.jpg$", re.I),),
            primary_per_product_card=True,
            max_per_page=18,
        )
        results.extend(looks)
    return results


def collect_margaret_howell(client: PoliteHttpClient, spec: BrandSpec) -> List[CandidateLook]:
    """Margaret Howell seasonal styled looks (margarethowell.co.uk)."""
    pages = [
        ("https://www.margarethowell.co.uk/collections/women-jackets-coats", "Margaret Howell Women Jackets & Coats", "SS27", "womenswear"),
        ("https://www.margarethowell.co.uk/collections/men-jackets-coats", "Margaret Howell Men Jackets & Coats", "SS27", "menswear"),
        ("https://www.margarethowell.co.uk/collections/new-arrivals-all", "Margaret Howell New Arrivals", "SS27", "unisex"),
    ]
    results: List[CandidateLook] = []
    for url, coll, season, gender in pages:
        r, e = client.get(url)
        if e or r is None or looks_like_waf_challenge(r.text):
            continue
        s = BeautifulSoup(r.text, "lxml")
        looks = extract_images_from_soup(
            s,
            str(r.url),
            spec,
            season=season,
            collection=coll,
            gender=gender,
            # Empirical rule: Margaret Howell styled model looks always contain "-look-" in filename;
            # lowercase SKU filenames without "-look-" are 100% flatlay packshots.
            url_must_contain=("-look-",),
            primary_per_product_card=True,
            max_per_page=22,
        )
        results.extend(looks)
    return results


COLLECTOR_REGISTRY: Dict[str, Callable[[PoliteHttpClient, BrandSpec], List[CandidateLook]]] = {
    "auralee": collect_auralee,
    "comoli": collect_comoli,
    "aton": collect_aton,
    "yoke": collect_yoke,
    "our_legacy": collect_our_legacy,
    "graphpaper": collect_graphpaper,
    "ssstein": collect_ssstein,
    "lemaire": collect_lemaire,
    "mfpen": collect_mfpen,
    "sunflower": collect_sunflower,
    "margaret_howell": collect_margaret_howell,
    "studio_nicholson": collect_studio_nicholson,
    "noah": collect_noah,
    "aime_leon_dore": collect_aime_leon_dore,
    "drakes": collect_drakes,
    "j_press": collect_j_press,
    "j_press_jp": collect_j_press_jp,
    "ralph_lauren": collect_ralph_lauren,
}
