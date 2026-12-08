from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image, ImageOps

from src.collectors.local_import import discover_local_looks
from src.config import (
    BRAND_MAP,
    CURATION_LEDGER_PATH,
    CURATION_STATUSES,
    DATA_DIR,
    DB_PATH,
    DHASH_MAX_DISTANCE,
    JSON_SNAPSHOT_PATH,
    MAX_ASPECT_RATIO,
    MIN_ASPECT_RATIO,
    MIN_LONG_EDGE,
    MIN_SHORT_EDGE,
    SHOT_TYPES,
    THUMB_QUALITY,
    THUMB_WIDTH,
)
from src.db import (
    apply_curation_ledger_to_record,
    export_json_snapshot,
    get_max_seq_by_brand_season,
    init_db,
    insert_looks,
    load_all_looks,
    load_curation_ledger,
    sync_ledger_from_db,
)
from src.models import LookRecord
from src.pipeline.color_tagger import compute_dhash, extract_colors, hamming_distance


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_") or "unknown"


def import_local_directory(
    directory: Path,
    *,
    brand: str,
    brand_slug: Optional[str] = None,
    season: str = "curated",
    gender: str = "unisex",
    styles: Optional[List[str]] = None,
    extra_tags: Optional[List[str]] = None,
    source: str = "local_import",
    curation_status: str = "unreviewed",
    shot_type: str = "unknown",
    notes: str = "",
    db_path: Path = DB_PATH,
    data_dir: Path = DATA_DIR,
    ledger_path: Path = CURATION_LEDGER_PATH,
    json_path: Optional[Path] = JSON_SNAPSHOT_PATH,
) -> Dict[str, Any]:
    """Incrementally import a folder of local images into DATA with zero ID drift."""
    if curation_status not in CURATION_STATUSES:
        raise ValueError(f"Invalid curation_status: {curation_status}")
    if shot_type not in SHOT_TYPES:
        raise ValueError(f"Invalid shot_type: {shot_type}")

    slug = brand_slug or _slugify(brand)
    spec = BRAND_MAP.get(slug)
    resolved_styles = styles or (list(spec.styles) if spec else ["minimalist", "daily_ootd"])
    base_tags = list(spec.base_tags) if spec else [slug]

    init_db(db_path)
    existing = load_all_looks(db_path)
    seen_sha256 = {r.sha256 for r in existing}
    seen_dhashes = [r.dhash for r in existing]
    seq_map: Counter[Tuple[str, str]] = Counter(get_max_seq_by_brand_season(db_path))
    ledger = load_curation_ledger(ledger_path)

    candidates = discover_local_looks(
        directory,
        brand=brand,
        brand_slug=slug,
        season=season,
        gender=gender,
        source=source,
    )

    snapshot_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    curated_at = snapshot_at if curation_status != "unreviewed" else None
    new_records: List[LookRecord] = []
    skipped: Counter[str] = Counter()

    for cand in candidates:
        local_path = Path(cand.image_url.replace("file://", ""))
        try:
            raw = local_path.read_bytes()
            img = Image.open(io.BytesIO(raw))
            img.load()
            orig_fmt = (img.format or "").upper()
            img = ImageOps.exif_transpose(img)
        except Exception:
            skipped["invalid_image"] += 1
            continue

        w, h = img.size
        long_edge, short_edge = max(w, h), min(w, h)
        aspect = round(w / h, 3) if h > 0 else 0.0
        if long_edge < MIN_LONG_EDGE or short_edge < MIN_SHORT_EDGE:
            skipped["low_res"] += 1
            continue
        if aspect > MAX_ASPECT_RATIO or aspect < MIN_ASPECT_RATIO:
            skipped["bad_aspect"] += 1
            continue

        if orig_fmt == "JPEG":
            out_raw = raw
        else:
            jpg_buf = io.BytesIO()
            img.convert("RGB").save(jpg_buf, format="JPEG", quality=92, optimize=True)
            out_raw = jpg_buf.getvalue()

        sha = hashlib.sha256(out_raw).hexdigest()
        if sha in seen_sha256:
            skipped["dup_sha256"] += 1
            continue

        dh = compute_dhash(img)
        if any(hamming_distance(dh, prev) <= DHASH_MAX_DISTANCE for prev in seen_dhashes):
            skipped["dup_perceptual"] += 1
            continue

        dominant_colors, color_families = extract_colors(img)

        thumb_img = img.convert("RGB")
        if thumb_img.width > THUMB_WIDTH:
            ratio = THUMB_WIDTH / thumb_img.width
            thumb_img = thumb_img.resize(
                (THUMB_WIDTH, max(1, int(thumb_img.height * ratio))),
                Image.Resampling.LANCZOS,
            )
        thumb_buf = io.BytesIO()
        thumb_img.save(thumb_buf, format="WEBP", quality=THUMB_QUALITY, method=4)

        seen_sha256.add(sha)
        seen_dhashes.append(dh)

        season_slug = _slugify(season)
        seq_map[(slug, season_slug)] += 1
        seq_num = seq_map[(slug, season_slug)]
        look_id = f"{slug}-{season_slug}-{seq_num:03d}"

        rel_img = f"images/{slug}/{season_slug}/{look_id}.jpg"
        rel_thumb = f"thumbs/{slug}/{season_slug}/{look_id}.webp"
        abs_img = data_dir / rel_img
        abs_thumb = data_dir / rel_thumb
        abs_img.parent.mkdir(parents=True, exist_ok=True)
        abs_thumb.parent.mkdir(parents=True, exist_ok=True)
        abs_img.write_bytes(out_raw)
        abs_thumb.write_bytes(thumb_buf.getvalue())

        merged_tags: List[str] = []
        for t in base_tags + [season.lower(), "local_import"] + (extra_tags or []) + color_families:
            t_clean = _slugify(t)
            if t_clean and t_clean not in merged_tags:
                merged_tags.append(t_clean)

        rec = LookRecord(
            id=look_id,
            brand=brand,
            brand_slug=slug,
            source=source,
            season=season,
            collection=f"{brand} Local Archive",
            look_number=cand.look_number,
            gender=gender,
            styles=list(resolved_styles),
            tags=merged_tags,
            dominant_colors=dominant_colors,
            color_families=color_families,
            image_path=rel_img,
            image_url=f"/{rel_img}",
            thumb_path=rel_thumb,
            thumb_url=f"/{rel_thumb}",
            original_image_url=cand.image_url,
            source_page_url=cand.source_page_url,
            width=w,
            height=h,
            aspect_ratio=aspect,
            file_size_bytes=len(out_raw),
            sha256=sha,
            dhash=dh,
            snapshot_at=snapshot_at,
            curation_status=curation_status,  # type: ignore[arg-type]
            shot_type=shot_type,  # type: ignore[arg-type]
            curation_notes=notes,
            curated_at=curated_at,
            curated_by="local_import" if curation_status != "unreviewed" else "",
        )
        rec = apply_curation_ledger_to_record(rec, ledger)
        new_records.append(rec)

    inserted = insert_looks(new_records, db_path)
    sync_ledger_from_db(db_path, ledger_path)
    if json_path is not None:
        export_json_snapshot(db_path, json_path)

    return {
        "directory": str(directory),
        "brand": brand,
        "brand_slug": slug,
        "season": season,
        "discovered": len(candidates),
        "imported": inserted,
        "imported_ids": [r.id for r in new_records],
        "skipped": dict(skipped),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Incrementally import local look images into DATA.")
    parser.add_argument("directory", type=Path, help="Folder containing local images (.jpg/.png/.webp)")
    parser.add_argument("--brand", required=True, help="Display brand name (e.g. Auralee, Personal Archive)")
    parser.add_argument("--brand-slug", default=None, help="Brand slug (auto-slugified if omitted)")
    parser.add_argument("--season", default="curated", help="Season label (e.g. AW25, SS26, curated)")
    parser.add_argument("--gender", default="unisex", choices=["menswear", "womenswear", "unisex"])
    parser.add_argument("--styles", nargs="*", help="Override style tags")
    parser.add_argument("--tags", nargs="*", help="Extra tags")
    parser.add_argument("--status", default="unreviewed", choices=list(CURATION_STATUSES))
    parser.add_argument("--shot-type", default="unknown", choices=list(SHOT_TYPES))
    parser.add_argument("--notes", default="", help="Optional curation note")
    args = parser.parse_args()

    result = import_local_directory(
        args.directory,
        brand=args.brand,
        brand_slug=args.brand_slug,
        season=args.season,
        gender=args.gender,
        styles=args.styles,
        extra_tags=args.tags,
        curation_status=args.status,
        shot_type=args.shot_type,
        notes=args.notes,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
