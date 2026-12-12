from __future__ import annotations

import csv
import io
import json
import math
import os
import random
import signal
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.config import (
    BANNED_FLUFF_WORDS,
    CURATION_LEDGER_PATH,
    DATA_DIR,
    DB_PATH,
    IMAGES_DIR,
    JSON_SNAPSHOT_PATH,
    READY_CURATION_STATUSES,
    THUMBS_DIR,
)
from src.db import (
    find_looks_by_sha256,
    get_look_by_id,
    load_all_looks,
    update_look_curation,
)
from src.models import (
    CurationUpdateRequest,
    FacetBucket,
    FacetsResponse,
    LookRecord,
    PaginatedLooksResponse,
    StatsResponse,
)
from src.wiki.eval_runner import validate_triage_item
from src.wiki.manager import append_wiki_log, sync_wiki

app = FastAPI(
    title="Minimalist OOTD Lookbook Snapshot & LLM Wiki API",
    description=(
        "Local personal fashion inspiration snapshot, curation triage, and LLM Wiki API "
        "serving as the upstream data asset layer for FitMVP."
    ),
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["*"],
)

IMAGES_DIR.mkdir(parents=True, exist_ok=True)
THUMBS_DIR.mkdir(parents=True, exist_ok=True)
PREVIEW_HTML_PATH = Path(__file__).resolve().parent / "static" / "index.html"
REVIEW_HTML_PATH = Path(__file__).resolve().parent / "static" / "review.html"
HUMAN_REVIEWS_LOG_PATH = DATA_DIR / "human_reviews.jsonl"

app.mount("/images", StaticFiles(directory=str(IMAGES_DIR)), name="images")
app.mount("/thumbs", StaticFiles(directory=str(THUMBS_DIR)), name="thumbs")


def _split_csv(values: Optional[List[str]]) -> List[str]:
    if not values:
        return []
    out: List[str] = []
    for item in values:
        for part in item.split(","):
            cleaned = part.strip().lower()
            if cleaned:
                out.append(cleaned)
    return out


def _filter_looks(
    looks: List[LookRecord],
    *,
    brand: Optional[List[str]] = None,
    source: Optional[List[str]] = None,
    style: Optional[List[str]] = None,
    tag: Optional[List[str]] = None,
    tag_mode: str = "and",
    season: Optional[List[str]] = None,
    gender: Optional[List[str]] = None,
    color: Optional[List[str]] = None,
    status: Optional[List[str]] = None,
    shot_type: Optional[List[str]] = None,
    ready_only: bool = False,
    q: Optional[str] = None,
) -> List[LookRecord]:
    brands = set(_split_csv(brand))
    sources = set(_split_csv(source))
    styles = set(_split_csv(style))
    tags = set(_split_csv(tag))
    seasons = set(_split_csv(season))
    genders = set(_split_csv(gender))
    colors = set(_split_csv(color))
    statuses = set(_split_csv(status))
    shot_types = set(_split_csv(shot_type))
    if ready_only:
        statuses = set(READY_CURATION_STATUSES) if not statuses else (statuses & set(READY_CURATION_STATUSES))
    query = q.strip().lower() if q else ""

    filtered: List[LookRecord] = []
    for item in looks:
        if brands and item.brand.lower() not in brands and item.brand_slug.lower() not in brands:
            continue
        if sources and item.source.lower() not in sources:
            continue
        if seasons and item.season.lower() not in seasons:
            continue
        if genders and item.gender.lower() not in genders:
            continue
        if statuses and item.curation_status.lower() not in statuses:
            continue
        if shot_types and item.shot_type.lower() not in shot_types:
            continue

        item_styles = {s.lower() for s in item.styles}
        if styles and not (styles & item_styles):
            continue

        item_tags = {t.lower() for t in item.tags}
        if tags:
            if tag_mode.lower() == "or":
                if not (tags & item_tags):
                    continue
            else:
                if not tags.issubset(item_tags):
                    continue

        item_colors = {c.lower() for c in item.color_families}
        if colors and not (colors & item_colors):
            continue

        if query:
            haystack = " ".join(
                [
                    item.id,
                    item.sha256[:12],
                    item.brand,
                    item.brand_slug,
                    item.source,
                    item.season,
                    item.collection,
                    item.gender,
                    item.curation_status,
                    item.shot_type,
                    item.reject_reason,
                    item.curation_notes,
                    *item.styles,
                    *item.tags,
                    *item.color_families,
                ]
            ).lower()
            if query not in haystack:
                continue

        filtered.append(item)

    return filtered


