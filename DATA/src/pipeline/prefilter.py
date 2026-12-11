from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence, Tuple

from bs4 import BeautifulSoup, Tag
from PIL import Image, ImageStat

# Empirically derived from 802-look curation audit (2026-12-10):
# Tokens in image URLs or alt text that overwhelmingly indicate non-outfit noise,
# flatlay packshots, close-up detail crops, or promotional cover graphics.
DETAIL_OR_NOISE_TOKENS: Tuple[str, ...] = (
    "packshot",
    "pack_shot",
    "flatlay",
    "flat_lay",
    "still_life",
    "still-life",
    "mood_board",
    "moodboard",
    "closeup",
    "close_up",
    "close-up",
    "swatch",
    "lookbook_cover",
    "playlist",
    "radio_poster",
    "dj_set",
    "flyer",
    "menubanner",
    "_group_",
    "-group-",
    "group_shot",
)

# Regexes matching filename-level detail/packshot/cover patterns observed across brands
NOISE_FILENAME_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:^|[/_-])details?(?:[/_.-]|$)", re.I),          # Auralee *_Details_Look_*
    re.compile(r"(?:^|[/_-])mood[_-]?board", re.I),                # Graphpaper GP26AW_MOOD_BOARD-*
    re.compile(r"(?:^|[/_-])group[_-]?\d*", re.I),                 # YOKE Yoke_fw26_group_001
    re.compile(r"^yk\d{2}(?:fw|aw|ss)\d+[a-z]?_", re.I),           # YOKE flatlay SKU YK26FW01326J_*
    re.compile(r"packshots?\d*", re.I),                            # Sunflower *-Packshots*
)

# Default aspect ratio bounds for single-person portrait fashion lookbooks
# (blocks landscape architecture/mood shots like COMOLI ar~1.49 and horizontal diptychs like Noah)
PORTRAIT_MAX_ASPECT_RATIO = 1.05
PORTRAIT_MIN_ASPECT_RATIO = 0.42

# Pixel thresholds calibrated on 802 historical looks (2026-12-10):
# - True B&W photos have 99th-percentile RGB channel spread <= 3 (all 6 true B&W had p99 == 0,
#   while even all-black-on-white minimalist color photos had p99 >= 8 due to natural skin tones).
GRAYSCALE_MAX_P99_DIFF = 3
DARK_LOW_KEY_MAX_LUMA = 38.0
DARK_LOW_KEY_MIN_BLACK_RATIO = 0.55


@dataclass(frozen=True)
class ImageSignals:
    width: int
    height: int
    aspect_ratio: float
    is_portrait: bool
    is_grayscale: bool
    is_dark_low_key: bool
    mean_luma: float
    dark_pixel_ratio: float
    channel_diff: float
    warnings: List[str] = field(default_factory=list)


def url_filename(url: str) -> str:
    clean = (url or "").split("?", 1)[0].split("#", 1)[0]
    return clean.rsplit("/", 1)[-1]


def check_candidate_url_noise(
    image_url: str,
    alt: str = "",
    *,
    extra_deny_tokens: Optional[Sequence[str]] = None,
    extra_deny_patterns: Optional[Sequence[re.Pattern[str]]] = None,
) -> Optional[str]:
    """Return a short rejection reason if URL/filename/alt matches empirical noise rules, else None."""
    low_url = (image_url or "").lower()
    low_alt = (alt or "").lower()
    fname = url_filename(image_url)
    ctx = f"{low_url} {low_alt}"

    for tok in DETAIL_OR_NOISE_TOKENS:
        if tok in ctx:
            return f"noise_token:{tok}"
    if extra_deny_tokens:
        for tok in extra_deny_tokens:
            if tok.lower() in ctx:
                return f"brand_deny:{tok.lower()}"
    for pat in NOISE_FILENAME_PATTERNS:
        if pat.search(fname):
            return f"noise_pattern:{pat.pattern}"
    if extra_deny_patterns:
        for pat in extra_deny_patterns:
            if pat.search(fname) or pat.search(low_url):
                return f"brand_pattern:{pat.pattern}"
    return None


