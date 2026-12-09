from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from PIL import Image, ImageOps

from src.collectors.base import PoliteHttpClient
from src.config import (
    DATA_DIR,
    DB_PATH,
    DHASH_MAX_DISTANCE,
    DOMAIN_CURATION_LEDGER_PATH,
    DOMAIN_MAX_ASPECT_RATIO,
    DOMAIN_MIN_ASPECT_RATIO,
    DOMAIN_MIN_LONG_EDGE,
    DOMAIN_MIN_SHORT_EDGE,
    THUMB_QUALITY,
    THUMB_WIDTH,
)
from src.domain_db import (
    compute_canonical_sha256,
    export_domain_snapshots,
    get_max_seq_for_prefix,
    insert_arch_assets,
    insert_concept_assets,
    insert_home_assets,
    insert_person_assets,
    load_all_arch,
    load_all_concepts,
    load_all_home,
    load_all_persons,
    load_domain_ledger,
    sync_domain_ledger_from_db,
)
from src.domain_models import (
    ArchAssetRecord,
    BookSource,
    ConceptAssetRecord,
    HomeAssetRecord,
    PersonAssetRecord,
)
from src.pipeline.color_tagger import compute_dhash, extract_colors, hamming_distance


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (value or "").lower()).strip("_") or "unknown"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _process_image_bytes(raw: bytes) -> Dict[str, Any]:
    """Validate resolution/aspect, convert to standard JPEG + WebP thumb, and compute sha256/dhash/colors."""
    img = Image.open(io.BytesIO(raw))
    img.load()
    orig_fmt = (img.format or "").upper()
    img = ImageOps.exif_transpose(img)
    w, h = img.size
    long_edge, short_edge = max(w, h), min(w, h)
    aspect = round(w / h, 3) if h > 0 else 0.0
    if long_edge < DOMAIN_MIN_LONG_EDGE or short_edge < DOMAIN_MIN_SHORT_EDGE:
        raise ValueError(f"low_res:{w}x{h}")
    if aspect > DOMAIN_MAX_ASPECT_RATIO or aspect < DOMAIN_MIN_ASPECT_RATIO:
        raise ValueError(f"bad_aspect:{aspect}")

    if orig_fmt == "JPEG":
        out_raw = raw
    else:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=92, optimize=True)
        out_raw = buf.getvalue()

    sha = hashlib.sha256(out_raw).hexdigest()
    dh = compute_dhash(img)
    dominant_colors, color_families = extract_colors(img)

    thumb_img = img.convert("RGB")
    if thumb_img.width > THUMB_WIDTH:
        ratio = THUMB_WIDTH / thumb_img.width
        thumb_img = thumb_img.resize(
            (THUMB_WIDTH, max(1, int(thumb_img.height * ratio))),
            Image.Resampling.LANCZOS,
        )
    tbuf = io.BytesIO()
    thumb_img.save(tbuf, format="WEBP", quality=THUMB_QUALITY, method=4)

    return {
        "jpeg_bytes": out_raw,
        "thumb_bytes": tbuf.getvalue(),
        "width": w,
        "height": h,
        "aspect_ratio": aspect,
        "file_size_bytes": len(out_raw),
        "sha256": sha,
        "dhash": dh,
        "dominant_colors": dominant_colors,
        "color_families": color_families,
    }


def _fetch_image_bytes(
    item: Dict[str, Any],
    client: PoliteHttpClient,
) -> tuple[Optional[bytes], Optional[str]]:
    local_file = item.get("local_image_path")
    if local_file:
        p = Path(local_file)
        if not p.exists():
            return None, "missing_local_file"
        return p.read_bytes(), None

    url = str(item.get("image_url") or item.get("original_image_url") or "").strip()
    if not url:
        return None, "missing_image_url"
    resp, err = client.get(url, check_robots=True, referer=item.get("source_page_url"))
    if err or resp is None:
        return None, err or "fetch_failed"
    return resp.content, None


