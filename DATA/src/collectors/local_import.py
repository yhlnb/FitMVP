from __future__ import annotations

from pathlib import Path
from typing import List

from src.collectors.base import CandidateLook


SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def discover_local_looks(
    directory: Path,
    *,
    brand: str,
    brand_slug: str,
    season: str = "curated",
    gender: str = "unisex",
    source: str = "local_import",
) -> List[CandidateLook]:
    """Discover locally saved look images for importing into the unified snapshot."""
    candidates: List[CandidateLook] = []
    if not directory.exists():
        return candidates

    files = sorted(
        p for p in directory.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    for idx, path in enumerate(files, start=1):
        candidates.append(
            CandidateLook(
                brand=brand,
                brand_slug=brand_slug,
                source=source,
                image_url=path.resolve().as_uri(),
                source_page_url=path.resolve().as_uri(),
                season=season,
                collection=f"{brand} Local Archive",
                look_number=idx,
                gender=gender,
                extra_tags=["local_import"],
            )
        )
    return candidates