def _load_snapshot(db_path: Path = DB_PATH) -> List[LookRecord]:
    return load_all_looks(db_path)


@app.get("/", include_in_schema=False)
def preview_gallery() -> FileResponse:
    return FileResponse(PREVIEW_HTML_PATH)


@app.get("/review", include_in_schema=False)
def human_review_workbench() -> FileResponse:
    return FileResponse(REVIEW_HTML_PATH)


@app.get("/api/v1")
def api_index() -> Dict[str, object]:
    return {
        "name": "Minimalist OOTD Lookbook Snapshot & LLM Wiki API",
        "preview_ui": "/",
        "docs": "/docs",
        "endpoints": {
            "health": "/health",
            "looks": "/api/v1/looks",
            "random_looks": "/api/v1/looks/random",
            "look_detail": "/api/v1/looks/{look_id}",
            "look_by_sha256": "/api/v1/looks/by-sha256/{sha_prefix}",
            "look_curation": "/api/v1/looks/{look_id}/curation",
            "wiki_sync": "/api/v1/wiki/sync",
            "facets": "/api/v1/facets",
            "stats": "/api/v1/stats",
            "domains_stats": "/api/v1/domains/stats",
            "items": "/api/v1/items",
            "home": "/api/v1/home",
            "arch": "/api/v1/arch",
            "concepts": "/api/v1/concepts",
            "persons": "/api/v1/persons",
            "images": "/images/{path}",
            "thumbs": "/thumbs/{path}",
        },
    }


@app.get("/health")
def health() -> Dict[str, object]:
    looks = _load_snapshot()
    ready = sum(1 for r in looks if r.curation_status in READY_CURATION_STATUSES)
    snapshot_at = max((r.snapshot_at for r in looks), default=None)
    return {
        "status": "ok",
        "total_looks": len(looks),
        "ready_looks": ready,
        "snapshot_at": snapshot_at,
    }


@app.get("/api/v1/looks", response_model=PaginatedLooksResponse)
def list_looks(
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    brand: Optional[List[str]] = Query(None, description="Filter by brand name or slug (repeatable or comma-separated)"),
    source: Optional[List[str]] = Query(None, description="Filter by source identifier"),
    style: Optional[List[str]] = Query(None, description="Filter by style (e.g. minimalist, ivy_prep, japanese_clean)"),
    tag: Optional[List[str]] = Query(None, description="Filter by tag"),
    tag_mode: str = Query("and", pattern="^(and|or)$", description="Combine multiple tags with 'and' or 'or'"),
    season: Optional[List[str]] = Query(None, description="Filter by season (e.g. AW25, SS26)"),
    gender: Optional[List[str]] = Query(None, description="Filter by gender (menswear, womenswear, unisex)"),
    color: Optional[List[str]] = Query(None, description="Filter by dominant color family (black, beige, navy, ...)"),
    status: Optional[List[str]] = Query(None, description="Filter by curation_status (unreviewed, approved, featured, rejected, archived)"),
    shot_type: Optional[List[str]] = Query(None, description="Filter by shot_type (full_body, three_quarter, ...)"),
    ready_only: bool = Query(False, description="Shortcut to return only FitMVP-ready (approved + featured) looks"),
    q: Optional[str] = Query(None, description="Full-text search across ID, sha256, brand, collection, tags, curation notes"),
    sort: str = Query("default", pattern="^(default|brand|season|random|score)$", description="Sort order"),
    seed: Optional[int] = Query(None, description="Random seed for stable random pagination"),
) -> PaginatedLooksResponse:
    looks = _load_snapshot()
    filtered = _filter_looks(
        looks,
        brand=brand,
        source=source,
        style=style,
        tag=tag,
        tag_mode=tag_mode,
        season=season,
        gender=gender,
        color=color,
        status=status,
        shot_type=shot_type,
        ready_only=ready_only,
        q=q,
    )

    if sort == "brand":
        filtered.sort(key=lambda r: (r.brand.lower(), r.season.lower(), r.id))
    elif sort == "season":
        filtered.sort(key=lambda r: (r.season.lower(), r.brand.lower(), r.id), reverse=True)
    elif sort == "score":
        filtered.sort(
            key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0), r.id)
        )
    elif sort == "random":
        rng = random.Random(seed if seed is not None else 42)
        rng.shuffle(filtered)

    total = len(filtered)
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    start = (page - 1) * page_size
    end = start + page_size

    return PaginatedLooksResponse(
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
        items=filtered[start:end],
    )


