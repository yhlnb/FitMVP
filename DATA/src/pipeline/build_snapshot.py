from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import shutil
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from PIL import Image, ImageOps

from src.collectors.adapters import COLLECTOR_REGISTRY
from src.collectors.base import CandidateLook, PoliteHttpClient
from src.config import (
    BRAND_MAP,
    CURATION_LEDGER_PATH,
    DATA_DIR,
    DB_PATH,
    DHASH_MAX_DISTANCE,
    IMAGES_DIR,
    JSON_SNAPSHOT_PATH,
    MANIFEST_PATH,
    MAX_ASPECT_RATIO,
    MIN_ASPECT_RATIO,
    MIN_LONG_EDGE,
    MIN_SHORT_EDGE,
    PROBE_REPORT_PATH,
    TARGET_TOTAL_LOOKS,
    THUMB_QUALITY,
    THUMB_WIDTH,
    THUMBS_DIR,
)
from src.db import (
    apply_curation_ledger_to_record,
    export_json_snapshot,
    get_max_seq_by_brand_season,
    init_db,
    insert_looks,
    load_all_looks,
    load_curation_ledger,
    reset_db,
    sync_ledger_from_db,
)
from src.models import LookRecord
from src.pipeline.color_tagger import compute_dhash, extract_colors, hamming_distance
from src.pipeline.prefilter import analyze_image_signals


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_") or "unknown"


def _download_bytes(client: PoliteHttpClient, url: str, referer: str) -> Tuple[Optional[bytes], Optional[str]]:
    if url.startswith("file://"):
        local_path = Path(urlparse(url).path)
        if local_path.exists():
            return local_path.read_bytes(), None
        return None, "local_file_missing"

    resp, err = client.get(url, check_robots=False, referer=referer)
    if err or resp is None:
        return None, err or "download_failed"
    ctype = (resp.headers.get("content-type") or "").lower()
    if "image" not in ctype and "octet-stream" not in ctype:
        return None, f"not_image:{ctype[:40]}"
    if len(resp.content) < 8 * 1024:
        return None, "too_small_bytes"
    return resp.content, None