def ingest_visual_domain(
    domain: str,
    entries: List[Dict[str, Any]],
    *,
    db_path: Path = DB_PATH,
    data_dir: Path = DATA_DIR,
    ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
    export_snapshots: bool = True,
) -> Dict[str, Any]:
    """Incrementally collect public home/arch images with polite HTTP, sha256/dhash dedup, and zero ID drift."""
    if domain not in ("home", "arch"):
        raise ValueError(f"Expected 'home' or 'arch', got: {domain}")

    existing = load_all_home(db_path) if domain == "home" else load_all_arch(db_path)
    seen_sha = {r.sha256 for r in existing}
    seen_dhash = [r.dhash for r in existing]
    seen_titles = {(r.title.strip().lower(), getattr(r, "brand_slug", getattr(r, "architect_slug", ""))) for r in existing}
    ledger = load_domain_ledger(ledger_path)

    table = "home_assets" if domain == "home" else "arch_assets"
    seq_cache: Dict[str, int] = {}
    snapshot_at = _utc_now_iso()
    inserted_ids: List[str] = []
    skipped: Counter[str] = Counter()
    errors: List[Dict[str, str]] = []

    home_batch: List[HomeAssetRecord] = []
    arch_batch: List[ArchAssetRecord] = []

    with PoliteHttpClient() as client:
        for entry in entries:
            title = str(entry.get("title") or "").strip()
            if not title:
                skipped["missing_title"] += 1
                continue

            group_slug = _slugify(
                entry.get("brand_slug") or entry.get("brand") or entry.get("designer") or "curated"
                if domain == "home"
                else entry.get("architect_slug") or entry.get("architect") or "curated"
            )
            if (title.lower(), group_slug) in seen_titles and not entry.get("allow_duplicate_title"):
                skipped["dup_title"] += 1
                continue

            raw, err = _fetch_image_bytes(entry, client)
            if err or raw is None:
                skipped[f"fetch:{err}"] += 1
                errors.append({"title": title, "error": str(err)})
                continue

            try:
                proc = _process_image_bytes(raw)
            except Exception as exc:
                skipped[f"img:{exc}"] += 1
                errors.append({"title": title, "error": str(exc)})
                continue

            if proc["sha256"] in seen_sha:
                skipped["dup_sha256"] += 1
                continue
            if any(hamming_distance(proc["dhash"], prev) <= DHASH_MAX_DISTANCE for prev in seen_dhash):
                skipped["dup_perceptual"] += 1
                continue

            prefix = f"{domain}-{group_slug}"
            if prefix not in seq_cache:
                seq_cache[prefix] = get_max_seq_for_prefix(table, prefix, db_path)
            seq_cache[prefix] += 1
            rec_id = f"{prefix}-{seq_cache[prefix]:03d}"

            rel_img = f"images/{domain}/{group_slug}/{rec_id}.jpg"
            rel_thumb = f"thumbs/{domain}/{group_slug}/{rec_id}.webp"
            abs_img = data_dir / rel_img
            abs_thumb = data_dir / rel_thumb
            abs_img.parent.mkdir(parents=True, exist_ok=True)
            abs_thumb.parent.mkdir(parents=True, exist_ok=True)
            abs_img.write_bytes(proc["jpeg_bytes"])
            abs_thumb.write_bytes(proc["thumb_bytes"])

            seen_sha.add(proc["sha256"])
            seen_dhash.append(proc["dhash"])
            seen_titles.add((title.lower(), group_slug))

            orig_url = str(entry.get("original_image_url") or entry.get("image_url") or f"file://{entry.get('local_image_path', '')}")
            source_page = str(entry.get("source_page_url") or orig_url)
            ledger_entry = ledger.get(proc["sha256"], {})

            if domain == "home":
                rec = HomeAssetRecord(
                    id=rec_id,
                    title=title,
                    title_en=str(entry.get("title_en") or ""),
                    home_category=entry.get("home_category") or "furniture",
                    designer=str(entry.get("designer") or ""),
                    brand=str(entry.get("brand") or ""),
                    brand_slug=group_slug,
                    materials=list(entry.get("materials") or []),
                    year=entry.get("year"),
                    origin_country=str(entry.get("origin_country") or ""),
                    dimensions_spec=str(entry.get("dimensions_spec") or ""),
                    tags=list(entry.get("tags") or []),
                    dominant_colors=proc["dominant_colors"],
                    color_families=proc["color_families"],
                    image_path=rel_img,
                    image_url=f"/{rel_img}",
                    thumb_path=rel_thumb,
                    thumb_url=f"/{rel_thumb}",
                    original_image_url=orig_url,
                    source_page_url=source_page,
                    source=str(entry.get("source") or "public_web"),
                    license_note=str(entry.get("license_note") or ""),
                    width=proc["width"],
                    height=proc["height"],
                    aspect_ratio=proc["aspect_ratio"],
                    file_size_bytes=proc["file_size_bytes"],
                    sha256=proc["sha256"],
                    dhash=proc["dhash"],
                    snapshot_at=snapshot_at,
                    curation_status=ledger_entry.get("curation_status", "unreviewed"),
                    shot_type=ledger_entry.get("shot_type", "unknown"),
                    color_cast=ledger_entry.get("color_cast", "unknown"),
                    color_reliable=ledger_entry.get("color_reliable"),
                    fact_verified=bool(ledger_entry.get("fact_verified", False)),
                    reject_reason=ledger_entry.get("reject_reason", ""),
                    quality_score=ledger_entry.get("quality_score"),
                    curation_notes=ledger_entry.get("curation_notes", ""),
                    curated_at=ledger_entry.get("curated_at"),
                    curated_by=ledger_entry.get("curated_by", ""),
                    downstream_refs=ledger_entry.get("downstream_refs", {}),
                )
                home_batch.append(rec)
            else:
                rec = ArchAssetRecord(
                    id=rec_id,
                    title=title,
                    title_en=str(entry.get("title_en") or ""),
                    architect=str(entry.get("architect") or "Unknown"),
                    architect_slug=group_slug,
                    location_city=str(entry.get("location_city") or ""),
                    location_country=str(entry.get("location_country") or ""),
                    building_type=entry.get("building_type") or "other",
                    materials=list(entry.get("materials") or []),
                    year_completed=entry.get("year_completed"),
                    tags=list(entry.get("tags") or []),
                    dominant_colors=proc["dominant_colors"],
                    color_families=proc["color_families"],
                    image_path=rel_img,
                    image_url=f"/{rel_img}",
                    thumb_path=rel_thumb,
                    thumb_url=f"/{rel_thumb}",
                    original_image_url=orig_url,
                    source_page_url=source_page,
                    reference_urls=list(entry.get("reference_urls") or []),
                    source=str(entry.get("source") or "public_web"),
                    license_note=str(entry.get("license_note") or ""),
                    width=proc["width"],
                    height=proc["height"],
                    aspect_ratio=proc["aspect_ratio"],
                    file_size_bytes=proc["file_size_bytes"],
                    sha256=proc["sha256"],
                    dhash=proc["dhash"],
                    snapshot_at=snapshot_at,
                    curation_status=ledger_entry.get("curation_status", "unreviewed"),
                    shot_type=ledger_entry.get("shot_type", "unknown"),
                    color_cast=ledger_entry.get("color_cast", "unknown"),
                    color_reliable=ledger_entry.get("color_reliable"),
                    fact_verified=bool(ledger_entry.get("fact_verified", False)),
                    reject_reason=ledger_entry.get("reject_reason", ""),
                    quality_score=ledger_entry.get("quality_score"),
                    curation_notes=ledger_entry.get("curation_notes", ""),
                    curated_at=ledger_entry.get("curated_at"),
                    curated_by=ledger_entry.get("curated_by", ""),
                    downstream_refs=ledger_entry.get("downstream_refs", {}),
                )
                arch_batch.append(rec)
            inserted_ids.append(rec_id)

    if domain == "home":
        insert_home_assets(home_batch, db_path)
    else:
        insert_arch_assets(arch_batch, db_path)

    sync_domain_ledger_from_db(db_path, ledger_path)
    if export_snapshots:
        export_domain_snapshots(db_path)

    return {
        "domain": domain,
        "submitted": len(entries),
        "imported": len(inserted_ids),
        "imported_ids": inserted_ids,
        "skipped": dict(skipped),
        "errors": errors,
    }