def analyze_image_signals(img: Image.Image) -> ImageSignals:
    """Compute lightweight pixel-level pre-triage signals (portrait, B&W, dark low-key).

    Operates on a small RGB thumbnail (<= 160px) so overhead is <2ms per image.
    """
    w, h = img.size
    ar = round(w / h, 3) if h > 0 else 0.0
    is_portrait = PORTRAIT_MIN_ASPECT_RATIO <= ar <= PORTRAIT_MAX_ASPECT_RATIO

    sample = img.convert("RGB")
    sample.thumbnail((160, 160), Image.Resampling.BILINEAR)
    getter = getattr(sample, "get_flattened_data", sample.getdata)
    pixels = list(getter())
    total = max(len(pixels), 1)

    # 1. Monochrome / B&W detection via 99th-percentile RGB channel spread
    # (separates true B&W p99<=3 from minimalist all-black-on-white color shots p99>=8)
    diffs: List[int] = []
    dark_count = 0
    luma_sum = 0.0
    for r, g, b in pixels:
        diffs.append(max(r, g, b) - min(r, g, b))
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        luma_sum += luma
        if luma < 28.0:
            dark_count += 1

    diffs.sort()
    p99_diff = float(diffs[min(int(total * 0.99), total - 1)])
    mean_luma = round(luma_sum / total, 1)
    dark_ratio = round(dark_count / total, 3)

    is_grayscale = p99_diff <= GRAYSCALE_MAX_P99_DIFF
    is_dark_low_key = mean_luma <= DARK_LOW_KEY_MAX_LUMA and dark_ratio >= DARK_LOW_KEY_MIN_BLACK_RATIO

    warnings: List[str] = []
    if not is_portrait:
        warnings.append(f"non_portrait:ar={ar}")
    if is_grayscale:
        warnings.append(f"grayscale:p99={p99_diff}")
    if is_dark_low_key:
        warnings.append(f"dark_low_key:luma={mean_luma},dark={dark_ratio}")

    return ImageSignals(
        width=w,
        height=h,
        aspect_ratio=ar,
        is_portrait=is_portrait,
        is_grayscale=is_grayscale,
        is_dark_low_key=is_dark_low_key,
        mean_luma=mean_luma,
        dark_pixel_ratio=dark_ratio,
        channel_diff=p99_diff,
        warnings=warnings,
    )


def iter_primary_card_images(soup: BeautifulSoup) -> Iterable[Tag]:
    """Yield one primary <img> per Shopify product card to suppress hover close-up/crop duplicates.

    On Shopify `/collections/*` pages (mfpen, Lemaire, Sunflower, etc.), each product card
    contains 2+ <img> elements (primary full-body shot + hover collar/pocket detail or flatlay).
    Grouping by the nearest `/products/` anchor preserves the primary image and drops hover noise.
    """
    seen_products: set[str] = set()
    product_imgs: List[Tag] = []

    for a in soup.find_all("a", href=True):
        href = str(a["href"])
        if "/products/" not in href:
            continue
        if a.find_parent(["header", "footer", "nav"]):
            continue
        slug = href.split("/products/", 1)[1].split("?", 1)[0].split("#", 1)[0].strip("/")
        if not slug or slug in seen_products:
            continue
        img = a.find("img")
        if img is None:
            # Some themes put <img> in the parent product card container beside the title <a>
            parent = a.find_parent(["article", "li", "div"])
            if parent is not None:
                img = parent.find("img")
        if img is not None:
            seen_products.add(slug)
            product_imgs.append(img)

    if product_imgs:
        return product_imgs
    # Fallback when page is not a product grid (e.g., editorial/lookbook gallery)
    return [img for img in soup.find_all("img") if not img.find_parent(["header", "footer", "nav"])]
