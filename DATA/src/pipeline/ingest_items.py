from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image

from src.config import (
    DATA_DIR,
    DB_PATH,
    DOMAIN_CURATION_LEDGER_PATH,
    IMAGES_DIR,
    THUMBS_DIR,
    VISIBLE_CATEGORIES,
)
from src.db import get_look_by_id, load_all_looks
from src.domain_db import (
    export_domain_snapshots,
    get_max_seq_for_prefix,
    insert_item_assets,
    load_all_items,
    load_domain_ledger,
)
from src.domain_models import ItemAssetRecord
from src.pipeline.color_tagger import compute_dhash, extract_colors
from src.wiki.manager import append_wiki_log, sync_wiki


NON_APPAREL_KEYWORDS = (
    "泰迪熊",
    "玩偶",
    "黑胶唱机",
    "咖啡机",
    "非服装",
)

MULTI_ITEM_OUTFIT_KEYWORDS = (
    "整套",
    "平铺搭配图",
    "大片日英文宣传文字",
    "大片宣传文字",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _infer_category(notes: str) -> Optional[str]:
    text = notes or ""
    if any(k in text for k in NON_APPAREL_KEYWORDS):
        return None
    if any(k in text for k in ("高帮靴", "运动鞋", "皮鞋", "凉鞋", "乐福鞋", "短靴", "皮靴", "帆布鞋", "德比鞋", "鞋")):
        if not any(k in text for k in ("夹克", "外套", "西装", "大衣", "风衣", "毛衣", "卫衣", "衬衫", "长裤", "西裤", "牛仔裤", "半身裙")):
            return "footwear"
    if any(k in text for k in ("西裤", "牛仔裤", "长裤", "运动卫裤", "短裤", "半身裙", "半裙")):
        if not any(k in text for k in ("西装外套", "工装夹克", "大衣", "风衣")):
            return "bottom"
    if any(k in text for k in ("领带", "棒球帽", "针织帽", "方巾", "丝巾", "围巾", "托特包", "斜挎包", "单肩包", "手提包", "皮带", "腰带", "手套")):
        if not any(k in text for k in ("西装", "外套", "夹克", "大衣", "风衣", "毛衣", "衬衫", "卫衣", "长裤", "牛仔裤", "半身裙")):
            return "bag_accessory"
    if any(k in text for k in ("大衣", "风衣", "西装", "夹克", "外套", "开衫外套")):
        return "outerwear"
    if any(k in text for k in ("毛衣", "卫衣", "衬衫", "针织衫", "开衫", "T恤", "橄榄球衫", "套头衫", "背心")):
        return "top"
    if any(k in text for k in ("裤", "裙")):
        return "bottom"
    if any(k in text for k in ("鞋", "靴")):
        return "footwear"
    if any(k in text for k in ("包", "帽", "带", "巾")):
        return "bag_accessory"
    return None


def _clean_product_name(notes: str, fallback: str) -> str:
    s = (notes or "").strip().rstrip("。.")
    # Remove leading shot description prefixes
    s = re.sub(
        r"^(?:纯白底|浅灰底|白底|浅白底|浅米布底|浅布底|白木板底|棕灰底|木墙悬挂|林地地面)?(?:单品(?:背面|正面)?平铺(?:静物)?图|单品静物图|单品细节图|静物平铺图|配件静物图)[，,：:\s]*(?:展示|仅展示)?",
        "",
        s,
    )
    # Remove trailing non-model / outfit clauses
    s = re.split(r"[，,](?:无模特|无人模特|无真人|无人物|无上身|无穿搭|非真人|左胸|左侧|左下摆|正中覆盖|中央覆盖)", s)[0]
    s = re.sub(r"(?:白底|纯白底|木板)?(?:展开|折叠)?(?:单品)?(?:平铺|静物)(?:平铺)?(?:静物)?图$", "", s).strip("，,、 ")
    return s or fallback


def rescue_flatlays_from_looks(
    *,
    db_path: Path = DB_PATH,
    ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
    include_multi_item: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Import existing flatlay_product images from looks into item_assets (incremental, zero disk duplication)."""
    looks = load_all_looks(db_path)
    existing_items = load_all_items(db_path)
    existing_shas = {it.sha256 for it in existing_items}
    existing_ids = {it.id for it in existing_items}
    ledger = load_domain_ledger(ledger_path)

    candidates = [r for r in looks if r.shot_type == "flatlay_product"]
    imported: List[ItemAssetRecord] = []
    skipped: List[Dict[str, str]] = []
    now_iso = _utc_now_iso()

    for lk in candidates:
        if lk.sha256 in existing_shas:
            skipped.append({"look_id": lk.id, "reason": "already_in_item_assets"})
            continue
        notes = lk.curation_notes or ""
        if any(k in notes for k in NON_APPAREL_KEYWORDS):
            skipped.append({"look_id": lk.id, "reason": "non_apparel"})
            continue
        if not include_multi_item and any(k in notes for k in MULTI_ITEM_OUTFIT_KEYWORDS):
            skipped.append({"look_id": lk.id, "reason": "multi_item_or_text_overlay"})
            continue
        category = _infer_category(notes)
        if not category:
            skipped.append({"look_id": lk.id, "reason": "unknown_category"})
            continue

        item_id = f"item-{lk.id}"
        if item_id in existing_ids:
            seq = get_max_seq_for_prefix("item_assets", f"item-{lk.brand_slug}-{lk.season}", db_path) + 1
            item_id = f"item-{lk.brand_slug}-{lk.season}-{seq:03d}"

        product_name = _clean_product_name(notes, f"{lk.brand} {category}")
        led = ledger.get(lk.sha256) if ledger.get(lk.sha256, {}).get("domain") == "items" else {}

        rec = ItemAssetRecord(
            id=item_id,
            product_name=product_name,
            category=category,  # type: ignore[arg-type]
            brand=lk.brand,
            brand_slug=lk.brand_slug,
            season=lk.season,
            source_look_id=lk.id,
            source_look_sha256=lk.sha256,
            tags=list(lk.tags),
            dominant_colors=list(lk.dominant_colors),
            color_families=list(lk.color_families),
            image_path=lk.image_path,
            image_url=lk.image_url,
            thumb_path=lk.thumb_path,
            thumb_url=lk.thumb_url,
            original_image_url=lk.original_image_url,
            source_page_url=lk.source_page_url,
            product_url=lk.source_page_url,
            source=f"rescued_from_looks:{lk.source}",
            license_note="",
            width=lk.width,
            height=lk.height,
            aspect_ratio=lk.aspect_ratio,
            file_size_bytes=lk.file_size_bytes,
            sha256=lk.sha256,
            dhash=lk.dhash,
            snapshot_at=now_iso,
            curation_status=led.get("curation_status", "unreviewed"),
            item_shot_type=led.get("item_shot_type", "unknown"),
            color_cast=led.get("color_cast", "unknown"),
            color_reliable=led.get("color_reliable"),
            fact_verified=bool(led.get("fact_verified", False)),
            reject_reason=led.get("reject_reason", ""),
            quality_score=led.get("quality_score"),
            curation_notes=led.get("curation_notes", ""),
            curated_at=led.get("curated_at"),
            curated_by=led.get("curated_by", ""),
            downstream_refs=led.get("downstream_refs", {}),
        )
        imported.append(rec)
        existing_shas.add(lk.sha256)
        existing_ids.add(item_id)

    if not dry_run and imported:
        insert_item_assets(imported, db_path)
        export_domain_snapshots(db_path)

    return {
        "dry_run": dry_run,
        "candidates_total": len(candidates),
        "imported_count": len(imported),
        "skipped_count": len(skipped),
        "imported_ids": [r.id for r in imported],
        "skipped": skipped,
    }


def crop_item_from_look(
    look_id: str,
    bbox: Sequence[int],
    *,
    category: str,
    product_name: str,
    materials_raw: str = "",
    color_name_raw: str = "",
    db_path: Path = DB_PATH,
    data_dir: Path = DATA_DIR,
    images_dir: Path = IMAGES_DIR,
    thumbs_dir: Path = THUMBS_DIR,
) -> ItemAssetRecord:
    """Crop a single garment from an existing Look image into DATA/data/images/items/ and register in item_assets."""
    if category not in VISIBLE_CATEGORIES:
        raise ValueError(f"Invalid category: {category}; expected one of {VISIBLE_CATEGORIES}")
    if len(bbox) != 4:
        raise ValueError("bbox must have 4 integers: x1, y1, x2, y2")
    x1, y1, x2, y2 = (int(v) for v in bbox)
    if x2 <= x1 or y2 <= y1:
        raise ValueError(f"Invalid bbox coordinates: {bbox}")

    lk = get_look_by_id(look_id, db_path)
    if lk is None:
        raise ValueError(f"Look not found: {look_id}")
    src_img_path = data_dir / lk.image_path
    if not src_img_path.exists():
        raise FileNotFoundError(f"Source look image missing: {src_img_path}")

    with Image.open(src_img_path) as img:
        rgb = img.convert("RGB")
        w, h = rgb.size
        cx1, cy1 = max(0, x1), max(0, y1)
        cx2, cy2 = min(w, x2), min(h, y2)
        if cx2 <= cx1 or cy2 <= cy1:
            raise ValueError(f"Crop box {(x1, y1, x2, y2)} out of bounds for image {w}x{h}")
        cropped = rgb.crop((cx1, cy1, cx2, cy2))

    prefix = f"item-crop-{lk.id}"
    seq = get_max_seq_for_prefix("item_assets", prefix, db_path) + 1
    item_id = f"{prefix}-{seq:02d}"

    rel_img = f"images/items/{lk.brand_slug}/{lk.season}/{item_id}.jpg"
    rel_thumb = f"thumbs/items/{lk.brand_slug}/{lk.season}/{item_id}.jpg"
    out_img = data_dir / rel_img
    out_thumb = data_dir / rel_thumb
    out_img.parent.mkdir(parents=True, exist_ok=True)
    out_thumb.parent.mkdir(parents=True, exist_ok=True)

    cropped.save(out_img, format="JPEG", quality=92, optimize=True)
    thumb = cropped.copy()
    thumb.thumbnail((480, 720))
    thumb.save(out_thumb, format="JPEG", quality=85, optimize=True)

    raw_bytes = out_img.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    dhash = compute_dhash(cropped)
    dom_colors, color_fams = extract_colors(cropped)
    cw, ch = cropped.size

    rec = ItemAssetRecord(
        id=item_id,
        product_name=product_name.strip(),
        category=category,  # type: ignore[arg-type]
        brand=lk.brand,
        brand_slug=lk.brand_slug,
        season=lk.season,
        materials_raw=materials_raw.strip(),
        color_name_raw=color_name_raw.strip(),
        product_url=lk.source_page_url,
        source_look_id=lk.id,
        source_look_sha256=lk.sha256,
        crop_bbox=[cx1, cy1, cx2, cy2],
        dominant_colors=dom_colors,
        color_families=color_fams,
        image_path=rel_img,
        image_url=f"/static/{rel_img}",
        thumb_path=rel_thumb,
        thumb_url=f"/static/{rel_thumb}",
        original_image_url=lk.original_image_url,
        source_page_url=lk.source_page_url,
        source=f"look_crop:{lk.id}",
        license_note="",
        width=cw,
        height=ch,
        aspect_ratio=round(cw / ch, 4),
        file_size_bytes=len(raw_bytes),
        sha256=sha256,
        dhash=dhash,
        snapshot_at=_utc_now_iso(),
        curation_status="unreviewed",
        item_shot_type="look_crop",
    )
    insert_item_assets([rec], db_path)
    # 快照写到 data_dir 下（默认就是 DATA/data/）；测试传临时目录时不会覆盖真实快照
    export_domain_snapshots(
        db_path,
        items_path=data_dir / "items_snapshot.json",
        home_path=data_dir / "home_snapshot.json",
        arch_path=data_dir / "arch_snapshot.json",
        concepts_path=data_dir / "concepts_snapshot.json",
        persons_path=data_dir / "persons_snapshot.json",
    )
    return rec


def main() -> None:
    parser = argparse.ArgumentParser(description="DATA Single-Item Asset Ingestion (rescue flatlays / crop from looks)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_rescue = sub.add_parser("rescue-flatlays", help="Import existing flatlay_product looks into item_assets (incremental)")
    p_rescue.add_argument("--dry-run", action="store_true")
    p_rescue.add_argument("--include-multi-item", action="store_true")
    p_rescue.add_argument("--no-sync", action="store_true")

    p_crop = sub.add_parser("crop-from-look", help="Crop a single garment from an existing Look image into item_assets")
    p_crop.add_argument("--look-id", required=True)
    p_crop.add_argument("--bbox", required=True, help="x1,y1,x2,y2 pixel coordinates")
    p_crop.add_argument("--category", required=True, choices=list(VISIBLE_CATEGORIES))
    p_crop.add_argument("--product-name", required=True)
    p_crop.add_argument("--materials-raw", default="")
    p_crop.add_argument("--color-name-raw", default="")
    p_crop.add_argument("--no-sync", action="store_true")

    args = parser.parse_args()
    if args.cmd == "rescue-flatlays":
        res = rescue_flatlays_from_looks(
            include_multi_item=args.include_multi_item,
            dry_run=args.dry_run,
        )
        if not args.dry_run and res["imported_count"] > 0:
            append_wiki_log(
                "ingest-items:rescue-flatlays",
                f"从既有 flatlay_product 盘活 {res['imported_count']} 条单品图（跳过 {res['skipped_count']} 条，状态 unreviewed 待质检）",
                ["ids=" + ", ".join(res["imported_ids"][:12])],
            )
            if not args.no_sync:
                sync_wiki()
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        coords = [int(x.strip()) for x in args.bbox.split(",")]
        rec = crop_item_from_look(
            args.look_id,
            coords,
            category=args.category,
            product_name=args.product_name,
            materials_raw=args.materials_raw,
            color_name_raw=args.color_name_raw,
        )
        append_wiki_log(
            "ingest-items:crop-from-look",
            f"从 {args.look_id} 裁剪单品 {rec.id}（{rec.category} · {rec.product_name}）",
        )
        if not args.no_sync:
            sync_wiki()
        print(json.dumps(rec.model_dump(), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