@app.get("/api/v1/looks/random", response_model=List[LookRecord])
def random_looks(
    count: int = Query(10, ge=1, le=50, description="Number of random looks to return"),
    brand: Optional[List[str]] = Query(None),
    source: Optional[List[str]] = Query(None),
    style: Optional[List[str]] = Query(None),
    tag: Optional[List[str]] = Query(None),
    season: Optional[List[str]] = Query(None),
    gender: Optional[List[str]] = Query(None),
    color: Optional[List[str]] = Query(None),
    status: Optional[List[str]] = Query(None),
    shot_type: Optional[List[str]] = Query(None),
    ready_only: bool = Query(False),
    seed: Optional[int] = Query(None),
) -> List[LookRecord]:
    looks = _load_snapshot()
    filtered = _filter_looks(
        looks,
        brand=brand,
        source=source,
        style=style,
        tag=tag,
        season=season,
        gender=gender,
        color=color,
        status=status,
        shot_type=shot_type,
        ready_only=ready_only,
    )
    rng = random.Random(seed)
    if len(filtered) <= count:
        rng.shuffle(filtered)
        return filtered
    return rng.sample(filtered, count)


@app.get("/api/v1/looks/by-sha256/{sha_prefix}", response_model=List[LookRecord])
def lookup_by_sha256(sha_prefix: str) -> List[LookRecord]:
    if len(sha_prefix.strip()) < 6:
        raise HTTPException(status_code=400, detail="sha_prefix must be at least 6 hex characters")
    matches = find_looks_by_sha256(sha_prefix)
    if not matches:
        raise HTTPException(status_code=404, detail=f"No look matching sha256 prefix '{sha_prefix}'")
    return matches