def ingest_concepts(
    entries: List[Dict[str, Any]],
    *,
    db_path: Path = DB_PATH,
    ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
    export_snapshots: bool = True,
) -> Dict[str, Any]:
    """Incrementally ingest book-curated aesthetic & philosophical concepts (default unreviewed)."""
    existing = {r.id: r for r in load_all_concepts(db_path)}
    existing_shas = {r.sha256 for r in existing.values()}
    ledger = load_domain_ledger(ledger_path)
    snapshot_at = _utc_now_iso()

    batch: List[ConceptAssetRecord] = []
    skipped: Counter[str] = Counter()

    for entry in entries:
        kind = str(entry.get("concept_kind") or "").strip()
        title = str(entry.get("title") or "").strip()
        if kind not in ("aesthetic", "idea") or not title:
            skipped["invalid_entry"] += 1
            continue
        slug = _slugify(entry.get("slug") or (entry.get("aliases")[0] if entry.get("aliases") else title))
        prefix = "aes" if kind == "aesthetic" else "idea"
        rec_id = str(entry.get("id") or f"{prefix}-{slug}")
        sha = compute_canonical_sha256("concept", kind, rec_id)
        if rec_id in existing or sha in existing_shas:
            skipped["duplicate"] += 1
            continue

        books = [BookSource(**b) for b in (entry.get("source_books") or [])]
        l_ent = ledger.get(sha, {})
        rec = ConceptAssetRecord(
            id=rec_id,
            concept_kind=kind,  # type: ignore[arg-type]
            title=title,
            aliases=list(entry.get("aliases") or []),
            tag_aliases=list(entry.get("tag_aliases") or []),
            origin_era=str(entry.get("origin_era") or ""),
            origin_region=str(entry.get("origin_region") or ""),
            primary_domains=list(entry.get("primary_domains") or []),
            factual_summary=str(entry.get("factual_summary") or ""),
            domain_manifestations=dict(entry.get("domain_manifestations") or {}),
            source_books=books,
            source_urls=list(entry.get("source_urls") or []),
            source_tier=entry.get("source_tier") or "primary_book",
            related_concept_ids=list(entry.get("related_concept_ids") or []),
            sha256=sha,
            snapshot_at=snapshot_at,
            curation_status=l_ent.get("curation_status", "unreviewed"),
            fact_verified=bool(l_ent.get("fact_verified", False)),
            reject_reason=l_ent.get("reject_reason", ""),
            quality_score=l_ent.get("quality_score"),
            curation_notes=l_ent.get("curation_notes", ""),
            curated_at=l_ent.get("curated_at"),
            curated_by=l_ent.get("curated_by", ""),
            downstream_refs=l_ent.get("downstream_refs", {}),
        )
        batch.append(rec)
        existing_shas.add(sha)

    insert_concept_assets(batch, db_path)
    sync_domain_ledger_from_db(db_path, ledger_path)
    if export_snapshots:
        export_domain_snapshots(db_path)

    return {
        "domain": "concepts",
        "submitted": len(entries),
        "imported": len(batch),
        "imported_ids": [r.id for r in batch],
        "skipped": dict(skipped),
    }


