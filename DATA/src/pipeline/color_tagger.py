from __future__ import annotations

import colorsys
from collections import Counter
from typing import List, Tuple

from PIL import Image


def compute_dhash(img: Image.Image, hash_size: int = 8) -> str:
    """Compute a 64-bit difference hash (dHash) as a 16-char hex string."""
    gray = img.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = list(gray.getdata())
    bits = 0
    for row in range(hash_size):
        row_start = row * (hash_size + 1)
        for col in range(hash_size):
            bits = (bits << 1) | (1 if pixels[row_start + col] > pixels[row_start + col + 1] else 0)
    return f"{bits:0{hash_size * hash_size // 4}x}"


def hamming_distance(hex_a: str, hex_b: str) -> int:
    return (int(hex_a, 16) ^ int(hex_b, 16)).bit_count()


def _rgb_to_color_family(r: int, g: int, b: int) -> str:
    rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
    h, s, v = colorsys.rgb_to_hsv(rf, gf, bf)
    hue_deg = h * 360.0

    # Achromatic / neutrals first (very important for minimalist fashion)
    if v < 0.16:
        return "black"
    if v < 0.34 and s < 0.22:
        return "charcoal"
    if v > 0.86 and s < 0.12:
        return "white"
    if v > 0.72 and s < 0.14:
        return "off_white"
    if s < 0.14:
        return "gray"

    # Low-to-medium saturation earth tones
    if 15 <= hue_deg <= 55:
        if v >= 0.65 and s < 0.45:
            return "beige"
        if v < 0.55:
            return "brown"
        return "camel"
    if 55 < hue_deg <= 105:
        if v < 0.55 or s < 0.45:
            return "olive"
        return "green"
    if 105 < hue_deg <= 165:
        return "green"
    if 165 < hue_deg <= 255:
        if v < 0.45:
            return "navy"
        return "blue"
    if 255 < hue_deg <= 325:
        return "purple"
    if v < 0.48:
        return "burgundy"
    return "red"


def extract_colors(img: Image.Image, top_k: int = 3) -> Tuple[List[str], List[str]]:
    """Extract dominant colors from the center 60% crop (focusing on outfit, ignoring backdrop edges)."""
    rgb = img.convert("RGB")
    w, h = rgb.size
    crop = rgb.crop((int(w * 0.2), int(h * 0.12), int(w * 0.8), int(h * 0.92)))
    small = crop.resize((96, 128), Image.Resampling.BILINEAR)

    quantized = small.quantize(colors=8, method=Image.Quantize.MEDIANCUT).convert("RGB")
    counts = Counter(quantized.getdata())

    dominant_hex: List[str] = []
    family_counts: Counter[str] = Counter()

    for (r, g, b), cnt in counts.most_common(8):
        fam = _rgb_to_color_family(r, g, b)
        family_counts[fam] += cnt
        # Skip pure studio white/off-white backdrop from top hex if we already have outfit colors
        hex_code = f"#{r:02X}{g:02X}{b:02X}"
        if len(dominant_hex) < top_k:
            dominant_hex.append(hex_code)

    # Prioritize non-backdrop colors for color_families, keep white/off_white if dominant
    families = [fam for fam, _ in family_counts.most_common(4)]
    non_white = [f for f in families if f not in ("white", "off_white")]
    if non_white:
        final_families = non_white[:3]
    else:
        final_families = families[:2]

    return dominant_hex, final_families