@app.get("/api/v1/looks/{look_id}", response_model=LookRecord)
def get_look(look_id: str) -> LookRecord:
    record = get_look_by_id(look_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Look '{look_id}' not found")
    return record


@app.patch("/api/v1/looks/{look_id}/curation", response_model=LookRecord)
def patch_look_curation(look_id: str, payload: CurationUpdateRequest) -> LookRecord:
    try:
        updated = update_look_curation(
            look_id,
            curation_status=payload.curation_status,
            shot_type=payload.shot_type,
            reject_reason=payload.reject_reason,
            quality_score=payload.quality_score,
            curation_notes=payload.curation_notes,
            curated_by=payload.curated_by or "human_ui",
            downstream_refs=payload.downstream_refs,
            source_context=payload.source_context,
            view_angle=payload.view_angle,
            visible_categories=payload.visible_categories,
            color_reliable=payload.color_reliable,
            color_cast=payload.color_cast,
            db_path=DB_PATH,
            ledger_path=CURATION_LEDGER_PATH,
            json_path=JSON_SNAPSHOT_PATH,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail=f"Look '{look_id}' not found")
    return updated


@app.post("/api/v1/wiki/sync")
def trigger_wiki_sync() -> Dict[str, object]:
    result = sync_wiki()
    append_wiki_log("sync", f"API 触发同步（共 {result['total_looks']} 张，可用 {result['ready_looks']} 张）")
    return result


@app.post("/api/v1/server/shutdown")
def shutdown_local_server() -> Dict[str, object]:
    """Gracefully stop the local uvicorn process so the user can close it from the web UI."""
    def _stop() -> None:
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Timer(0.25, _stop).start()
    return {"ok": True, "message": "本地服务正在关闭，下次双击「人工复核工作台.app」即可重新打开"}


@app.get("/api/v1/facets", response_model=FacetsResponse)
def get_facets() -> FacetsResponse:
    looks = _load_snapshot()
    brand_c: Counter[str] = Counter()
    source_c: Counter[str] = Counter()
    style_c: Counter[str] = Counter()
    tag_c: Counter[str] = Counter()
    season_c: Counter[str] = Counter()
    gender_c: Counter[str] = Counter()
    color_c: Counter[str] = Counter()
    status_c: Counter[str] = Counter()
    shot_c: Counter[str] = Counter()

    for r in looks:
        brand_c[r.brand] += 1
        source_c[r.source] += 1
        season_c[r.season] += 1
        gender_c[r.gender] += 1
        status_c[r.curation_status] += 1
        shot_c[r.shot_type] += 1
        for s in r.styles:
            style_c[s] += 1
        for t in r.tags:
            tag_c[t] += 1
        for c in r.color_families:
            color_c[c] += 1

    def to_buckets(counter: Counter[str]) -> List[FacetBucket]:
        return [FacetBucket(value=k, count=v) for k, v in counter.most_common()]

    ready_looks = status_c["approved"] + status_c["featured"]

    return FacetsResponse(
        total_looks=len(looks),
        ready_looks=ready_looks,
        brands=to_buckets(brand_c),
        sources=to_buckets(source_c),
        styles=to_buckets(style_c),
        tags=to_buckets(tag_c),
        seasons=to_buckets(season_c),
        genders=to_buckets(gender_c),
        color_families=to_buckets(color_c),
        curation_statuses=to_buckets(status_c),
        shot_types=to_buckets(shot_c),
    )


@app.get("/api/v1/stats", response_model=StatsResponse)
def get_stats() -> StatsResponse:
    looks = _load_snapshot()
    if not looks:
        return StatsResponse(
            total_looks=0,
            ready_looks=0,
            total_brands=0,
            total_sources=0,
            avg_width=0.0,
            avg_height=0.0,
            total_image_size_mb=0.0,
            by_brand={},
            by_style={},
            by_season={},
            by_curation_status={},
            by_shot_type={},
            snapshot_at=None,
        )

    by_brand: Counter[str] = Counter()
    by_style: Counter[str] = Counter()
    by_season: Counter[str] = Counter()
    by_status: Counter[str] = Counter()
    by_shot: Counter[str] = Counter()
    sources = set()

    for r in looks:
        by_brand[r.brand] += 1
        by_season[r.season] += 1
        by_status[r.curation_status] += 1
        by_shot[r.shot_type] += 1
        sources.add(r.source)
        for s in r.styles:
            by_style[s] += 1

    avg_w = round(sum(r.width for r in looks) / len(looks), 1)
    avg_h = round(sum(r.height for r in looks) / len(looks), 1)
    total_mb = round(sum(r.file_size_bytes for r in looks) / (1024 * 1024), 2)
    snapshot_at = max(r.snapshot_at for r in looks)

    return StatsResponse(
        total_looks=len(looks),
        ready_looks=by_status["approved"] + by_status["featured"],
        total_brands=len(by_brand),
        total_sources=len(sources),
        avg_width=avg_w,
        avg_height=avg_h,
        total_image_size_mb=total_mb,
        by_brand=dict(by_brand.most_common()),
        by_style=dict(by_style.most_common()),
        by_season=dict(by_season.most_common()),
        by_curation_status=dict(by_status.most_common()),
        by_shot_type=dict(by_shot.most_common()),
        snapshot_at=snapshot_at,
    )


# ---------------- Multi-Domain Endpoints (V4 Expansion) ----------------

@app.get("/api/v1/domains/stats")
def get_domains_stats() -> Dict[str, object]:
    from src.domain_db import load_all_arch, load_all_concepts, load_all_home, load_all_items, load_all_persons

    def _summarize(records: List[object]) -> Dict[str, int]:
        c = Counter(getattr(r, "curation_status") for r in records)
        return {
            "total": len(records),
            "ready": c["approved"] + c["featured"],
            "featured": c["featured"],
            "approved": c["approved"],
            "unreviewed": c["unreviewed"],
            "rejected": c["rejected"],
        }

    return {
        "items": _summarize(load_all_items(DB_PATH)),
        "home": _summarize(load_all_home(DB_PATH)),
        "arch": _summarize(load_all_arch(DB_PATH)),
        "concepts": _summarize(load_all_concepts(DB_PATH)),
        "persons": _summarize(load_all_persons(DB_PATH)),
    }


@app.get("/api/v1/items")
def list_item_assets(
    ready_only: bool = Query(False),
    category: Optional[str] = Query(None),
    brand: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
) -> Dict[str, object]:
    from src.domain_db import load_all_items

    items = load_all_items(DB_PATH)
    if ready_only:
        items = [r for r in items if r.curation_status in READY_CURATION_STATUSES]
    if category:
        items = [r for r in items if r.category == category]
    if brand:
        bl = brand.strip().lower()
        items = [r for r in items if bl in (r.brand.lower(), r.brand_slug.lower())]
    if q:
        ql = q.strip().lower()
        items = [
            r for r in items
            if ql in f"{r.id} {r.product_name} {r.brand} {r.materials_raw} {r.color_name_raw} {r.curation_notes}".lower()
        ]
    return {"total": len(items), "items": [r.model_dump() for r in items]}


@app.get("/api/v1/home")
def list_home_assets(
    ready_only: bool = Query(False),
    category: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
) -> Dict[str, object]:
    from src.domain_db import load_all_home

    items = load_all_home(DB_PATH)
    if ready_only:
        items = [r for r in items if r.curation_status in READY_CURATION_STATUSES]
    if category:
        items = [r for r in items if r.home_category == category]
    if q:
        ql = q.strip().lower()
        items = [
            r for r in items
            if ql in f"{r.id} {r.title} {r.title_en} {r.designer} {r.brand} {' '.join(r.materials)} {r.curation_notes}".lower()
        ]
    return {"total": len(items), "items": [r.model_dump() for r in items]}


@app.get("/api/v1/arch")
def list_arch_assets(
    ready_only: bool = Query(False),
    building_type: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
) -> Dict[str, object]:
    from src.domain_db import load_all_arch

    items = load_all_arch(DB_PATH)
    if ready_only:
        items = [r for r in items if r.curation_status in READY_CURATION_STATUSES]
    if building_type:
        items = [r for r in items if r.building_type == building_type]
    if q:
        ql = q.strip().lower()
        items = [
            r for r in items
            if ql in f"{r.id} {r.title} {r.title_en} {r.architect} {r.location_city} {r.location_country} {' '.join(r.materials)} {r.curation_notes}".lower()
        ]
    return {"total": len(items), "items": [r.model_dump() for r in items]}


@app.get("/api/v1/concepts")
def list_concept_assets(
    ready_only: bool = Query(False),
    concept_kind: Optional[str] = Query(None, pattern="^(aesthetic|idea)$"),
    q: Optional[str] = Query(None),
) -> Dict[str, object]:
    from src.domain_db import load_all_concepts

    items = load_all_concepts(DB_PATH)
    if ready_only:
        items = [r for r in items if r.curation_status in READY_CURATION_STATUSES]
    if concept_kind:
        items = [r for r in items if r.concept_kind == concept_kind]
    if q:
        ql = q.strip().lower()
        items = [
            r for r in items
            if ql in f"{r.id} {r.title} {' '.join(r.aliases)} {r.factual_summary}".lower()
        ]
    return {"total": len(items), "items": [r.model_dump() for r in items]}


@app.get("/api/v1/persons")
def list_person_assets(
    ready_only: bool = Query(False),
    primary_domain: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
) -> Dict[str, object]:
    from src.domain_db import load_all_persons

    items = load_all_persons(DB_PATH)
    if ready_only:
        items = [r for r in items if r.curation_status in READY_CURATION_STATUSES]
    if primary_domain:
        items = [r for r in items if r.primary_domain == primary_domain]
    if q:
        ql = q.strip().lower()
        items = [
            r for r in items
            if ql in f"{r.id} {r.name} {' '.join(r.aliases)} {r.factual_bio} {' '.join(r.notable_works)}".lower()
        ]
    return {
        "total": len(items),
        "recommendable": False,
        "role_in_graph": "imagery_anchor",
        "items": [r.model_dump() for r in items],
    }


# ---------------- Human Binary Review Workbench Endpoints ----------------


class HumanReviewSubmitRequest(BaseModel):
    look_id: str
    verdict: Literal["pass", "fail"]
    target_status: Optional[Literal["approved", "featured", "rejected", "archived"]] = None
    reason_code: str = ""
    reason_tags: List[str] = Field(default_factory=list)
    reason_detail: str
    shot_type: Optional[str] = None
    source_context: Optional[str] = None
    view_angle: Optional[str] = None
    visible_categories: Optional[List[str]] = None
    color_cast: Optional[str] = None
    color_reliable: Optional[bool] = None
    quality_score: Optional[int] = Field(default=None, ge=1, le=5)


def _read_human_review_log() -> List[Dict[str, Any]]:
    if not HUMAN_REVIEWS_LOG_PATH.exists():
        return []
    entries: List[Dict[str, Any]] = []
    for line in HUMAN_REVIEWS_LOG_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            entries.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return entries


def _append_human_review_log(entry: Dict[str, Any]) -> None:
    HUMAN_REVIEWS_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with HUMAN_REVIEWS_LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _needs_human_review(rec: LookRecord) -> bool:
    if rec.curated_by == "human_ui":
        return False
    if rec.curation_status in ("unreviewed", "archived"):
        return True
    if rec.color_reliable is False and rec.curation_status in READY_CURATION_STATUSES:
        return True
    if "待人工确认" in (rec.curation_notes or "") or "待确认" in (rec.curation_notes or ""):
        return True
    return False


def _match_review_queue(rec: LookRecord, queue_name: str) -> bool:
    if queue_name == "needs_review":
        return _needs_human_review(rec)
    if queue_name == "archived":
        return rec.curation_status == "archived"
    if queue_name == "unreviewed":
        return rec.curation_status == "unreviewed"
    if queue_name == "ai_unverified":
        return rec.curation_status in READY_CURATION_STATUSES and rec.curated_by != "human_ui"
    if queue_name == "ready":
        return rec.curation_status in READY_CURATION_STATUSES
    if queue_name == "rejected":
        return rec.curation_status == "rejected"
    return True


@app.get("/api/v1/review/queue")
def get_review_queue(
    queue: str = Query("needs_review", pattern="^(needs_review|archived|unreviewed|ai_unverified|ready|rejected|all)$"),
    brand: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
) -> Dict[str, Any]:
    looks = _load_snapshot()
    history = _read_human_review_log()
    active_reviews = [e for e in history if e.get("action") == "review" and not e.get("undone")]

    counts = {
        "needs_review": sum(1 for r in looks if _needs_human_review(r)),
        "archived": sum(1 for r in looks if r.curation_status == "archived"),
        "unreviewed": sum(1 for r in looks if r.curation_status == "unreviewed"),
        "ai_unverified": sum(1 for r in looks if r.curation_status in READY_CURATION_STATUSES and r.curated_by != "human_ui"),
        "ready": sum(1 for r in looks if r.curation_status in READY_CURATION_STATUSES),
        "rejected": sum(1 for r in looks if r.curation_status == "rejected"),
        "human_reviewed_total": len(active_reviews),
        "human_pass_count": sum(1 for e in active_reviews if e.get("verdict") == "pass"),
        "human_fail_count": sum(1 for e in active_reviews if e.get("verdict") == "fail"),
    }

    in_queue = [r for r in looks if _match_review_queue(r, queue)]
    brand_counts: Counter[tuple[str, str]] = Counter((r.brand_slug, r.brand) for r in in_queue)
    brands_list = [
        {"slug": slug, "name": name, "count": cnt}
        for (slug, name), cnt in sorted(brand_counts.items(), key=lambda kv: (-kv[1], kv[0][0]))
    ]

    filtered = in_queue
    if brand:
        bl = brand.strip().lower()
        filtered = [r for r in filtered if r.brand_slug.lower() == bl or r.brand.lower() == bl]
    if q:
        ql = q.strip().lower()
        filtered = [
            r
            for r in filtered
            if ql in f"{r.id} {r.sha256[:12]} {r.brand} {r.season} {r.curation_notes} {r.reject_reason}".lower()
        ]

    return {
        "queue": queue,
        "total": len(filtered),
        "counts": counts,
        "brands": brands_list,
        "items": [r.model_dump() for r in filtered],
    }


@app.post("/api/v1/review/submit")
def submit_human_review(payload: HumanReviewSubmitRequest) -> Dict[str, Any]:
    existing = get_look_by_id(payload.look_id, DB_PATH)
    if existing is None:
        raise HTTPException(status_code=404, detail=f"Look '{payload.look_id}' not found")

    reason_detail = (payload.reason_detail or "").strip()
    if not reason_detail:
        raise HTTPException(status_code=400, detail="具体原因不能为空（请说明通过或不通过的客观视觉原因）")

    fluff_hits = [w for w in BANNED_FLUFF_WORDS if w in reason_detail]
    if fluff_hits:
        raise HTTPException(status_code=400, detail=f"具体原因命中禁用空词：{', '.join(fluff_hits)}")

    if payload.verdict == "pass":
        target_status = payload.target_status if payload.target_status in ("approved", "featured") else "approved"
        reject_reason = ""
    else:
        target_status = payload.target_status if payload.target_status in ("rejected", "archived") else "rejected"
        reject_reason = (payload.reason_code or "other").strip() if target_status == "rejected" else ""

    next_shot = payload.shot_type or existing.shot_type
    next_ctx = payload.source_context or existing.source_context
    next_angle = payload.view_angle or existing.view_angle
    next_visible = payload.visible_categories if payload.visible_categories is not None else existing.visible_categories
    next_cast = payload.color_cast or existing.color_cast
    next_reliable = payload.color_reliable if payload.color_reliable is not None else existing.color_reliable
    if next_cast in ("bw", "heavy_filter"):
        next_reliable = False
    next_score = payload.quality_score if payload.quality_score is not None else existing.quality_score

    # Enforce DATA eval-check gate before writing to DB
    triage_item = {
        "id": existing.id,
        "sha256": existing.sha256[:12],
        "curation_status": target_status,
        "shot_type": next_shot,
        "reject_reason": reject_reason,
        "quality_score": next_score,
        "curation_notes": reason_detail,
        "source_context": next_ctx,
        "view_angle": next_angle,
        "visible_categories": next_visible,
        "color_cast": next_cast,
        "color_reliable": next_reliable,
    }
    chk = validate_triage_item(triage_item, db_path=DB_PATH)
    if not chk["passed"]:
        msg = "；".join(e["detail"] for e in chk["errors"])
        raise HTTPException(status_code=400, detail=msg)

    previous_snapshot = {
        "curation_status": existing.curation_status,
        "shot_type": existing.shot_type,
        "reject_reason": existing.reject_reason,
        "quality_score": existing.quality_score,
        "curation_notes": existing.curation_notes,
        "curated_by": existing.curated_by,
        "source_context": existing.source_context,
        "view_angle": existing.view_angle,
        "visible_categories": existing.visible_categories,
        "color_cast": existing.color_cast,
        "color_reliable": existing.color_reliable,
    }

    updated = update_look_curation(
        existing.id,
        curation_status=target_status,
        shot_type=next_shot,
        reject_reason=reject_reason,
        quality_score=next_score,
        curation_notes=reason_detail,
        curated_by="human_ui",
        source_context=next_ctx,
        view_angle=next_angle,
        visible_categories=next_visible,
        color_cast=next_cast,
        color_reliable=next_reliable,
        db_path=DB_PATH,
        ledger_path=CURATION_LEDGER_PATH,
        json_path=JSON_SNAPSHOT_PATH,
    )
    if updated is None:
        raise HTTPException(status_code=500, detail="Failed to update look curation")

    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    log_entry = {
        "action": "review",
        "reviewed_at": now_iso,
        "id": existing.id,
        "sha256": existing.sha256[:12],
        "brand_slug": existing.brand_slug,
        "verdict": payload.verdict,
        "target_status": target_status,
        "reason_code": reject_reason,
        "reason_tags": payload.reason_tags,
        "reason_detail": reason_detail,
        "previous": previous_snapshot,
    }
    _append_human_review_log(log_entry)

    return {
        "ok": True,
        "verdict": payload.verdict,
        "look": updated.model_dump(),
        "review_entry": log_entry,
    }


@app.post("/api/v1/review/undo")
def undo_last_human_review() -> Dict[str, Any]:
    entries = _read_human_review_log()
    undone_targets: set[str] = set()
    target_entry: Optional[Dict[str, Any]] = None
    for idx in range(len(entries) - 1, -1, -1):
        e = entries[idx]
        if e.get("action") == "undo" and e.get("undone_reviewed_at"):
            undone_targets.add(f"{e.get('id')}@{e.get('undone_reviewed_at')}")
        elif e.get("action") == "review":
            key = f"{e.get('id')}@{e.get('reviewed_at')}"
            if key not in undone_targets:
                target_entry = e
                break
    if target_entry is None:
        raise HTTPException(status_code=404, detail="没有可撤销的人工复核记录")

    prev = target_entry.get("previous") or {}
    restored = update_look_curation(
        target_entry["id"],
        curation_status=prev.get("curation_status", "unreviewed"),
        shot_type=prev.get("shot_type", "unknown"),
        reject_reason=prev.get("reject_reason", ""),
        quality_score=prev.get("quality_score"),
        clear_quality_score=(prev.get("quality_score") is None),
        curation_notes=prev.get("curation_notes", ""),
        curated_by=prev.get("curated_by", ""),
        source_context=prev.get("source_context", "unknown"),
        view_angle=prev.get("view_angle", "unknown"),
        visible_categories=prev.get("visible_categories", []),
        color_cast=prev.get("color_cast", "unknown"),
        color_reliable=prev.get("color_reliable"),
        db_path=DB_PATH,
        ledger_path=CURATION_LEDGER_PATH,
        json_path=JSON_SNAPSHOT_PATH,
    )
    if restored is None:
        raise HTTPException(status_code=404, detail=f"Look '{target_entry['id']}' not found")

    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    _append_human_review_log(
        {
            "action": "undo",
            "undone_at": now_iso,
            "id": target_entry["id"],
            "undone_reviewed_at": target_entry.get("reviewed_at"),
            "restored_status": restored.curation_status,
        }
    )
    return {
        "ok": True,
        "reverted_id": restored.id,
        "restored_status": restored.curation_status,
    }


@app.get("/api/v1/review/history")
def get_human_review_history(limit: int = Query(50, ge=1, le=500)) -> Dict[str, Any]:
    entries = _read_human_review_log()
    reviews = [e for e in entries if e.get("action") == "review"]
    reviews.reverse()
    return {"total": len(reviews), "items": reviews[:limit]}


@app.get("/api/v1/review/export")
def export_human_reviews(format: str = Query("csv", pattern="^(csv|json)$")) -> Response:
    entries = [e for e in _read_human_review_log() if e.get("action") == "review"]
    if format == "json":
        return Response(
            content=json.dumps(entries, ensure_ascii=False, indent=2),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="human_reviews.json"'},
        )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["reviewed_at", "id", "sha256", "brand_slug", "verdict", "target_status", "reason_code", "reason_tags", "reason_detail"])
    for e in entries:
        writer.writerow(
            [
                e.get("reviewed_at", ""),
                e.get("id", ""),
                e.get("sha256", ""),
                e.get("brand_slug", ""),
                e.get("verdict", ""),
                e.get("target_status", ""),
                e.get("reason_code", ""),
                "|".join(e.get("reason_tags") or []),
                e.get("reason_detail", ""),
            ]
        )
    return Response(
        content="\ufeff" + buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="human_reviews.csv"'},
    )