def ingest_persons(
    entries: List[Dict[str, Any]],
    *,
    db_path: Path = DB_PATH,
    ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
    export_snapshots: bool = True,
) -> Dict[str, Any]:
    """Incrementally ingest independent person imagery-anchor records (recommendable=False)."""
    existing = {r.id: r for r in load_all_persons(db_path)}
    existing_shas = {r.sha256 for r in existing.values()}
    ledger = load_domain_ledger(ledger_path)
    snapshot_at = _utc_now_iso()

    batch: List[PersonAssetRecord] = []
    skipped: Counter[str] = Counter()

    for entry in entries:
        name = str(entry.get("name") or "").strip()
        primary_domain = str(entry.get("primary_domain") or "").strip()
        if not name or not primary_domain:
            skipped["invalid_entry"] += 1
            continue
        slug = _slugify(entry.get("slug") or (entry.get("aliases")[0] if entry.get("aliases") else name))
        rec_id = str(entry.get("id") or f"per-{slug}")
        sha = compute_canonical_sha256("person", rec_id)
        if rec_id in existing or sha in existing_shas:
            skipped["duplicate"] += 1
            continue

        books = [BookSource(**b) for b in (entry.get("source_books") or [])]
        l_ent = ledger.get(sha, {})
        rec = PersonAssetRecord(
            id=rec_id,
            name=name,
            aliases=list(entry.get("aliases") or []),
            primary_domain=primary_domain,  # type: ignore[arg-type]
            nationality=str(entry.get("nationality") or ""),
            active_era=str(entry.get("active_era") or ""),
            factual_bio=str(entry.get("factual_bio") or ""),
            notable_works=list(entry.get("notable_works") or []),
            related_concept_ids=list(entry.get("related_concept_ids") or []),
            source_books=books,
            source_urls=list(entry.get("source_urls") or []),
            sha256=sha,
            snapshot_at=snapshot_at,
            curation_status=l_ent.get("curation_status", "unreviewed"),
            fact_verified=bool(l_ent.get("fact_verified", False)),
            reject_reason=l_ent.get("reject_reason", ""),
            quality_score=l_ent.get("quality_score"),
            curation_notes=l_ent.get("curation_notes", ""),
            curated_at=l_ent.get("curated_at"),
            curated_by=l_ent.get("curated_by", ""),
            downstream_refs=l_ent.get("downstream_refs", {}),
        )
        batch.append(rec)
        existing_shas.add(sha)

    insert_person_assets(batch, db_path)
    sync_domain_ledger_from_db(db_path, ledger_path)
    if export_snapshots:
        export_domain_snapshots(db_path)

    return {
        "domain": "persons",
        "submitted": len(entries),
        "imported": len(batch),
        "imported_ids": [r.id for r in batch],
        "skipped": dict(skipped),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Incrementally ingest multi-domain seed records into DATA.")
    parser.add_argument("--domain", required=True, choices=["home", "arch", "concepts", "persons"])
    parser.add_argument("--seed", required=True, type=Path, help="Path to JSON array of seed items")
    args = parser.parse_args()

    entries = json.loads(args.seed.read_text(encoding="utf-8"))
    if not isinstance(entries, list):
        raise SystemExit("Seed JSON must be a JSON array")

    if args.domain in ("home", "arch"):
        res = ingest_visual_domain(args.domain, entries)
    elif args.domain == "concepts":
        res = ingest_concepts(entries)
    else:
        res = ingest_persons(entries)

    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