def _process_candidate(
    client: PoliteHttpClient,
    cand: CandidateLook,
    *,
    portrait_only: bool = True,
    skip_bw: bool = True,
    skip_dark_low_key: bool = False,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    raw, err = _download_bytes(client, cand.image_url, cand.source_page_url)
    if err or raw is None:
        return None, err or "download_failed"

    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
        orig_fmt = (img.format or "").upper()
        img = ImageOps.exif_transpose(img)
    except Exception:
        return None, "invalid_image"

    w, h = img.size
    long_edge = max(w, h)
    short_edge = min(w, h)
    aspect = round(w / h, 3) if h > 0 else 0.0

    if long_edge < MIN_LONG_EDGE or short_edge < MIN_SHORT_EDGE:
        return None, f"low_res:{w}x{h}"
    if aspect > MAX_ASPECT_RATIO or aspect < MIN_ASPECT_RATIO:
        return None, f"bad_aspect:{aspect}"

    signals = analyze_image_signals(img)
    if portrait_only and not signals.is_portrait:
        return None, f"non_portrait:{aspect}"
    if skip_bw and signals.is_grayscale:
        return None, f"grayscale:{signals.channel_diff}"
    if skip_dark_low_key and signals.is_dark_low_key:
        return None, f"dark_low_key:{signals.mean_luma}"

    # Normalize stored original to true JPEG so file extension and Content-Type always match universally
    if orig_fmt == "JPEG":
        out_raw = raw
    else:
        jpg_buf = io.BytesIO()
        img.convert("RGB").save(jpg_buf, format="JPEG", quality=92, optimize=True)
        out_raw = jpg_buf.getvalue()
    ext = "jpg"

    sha256 = hashlib.sha256(out_raw).hexdigest()
    dhash = compute_dhash(img)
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

    return (
        {
            "candidate": cand,
            "raw": out_raw,
            "ext": ext,
            "thumb_bytes": thumb_buf.getvalue(),
            "width": w,
            "height": h,
            "aspect_ratio": aspect,
            "file_size_bytes": len(out_raw),
            "sha256": sha256,
            "dhash": dhash,
            "dominant_colors": dominant_colors,
            "color_families": color_families,
        },
        None,
    )


def build_snapshot(
    *,
    target_total: int = TARGET_TOTAL_LOOKS,
    per_brand_cap: int = 85,
    brands: Optional[List[str]] = None,
    workers: int = 10,
    mode: str = "incremental",
    portrait_only: bool = True,
    skip_bw: bool = True,
    skip_dark_low_key: bool = False,
) -> Dict[str, Any]:
    if mode not in ("incremental", "rebuild"):
        raise ValueError(f"Unsupported build mode: {mode} (expected 'incremental' or 'rebuild')")

    snapshot_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    selected_slugs = brands or list(COLLECTOR_REGISTRY.keys())

    # Always snapshot existing curation metadata to sha256-keyed ledger before any build
    if DB_PATH.exists():
        sync_ledger_from_db(DB_PATH, CURATION_LEDGER_PATH)
    curation_ledger = load_curation_ledger(CURATION_LEDGER_PATH)

    existing_records: List[LookRecord] = []
    seen_sha256: Set[str] = set()
    seen_dhashes: List[str] = []
    brand_seq: Counter[Tuple[str, str]] = Counter()
    accepted_by_brand: Counter[str] = Counter()

    if mode == "incremental" and DB_PATH.exists():
        init_db(DB_PATH)
        existing_records = load_all_looks(DB_PATH)
        for rec in existing_records:
            seen_sha256.add(rec.sha256)
            seen_dhashes.append(rec.dhash)
            accepted_by_brand[rec.brand_slug] += 1
        brand_seq.update(get_max_seq_by_brand_season(DB_PATH))
        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
        THUMBS_DIR.mkdir(parents=True, exist_ok=True)
    else:
        reset_db(DB_PATH)
        if IMAGES_DIR.exists():
            shutil.rmtree(IMAGES_DIR)
        if THUMBS_DIR.exists():
            shutil.rmtree(THUMBS_DIR)
        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
        THUMBS_DIR.mkdir(parents=True, exist_ok=True)

    all_candidates_by_brand: Dict[str, List[CandidateLook]] = {}
    discovery_counts: Dict[str, int] = {}

    print(
        f"=== Discovering lookbook candidates across {len(selected_slugs)} brands "
        f"(mode={mode}, existing={len(existing_records)}) ===",
        flush=True,
    )
    with PoliteHttpClient(min_interval=0.35, timeout=12.0, max_retries=1) as client:
        for slug in selected_slugs:
            fn = COLLECTOR_REGISTRY.get(slug)
            spec = BRAND_MAP.get(slug)
            if fn is None or spec is None:
                continue
            try:
                cands = fn(client, spec)
            except Exception as exc:
                print(f"[WARN] {spec.name} discovery failed: {exc}", flush=True)
                cands = []
            seen_u: Set[str] = set()
            uniq_cands: List[CandidateLook] = []
            for c in cands:
                if c.image_url not in seen_u:
                    seen_u.add(c.image_url)
                    uniq_cands.append(c)
            all_candidates_by_brand[slug] = uniq_cands
            discovery_counts[spec.name] = len(uniq_cands)
            print(f"  {spec.name:18s}: {len(uniq_cands):3d} candidate image URLs", flush=True)

        # Interleave candidates round-robin across brands for balanced coverage & multi-host throughput
        interleaved: List[CandidateLook] = []
        max_len = max((len(v) for v in all_candidates_by_brand.values()), default=0)
        for idx in range(max_len):
            for slug in selected_slugs:
                lst = all_candidates_by_brand.get(slug, [])
                if idx < len(lst):
                    interleaved.append(lst[idx])

        print(
            f"\n=== Streaming download & curation from {len(interleaved)} candidates "
            f"(mode={mode}, target >= {target_total}, cap={per_brand_cap}/brand, workers={workers}) ===",
            flush=True,
        )

        new_records: List[LookRecord] = []
        rejected_reasons: Counter[str] = Counter()

        desired_ceiling = max(target_total + 35, int(target_total * 1.08))
        max_in_flight = workers * 2
        cursor = 0
        in_flight: Set[Future[Tuple[Optional[Dict[str, Any]], Optional[str]]]] = set()

        def submit_next(pool: ThreadPoolExecutor) -> bool:
            nonlocal cursor
            while cursor < len(interleaved):
                cand = interleaved[cursor]
                cursor += 1
                spec = BRAND_MAP[cand.brand_slug]
                cap = min(per_brand_cap, max(spec.target_quota, 75))
                if accepted_by_brand[cand.brand_slug] >= cap:
                    continue
                in_flight.add(
                    pool.submit(
                        _process_candidate,
                        client,
                        cand,
                        portrait_only=portrait_only,
                        skip_bw=skip_bw,
                        skip_dark_low_key=skip_dark_low_key,
                    )
                )
                return True
            return False

        with ThreadPoolExecutor(max_workers=workers) as pool:
            while len(in_flight) < max_in_flight and submit_next(pool):
                pass

            while in_flight:
                done, in_flight = wait(in_flight, return_when=FIRST_COMPLETED)
                for fut in done:
                    res, err = fut.result()
                    if err or res is None:
                        bucket = (err or "error").split(":")[0]
                        rejected_reasons[bucket] += 1
                        continue

                    cand: CandidateLook = res["candidate"]
                    spec = BRAND_MAP[cand.brand_slug]
                    cap = min(per_brand_cap, max(spec.target_quota, 75))
                    if accepted_by_brand[cand.brand_slug] >= cap:
                        continue
                    if len(existing_records) + len(new_records) >= desired_ceiling:
                        continue

                    sha = res["sha256"]
                    if sha in seen_sha256:
                        rejected_reasons["dup_sha256"] += 1
                        continue

                    dh = res["dhash"]
                    if any(hamming_distance(dh, prev) <= DHASH_MAX_DISTANCE for prev in seen_dhashes):
                        rejected_reasons["dup_perceptual"] += 1
                        continue

                    seen_sha256.add(sha)
                    seen_dhashes.append(dh)

                    season_slug = _slugify(cand.season)
                    brand_seq[(cand.brand_slug, season_slug)] += 1
                    seq_num = brand_seq[(cand.brand_slug, season_slug)]
                    look_id = f"{cand.brand_slug}-{season_slug}-{seq_num:03d}"

                    rel_img = f"images/{cand.brand_slug}/{season_slug}/{look_id}.{res['ext']}"
                    rel_thumb = f"thumbs/{cand.brand_slug}/{season_slug}/{look_id}.webp"

                    abs_img = DATA_DIR / rel_img
                    abs_thumb = DATA_DIR / rel_thumb
                    abs_img.parent.mkdir(parents=True, exist_ok=True)
                    abs_thumb.parent.mkdir(parents=True, exist_ok=True)
                    abs_img.write_bytes(res["raw"])
                    abs_thumb.write_bytes(res["thumb_bytes"])

                    merged_tags: List[str] = []
                    for t in (
                        list(spec.base_tags)
                        + [cand.season.lower()]
                        + list(cand.extra_tags)
                        + list(res["color_families"])
                    ):
                        t_clean = _slugify(t)
                        if t_clean and t_clean not in merged_tags:
                            merged_tags.append(t_clean)

                    rec = LookRecord(
                        id=look_id,
                        brand=cand.brand,
                        brand_slug=cand.brand_slug,
                        source=cand.source,
                        season=cand.season,
                        collection=cand.collection,
                        look_number=cand.look_number,
                        gender=cand.gender,
                        styles=list(spec.styles),
                        tags=merged_tags,
                        dominant_colors=res["dominant_colors"],
                        color_families=res["color_families"],
                        image_path=rel_img,
                        image_url=f"/{rel_img}",
                        thumb_path=rel_thumb,
                        thumb_url=f"/{rel_thumb}",
                        original_image_url=cand.image_url,
                        source_page_url=cand.source_page_url,
                        width=res["width"],
                        height=res["height"],
                        aspect_ratio=res["aspect_ratio"],
                        file_size_bytes=res["file_size_bytes"],
                        sha256=sha,
                        dhash=dh,
                        snapshot_at=snapshot_at,
                    )
                    # Re-attach any previously curated decision keyed by sha256
                    rec = apply_curation_ledger_to_record(rec, curation_ledger)
                    new_records.append(rec)
                    accepted_by_brand[cand.brand_slug] += 1

                    total_now = len(existing_records) + len(new_records)
                    if total_now % 25 == 0:
                        print(
                            f"  [progress] total={total_now:3d}/{desired_ceiling} (+{len(new_records)} new) | "
                            f"brands={len(accepted_by_brand):2d} | rejected={sum(rejected_reasons.values()):3d}",
                            flush=True,
                        )

                if len(existing_records) + len(new_records) >= desired_ceiling:
                    for pending_fut in in_flight:
                        pending_fut.cancel()
                    break

                while len(in_flight) < max_in_flight and submit_next(pool):
                    pass

    inserted_new = insert_looks(new_records, DB_PATH)
    sync_ledger_from_db(DB_PATH, CURATION_LEDGER_PATH)
    exported = export_json_snapshot(DB_PATH, JSON_SNAPSHOT_PATH)

    skipped_brands: List[Dict[str, Any]] = []
    if PROBE_REPORT_PATH.exists():
        probe_data = json.loads(PROBE_REPORT_PATH.read_text(encoding="utf-8"))
        for entry in probe_data:
            if entry.get("status") != "accessible":
                skipped_brands.append(
                    {
                        "brand": entry["name"],
                        "status": entry["status"],
                        "notes": entry.get("notes", []),
                    }
                )

    all_records_after = load_all_looks(DB_PATH)
    brand_counts: Counter[str] = Counter(r.brand for r in all_records_after)
    manifest = {
        "snapshot_at": snapshot_at,
        "mode": mode,
        "target_total": target_total,
        "total_looks": len(all_records_after),
        "new_looks_added": inserted_new,
        "exported_json_count": exported,
        "brands_included": len(brand_counts),
        "by_brand": dict(brand_counts.most_common()),
        "discovered_candidates_by_brand": discovery_counts,
        "rejected_summary": dict(rejected_reasons.most_common()),
        "skipped_brands_from_probe": skipped_brands,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== Snapshot Build Complete ===", flush=True)
    print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Build or incrementally expand minimalist fashion lookbook snapshot.")
    parser.add_argument(
        "--mode",
        choices=["incremental", "rebuild"],
        default="incremental",
        help="incremental (default, zero ID drift) or rebuild (wipes and re-attaches curation by sha256)",
    )
    parser.add_argument("--target", type=int, default=TARGET_TOTAL_LOOKS, help="Target minimum looks (default 500)")
    parser.add_argument("--per-brand-cap", type=int, default=85, help="Max looks per brand")
    parser.add_argument("--brands", nargs="*", help="Optional brand_slug list to collect")
    parser.add_argument("--workers", type=int, default=10, help="Concurrent download workers across hosts")
    parser.add_argument(
        "--allow-landscape",
        action="store_true",
        help="Disable default portrait-only aspect gate (ar <= 1.05)",
    )
    parser.add_argument(
        "--allow-bw",
        action="store_true",
        help="Allow monochrome/B&W photos (skipped by default since color_reliable=false)",
    )
    parser.add_argument(
        "--skip-dark-low-key",
        action="store_true",
        help="Also drop extreme dark-background runway photos (mean_luma <= 38 & dark_ratio >= 0.55)",
    )
    args = parser.parse_args()
    build_snapshot(
        target_total=args.target,
        per_brand_cap=args.per_brand_cap,
        brands=args.brands,
        workers=args.workers,
        mode=args.mode,
        portrait_only=not args.allow_landscape,
        skip_bw=not args.allow_bw,
        skip_dark_low_key=args.skip_dark_low_key,
    )


if __name__ == "__main__":
    main()
