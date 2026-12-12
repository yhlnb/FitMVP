from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

from src.config import (
    ARCH_BUILDING_TYPES,
    ARCH_SHOT_TYPES,
    ARCH_SNAPSHOT_PATH,
    COLOR_CASTS,
    CONCEPT_KINDS,
    CONCEPT_SOURCE_TIERS,
    CONCEPTS_SNAPSHOT_PATH,
    CURATION_STATUSES,
    DB_PATH,
    DOMAIN_CURATION_LEDGER_PATH,
    DOMAIN_REJECT_REASONS,
    HOME_CATEGORIES,
    HOME_SHOT_TYPES,
    HOME_SNAPSHOT_PATH,
    ITEM_SHOT_TYPES,
    ITEMS_SNAPSHOT_PATH,
    PERSON_DOMAINS,
    PERSONS_SNAPSHOT_PATH,
    UNRELIABLE_COLOR_CASTS,
)
from src.domain_models import (
    ArchAssetRecord,
    BookSource,
    ConceptAssetRecord,
    HomeAssetRecord,
    ItemAssetRecord,
    PersonAssetRecord,
)


DOMAIN_LEDGER_SCHEMA_VERSION = 1

DOMAIN_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS item_assets (
    id TEXT PRIMARY KEY,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    brand TEXT NOT NULL,
    brand_slug TEXT NOT NULL,
    season TEXT NOT NULL DEFAULT 'unknown',
    sku_code TEXT NOT NULL DEFAULT '',
    materials_raw TEXT NOT NULL DEFAULT '',
    color_name_raw TEXT NOT NULL DEFAULT '',
    price_amount REAL,
    price_currency TEXT NOT NULL DEFAULT '',
    product_url TEXT NOT NULL DEFAULT '',
    source_look_id TEXT NOT NULL DEFAULT '',
    source_look_sha256 TEXT NOT NULL DEFAULT '',
    crop_bbox_json TEXT,
    tags_json TEXT NOT NULL DEFAULT '[]',
    dominant_colors_json TEXT NOT NULL DEFAULT '[]',
    color_families_json TEXT NOT NULL DEFAULT '[]',
    image_path TEXT NOT NULL,
    image_url TEXT NOT NULL,
    thumb_path TEXT NOT NULL,
    thumb_url TEXT NOT NULL,
    original_image_url TEXT NOT NULL,
    source_page_url TEXT NOT NULL,
    source TEXT NOT NULL,
    license_note TEXT NOT NULL DEFAULT '',
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    aspect_ratio REAL NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    dhash TEXT NOT NULL,
    snapshot_at TEXT NOT NULL,
    recommendable INTEGER NOT NULL DEFAULT 1 CHECK (recommendable = 1),
    curation_status TEXT NOT NULL DEFAULT 'unreviewed',
    item_shot_type TEXT NOT NULL DEFAULT 'unknown',
    color_cast TEXT NOT NULL DEFAULT 'unknown',
    color_reliable INTEGER,
    fact_verified INTEGER NOT NULL DEFAULT 0,
    reject_reason TEXT NOT NULL DEFAULT '',
    quality_score INTEGER,
    curation_notes TEXT NOT NULL DEFAULT '',
    curated_at TEXT,
    curated_by TEXT NOT NULL DEFAULT '',
    downstream_refs_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_item_brand_slug ON item_assets(brand_slug);
CREATE INDEX IF NOT EXISTS idx_item_category ON item_assets(category);
CREATE INDEX IF NOT EXISTS idx_item_curation_status ON item_assets(curation_status);

CREATE TABLE IF NOT EXISTS home_assets (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    title_en TEXT NOT NULL DEFAULT '',
    home_category TEXT NOT NULL,
    designer TEXT NOT NULL DEFAULT '',
    brand TEXT NOT NULL DEFAULT '',
    brand_slug TEXT NOT NULL,
    materials_json TEXT NOT NULL DEFAULT '[]',
    year INTEGER,
    origin_country TEXT NOT NULL DEFAULT '',
    dimensions_spec TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    dominant_colors_json TEXT NOT NULL DEFAULT '[]',
    color_families_json TEXT NOT NULL DEFAULT '[]',
    image_path TEXT NOT NULL,
    image_url TEXT NOT NULL,
    thumb_path TEXT NOT NULL,
    thumb_url TEXT NOT NULL,
    original_image_url TEXT NOT NULL,
    source_page_url TEXT NOT NULL,
    source TEXT NOT NULL,
    license_note TEXT NOT NULL DEFAULT '',
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    aspect_ratio REAL NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    dhash TEXT NOT NULL,
    snapshot_at TEXT NOT NULL,
    recommendable INTEGER NOT NULL DEFAULT 1 CHECK (recommendable = 1),
    curation_status TEXT NOT NULL DEFAULT 'unreviewed',
    shot_type TEXT NOT NULL DEFAULT 'unknown',
    color_cast TEXT NOT NULL DEFAULT 'unknown',
    color_reliable INTEGER,
    fact_verified INTEGER NOT NULL DEFAULT 0,
    reject_reason TEXT NOT NULL DEFAULT '',
    quality_score INTEGER,
    curation_notes TEXT NOT NULL DEFAULT '',
    curated_at TEXT,
    curated_by TEXT NOT NULL DEFAULT '',
    downstream_refs_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_home_brand_slug ON home_assets(brand_slug);
CREATE INDEX IF NOT EXISTS idx_home_category ON home_assets(home_category);
CREATE INDEX IF NOT EXISTS idx_home_curation_status ON home_assets(curation_status);

CREATE TABLE IF NOT EXISTS arch_assets (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    title_en TEXT NOT NULL DEFAULT '',
    architect TEXT NOT NULL,
    architect_slug TEXT NOT NULL,
    location_city TEXT NOT NULL,
    location_country TEXT NOT NULL,
    building_type TEXT NOT NULL DEFAULT 'other',
    materials_json TEXT NOT NULL DEFAULT '[]',
    year_completed INTEGER,
    tags_json TEXT NOT NULL DEFAULT '[]',
    dominant_colors_json TEXT NOT NULL DEFAULT '[]',
    color_families_json TEXT NOT NULL DEFAULT '[]',
    image_path TEXT NOT NULL,
    image_url TEXT NOT NULL,
    thumb_path TEXT NOT NULL,
    thumb_url TEXT NOT NULL,
    original_image_url TEXT NOT NULL,
    source_page_url TEXT NOT NULL,
    reference_urls_json TEXT NOT NULL DEFAULT '[]',
    source TEXT NOT NULL,
    license_note TEXT NOT NULL DEFAULT '',
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    aspect_ratio REAL NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    dhash TEXT NOT NULL,
    snapshot_at TEXT NOT NULL,
    recommendable INTEGER NOT NULL DEFAULT 1 CHECK (recommendable = 1),
    curation_status TEXT NOT NULL DEFAULT 'unreviewed',
    shot_type TEXT NOT NULL DEFAULT 'unknown',
    color_cast TEXT NOT NULL DEFAULT 'unknown',
    color_reliable INTEGER,
    fact_verified INTEGER NOT NULL DEFAULT 0,
    reject_reason TEXT NOT NULL DEFAULT '',
    quality_score INTEGER,
    curation_notes TEXT NOT NULL DEFAULT '',
    curated_at TEXT,
    curated_by TEXT NOT NULL DEFAULT '',
    downstream_refs_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_arch_architect_slug ON arch_assets(architect_slug);
CREATE INDEX IF NOT EXISTS idx_arch_building_type ON arch_assets(building_type);
CREATE INDEX IF NOT EXISTS idx_arch_curation_status ON arch_assets(curation_status);

CREATE TABLE IF NOT EXISTS concept_assets (
    id TEXT PRIMARY KEY,
    concept_kind TEXT NOT NULL CHECK (concept_kind IN ('aesthetic', 'idea')),
    title TEXT NOT NULL,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    tag_aliases_json TEXT NOT NULL DEFAULT '[]',
    origin_era TEXT NOT NULL DEFAULT '',
    origin_region TEXT NOT NULL DEFAULT '',
    primary_domains_json TEXT NOT NULL DEFAULT '[]',
    factual_summary TEXT NOT NULL,
    domain_manifestations_json TEXT NOT NULL DEFAULT '{}',
    source_books_json TEXT NOT NULL DEFAULT '[]',
    source_urls_json TEXT NOT NULL DEFAULT '[]',
    source_tier TEXT NOT NULL DEFAULT 'primary_book',
    related_concept_ids_json TEXT NOT NULL DEFAULT '[]',
    sha256 TEXT NOT NULL UNIQUE,
    snapshot_at TEXT NOT NULL,
    recommendable INTEGER NOT NULL DEFAULT 0 CHECK (recommendable = 0),
    curation_status TEXT NOT NULL DEFAULT 'unreviewed',
    fact_verified INTEGER NOT NULL DEFAULT 0,
    reject_reason TEXT NOT NULL DEFAULT '',
    quality_score INTEGER,
    curation_notes TEXT NOT NULL DEFAULT '',
    curated_at TEXT,
    curated_by TEXT NOT NULL DEFAULT '',
    downstream_refs_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_concept_kind ON concept_assets(concept_kind);
CREATE INDEX IF NOT EXISTS idx_concept_curation_status ON concept_assets(curation_status);

CREATE TABLE IF NOT EXISTS person_assets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    primary_domain TEXT NOT NULL,
    nationality TEXT NOT NULL DEFAULT '',
    active_era TEXT NOT NULL DEFAULT '',
    factual_bio TEXT NOT NULL,
    notable_works_json TEXT NOT NULL DEFAULT '[]',
    related_concept_ids_json TEXT NOT NULL DEFAULT '[]',
    source_books_json TEXT NOT NULL DEFAULT '[]',
    source_urls_json TEXT NOT NULL DEFAULT '[]',
    sha256 TEXT NOT NULL UNIQUE,
    snapshot_at TEXT NOT NULL,
    recommendable INTEGER NOT NULL DEFAULT 0 CHECK (recommendable = 0),
    role_in_graph TEXT NOT NULL DEFAULT 'imagery_anchor' CHECK (role_in_graph = 'imagery_anchor'),
    curation_status TEXT NOT NULL DEFAULT 'unreviewed',
    fact_verified INTEGER NOT NULL DEFAULT 0,
    reject_reason TEXT NOT NULL DEFAULT '',
    quality_score INTEGER,
    curation_notes TEXT NOT NULL DEFAULT '',
    curated_at TEXT,
    curated_by TEXT NOT NULL DEFAULT '',
    downstream_refs_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_person_domain ON person_assets(primary_domain);
CREATE INDEX IF NOT EXISTS idx_person_curation_status ON person_assets(curation_status);

CREATE VIEW IF NOT EXISTS fitmvp_ready_items AS
SELECT * FROM item_assets
WHERE curation_status IN ('approved', 'featured');

CREATE VIEW IF NOT EXISTS fitmvp_ready_home AS
SELECT * FROM home_assets
WHERE curation_status IN ('approved', 'featured');

CREATE VIEW IF NOT EXISTS fitmvp_ready_arch AS
SELECT * FROM arch_assets
WHERE curation_status IN ('approved', 'featured');

CREATE VIEW IF NOT EXISTS fitmvp_ready_aesthetic_concepts AS
SELECT * FROM concept_assets
WHERE concept_kind = 'aesthetic' AND curation_status IN ('approved', 'featured');

CREATE VIEW IF NOT EXISTS fitmvp_ready_idea_concepts AS
SELECT * FROM concept_assets
WHERE concept_kind = 'idea' AND curation_status IN ('approved', 'featured');

CREATE VIEW IF NOT EXISTS fitmvp_ready_persons_anchor_only AS
SELECT * FROM person_assets
WHERE curation_status IN ('approved', 'featured') AND recommendable = 0;
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def compute_canonical_sha256(*parts: str) -> str:
    """Stable content-identity fingerprint for non-image assets (concepts, persons)."""
    normalized = "|".join(re.sub(r"\s+", " ", (p or "").strip().lower()) for p in parts)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def ensure_domain_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(DOMAIN_SCHEMA_SQL)
    existing_concept_cols = {
        row[1] for row in conn.execute("PRAGMA table_info(concept_assets)").fetchall()
    }
    if "tag_aliases_json" not in existing_concept_cols:
        conn.execute("ALTER TABLE concept_assets ADD COLUMN tag_aliases_json TEXT NOT NULL DEFAULT '[]'")
    conn.commit()


def _get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    ensure_domain_schema(conn)
    return conn


def _parse_json(raw: Optional[str], default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def _parse_books(raw: Optional[str]) -> List[BookSource]:
    items = _parse_json(raw, [])
    return [BookSource(**b) for b in items if isinstance(b, dict)]


# ---------------- Row serializers / deserializers ----------------

def _item_from_row(row: sqlite3.Row) -> ItemAssetRecord:
    cr = row["color_reliable"]
    bbox_raw = row["crop_bbox_json"]
    bbox = _parse_json(bbox_raw, None) if bbox_raw else None
    return ItemAssetRecord(
        id=row["id"],
        product_name=row["product_name"],
        category=row["category"],
        brand=row["brand"],
        brand_slug=row["brand_slug"],
        season=row["season"],
        sku_code=row["sku_code"],
        materials_raw=row["materials_raw"],
        color_name_raw=row["color_name_raw"],
        price_amount=row["price_amount"],
        price_currency=row["price_currency"],
        product_url=row["product_url"],
        source_look_id=row["source_look_id"],
        source_look_sha256=row["source_look_sha256"],
        crop_bbox=bbox,
        tags=_parse_json(row["tags_json"], []),
        dominant_colors=_parse_json(row["dominant_colors_json"], []),
        color_families=_parse_json(row["color_families_json"], []),
        image_path=row["image_path"],
        image_url=row["image_url"],
        thumb_path=row["thumb_path"],
        thumb_url=row["thumb_url"],
        original_image_url=row["original_image_url"],
        source_page_url=row["source_page_url"],
        source=row["source"],
        license_note=row["license_note"],
        width=row["width"],
        height=row["height"],
        aspect_ratio=row["aspect_ratio"],
        file_size_bytes=row["file_size_bytes"],
        sha256=row["sha256"],
        dhash=row["dhash"],
        snapshot_at=row["snapshot_at"],
        curation_status=row["curation_status"],
        item_shot_type=row["item_shot_type"],
        color_cast=row["color_cast"],
        color_reliable=None if cr is None else bool(cr),
        fact_verified=bool(row["fact_verified"]),
        reject_reason=row["reject_reason"],
        quality_score=row["quality_score"],
        curation_notes=row["curation_notes"],
        curated_at=row["curated_at"],
        curated_by=row["curated_by"],
        downstream_refs=_parse_json(row["downstream_refs_json"], {}),
    )


def _home_from_row(row: sqlite3.Row) -> HomeAssetRecord:
    cr = row["color_reliable"]
    return HomeAssetRecord(
        id=row["id"],
        title=row["title"],
        title_en=row["title_en"],
        home_category=row["home_category"],
        designer=row["designer"],
        brand=row["brand"],
        brand_slug=row["brand_slug"],
        materials=_parse_json(row["materials_json"], []),
        year=row["year"],
        origin_country=row["origin_country"],
        dimensions_spec=row["dimensions_spec"],
        tags=_parse_json(row["tags_json"], []),
        dominant_colors=_parse_json(row["dominant_colors_json"], []),
        color_families=_parse_json(row["color_families_json"], []),
        image_path=row["image_path"],
        image_url=row["image_url"],
        thumb_path=row["thumb_path"],
        thumb_url=row["thumb_url"],
        original_image_url=row["original_image_url"],
        source_page_url=row["source_page_url"],
        source=row["source"],
        license_note=row["license_note"],
        width=row["width"],
        height=row["height"],
        aspect_ratio=row["aspect_ratio"],
        file_size_bytes=row["file_size_bytes"],
        sha256=row["sha256"],
        dhash=row["dhash"],
        snapshot_at=row["snapshot_at"],
        curation_status=row["curation_status"],
        shot_type=row["shot_type"],
        color_cast=row["color_cast"],
        color_reliable=None if cr is None else bool(cr),
        fact_verified=bool(row["fact_verified"]),
        reject_reason=row["reject_reason"],
        quality_score=row["quality_score"],
        curation_notes=row["curation_notes"],
        curated_at=row["curated_at"],
        curated_by=row["curated_by"],
        downstream_refs=_parse_json(row["downstream_refs_json"], {}),
    )


def _arch_from_row(row: sqlite3.Row) -> ArchAssetRecord:
    cr = row["color_reliable"]
    return ArchAssetRecord(
        id=row["id"],
        title=row["title"],
        title_en=row["title_en"],
        architect=row["architect"],
        architect_slug=row["architect_slug"],
        location_city=row["location_city"],
        location_country=row["location_country"],
        building_type=row["building_type"],
        materials=_parse_json(row["materials_json"], []),
        year_completed=row["year_completed"],
        tags=_parse_json(row["tags_json"], []),
        dominant_colors=_parse_json(row["dominant_colors_json"], []),
        color_families=_parse_json(row["color_families_json"], []),
        image_path=row["image_path"],
        image_url=row["image_url"],
        thumb_path=row["thumb_path"],
        thumb_url=row["thumb_url"],
        original_image_url=row["original_image_url"],
        source_page_url=row["source_page_url"],
        reference_urls=_parse_json(row["reference_urls_json"], []),
        source=row["source"],
        license_note=row["license_note"],
        width=row["width"],
        height=row["height"],
        aspect_ratio=row["aspect_ratio"],
        file_size_bytes=row["file_size_bytes"],
        sha256=row["sha256"],
        dhash=row["dhash"],
        snapshot_at=row["snapshot_at"],
        curation_status=row["curation_status"],
        shot_type=row["shot_type"],
        color_cast=row["color_cast"],
        color_reliable=None if cr is None else bool(cr),
        fact_verified=bool(row["fact_verified"]),
        reject_reason=row["reject_reason"],
        quality_score=row["quality_score"],
        curation_notes=row["curation_notes"],
        curated_at=row["curated_at"],
        curated_by=row["curated_by"],
        downstream_refs=_parse_json(row["downstream_refs_json"], {}),
    )


def _concept_from_row(row: sqlite3.Row) -> ConceptAssetRecord:
    keys = set(row.keys())
    return ConceptAssetRecord(
        id=row["id"],
        concept_kind=row["concept_kind"],
        title=row["title"],
        aliases=_parse_json(row["aliases_json"], []),
        tag_aliases=_parse_json(row["tag_aliases_json"], []) if "tag_aliases_json" in keys else [],
        origin_era=row["origin_era"],
        origin_region=row["origin_region"],
        primary_domains=_parse_json(row["primary_domains_json"], []),
        factual_summary=row["factual_summary"],
        domain_manifestations=_parse_json(row["domain_manifestations_json"], {}),
        source_books=_parse_books(row["source_books_json"]),
        source_urls=_parse_json(row["source_urls_json"], []),
        source_tier=row["source_tier"],
        related_concept_ids=_parse_json(row["related_concept_ids_json"], []),
        sha256=row["sha256"],
        snapshot_at=row["snapshot_at"],
        curation_status=row["curation_status"],
        fact_verified=bool(row["fact_verified"]),
        reject_reason=row["reject_reason"],
        quality_score=row["quality_score"],
        curation_notes=row["curation_notes"],
        curated_at=row["curated_at"],
        curated_by=row["curated_by"],
        downstream_refs=_parse_json(row["downstream_refs_json"], {}),
    )


def _person_from_row(row: sqlite3.Row) -> PersonAssetRecord:
    return PersonAssetRecord(
        id=row["id"],
        name=row["name"],
        aliases=_parse_json(row["aliases_json"], []),
        primary_domain=row["primary_domain"],
        nationality=row["nationality"],
        active_era=row["active_era"],
        factual_bio=row["factual_bio"],
        notable_works=_parse_json(row["notable_works_json"], []),
        related_concept_ids=_parse_json(row["related_concept_ids_json"], []),
        source_books=_parse_books(row["source_books_json"]),
        source_urls=_parse_json(row["source_urls_json"], []),
        sha256=row["sha256"],
        snapshot_at=row["snapshot_at"],
        curation_status=row["curation_status"],
        fact_verified=bool(row["fact_verified"]),
        reject_reason=row["reject_reason"],
        quality_score=row["quality_score"],
        curation_notes=row["curation_notes"],
        curated_at=row["curated_at"],
        curated_by=row["curated_by"],
        downstream_refs=_parse_json(row["downstream_refs_json"], {}),
    )


# ---------------- Insert & Load helpers ----------------

def insert_item_assets(records: Iterable[ItemAssetRecord], db_path: Path = DB_PATH) -> int:
    rows = [
        (
            r.id, r.product_name, r.category, r.brand, r.brand_slug, r.season, r.sku_code,
            r.materials_raw, r.color_name_raw, r.price_amount, r.price_currency, r.product_url,
            r.source_look_id, r.source_look_sha256,
            None if r.crop_bbox is None else json.dumps(r.crop_bbox),
            json.dumps(r.tags, ensure_ascii=False), json.dumps(r.dominant_colors, ensure_ascii=False),
            json.dumps(r.color_families, ensure_ascii=False),
            r.image_path, r.image_url, r.thumb_path, r.thumb_url,
            r.original_image_url, r.source_page_url, r.source, r.license_note,
            r.width, r.height, r.aspect_ratio, r.file_size_bytes, r.sha256, r.dhash, r.snapshot_at,
            1, r.curation_status, r.item_shot_type, r.color_cast,
            None if r.color_reliable is None else int(r.color_reliable),
            int(r.fact_verified), r.reject_reason, r.quality_score, r.curation_notes,
            r.curated_at, r.curated_by, json.dumps(r.downstream_refs, ensure_ascii=False),
        )
        for r in records
    ]
    if not rows:
        return 0
    with _get_conn(db_path) as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO item_assets (
                id, product_name, category, brand, brand_slug, season, sku_code,
                materials_raw, color_name_raw, price_amount, price_currency, product_url,
                source_look_id, source_look_sha256, crop_bbox_json,
                tags_json, dominant_colors_json, color_families_json,
                image_path, image_url, thumb_path, thumb_url,
                original_image_url, source_page_url, source, license_note,
                width, height, aspect_ratio, file_size_bytes, sha256, dhash, snapshot_at,
                recommendable, curation_status, item_shot_type, color_cast, color_reliable,
                fact_verified, reject_reason, quality_score, curation_notes,
                curated_at, curated_by, downstream_refs_json
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?
            )
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def insert_home_assets(records: Iterable[HomeAssetRecord], db_path: Path = DB_PATH) -> int:
    rows = [
        (
            r.id, r.title, r.title_en, r.home_category, r.designer, r.brand, r.brand_slug,
            json.dumps(r.materials, ensure_ascii=False), r.year, r.origin_country, r.dimensions_spec,
            json.dumps(r.tags, ensure_ascii=False), json.dumps(r.dominant_colors, ensure_ascii=False),
            json.dumps(r.color_families, ensure_ascii=False),
            r.image_path, r.image_url, r.thumb_path, r.thumb_url,
            r.original_image_url, r.source_page_url, r.source, r.license_note,
            r.width, r.height, r.aspect_ratio, r.file_size_bytes, r.sha256, r.dhash, r.snapshot_at,
            1, r.curation_status, r.shot_type, r.color_cast,
            None if r.color_reliable is None else int(r.color_reliable),
            int(r.fact_verified), r.reject_reason, r.quality_score, r.curation_notes,
            r.curated_at, r.curated_by, json.dumps(r.downstream_refs, ensure_ascii=False),
        )
        for r in records
    ]
    if not rows:
        return 0
    with _get_conn(db_path) as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO home_assets (
                id, title, title_en, home_category, designer, brand, brand_slug,
                materials_json, year, origin_country, dimensions_spec,
                tags_json, dominant_colors_json, color_families_json,
                image_path, image_url, thumb_path, thumb_url,
                original_image_url, source_page_url, source, license_note,
                width, height, aspect_ratio, file_size_bytes, sha256, dhash, snapshot_at,
                recommendable, curation_status, shot_type, color_cast, color_reliable,
                fact_verified, reject_reason, quality_score, curation_notes,
                curated_at, curated_by, downstream_refs_json
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?
            )
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def insert_arch_assets(records: Iterable[ArchAssetRecord], db_path: Path = DB_PATH) -> int:
    rows = [
        (
            r.id, r.title, r.title_en, r.architect, r.architect_slug,
            r.location_city, r.location_country, r.building_type,
            json.dumps(r.materials, ensure_ascii=False), r.year_completed,
            json.dumps(r.tags, ensure_ascii=False), json.dumps(r.dominant_colors, ensure_ascii=False),
            json.dumps(r.color_families, ensure_ascii=False),
            r.image_path, r.image_url, r.thumb_path, r.thumb_url,
            r.original_image_url, r.source_page_url,
            json.dumps(r.reference_urls, ensure_ascii=False), r.source, r.license_note,
            r.width, r.height, r.aspect_ratio, r.file_size_bytes, r.sha256, r.dhash, r.snapshot_at,
            1, r.curation_status, r.shot_type, r.color_cast,
            None if r.color_reliable is None else int(r.color_reliable),
            int(r.fact_verified), r.reject_reason, r.quality_score, r.curation_notes,
            r.curated_at, r.curated_by, json.dumps(r.downstream_refs, ensure_ascii=False),
        )
        for r in records
    ]
    if not rows:
        return 0
    with _get_conn(db_path) as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO arch_assets (
                id, title, title_en, architect, architect_slug,
                location_city, location_country, building_type,
                materials_json, year_completed,
                tags_json, dominant_colors_json, color_families_json,
                image_path, image_url, thumb_path, thumb_url,
                original_image_url, source_page_url, reference_urls_json, source, license_note,
                width, height, aspect_ratio, file_size_bytes, sha256, dhash, snapshot_at,
                recommendable, curation_status, shot_type, color_cast, color_reliable,
                fact_verified, reject_reason, quality_score, curation_notes,
                curated_at, curated_by, downstream_refs_json
            ) VALUES (
                ?, ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?
            )
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def insert_concept_assets(records: Iterable[ConceptAssetRecord], db_path: Path = DB_PATH) -> int:
    rows = [
        (
            r.id, r.concept_kind, r.title,
            json.dumps(r.aliases, ensure_ascii=False),
            json.dumps(r.tag_aliases, ensure_ascii=False),
            r.origin_era, r.origin_region,
            json.dumps(r.primary_domains, ensure_ascii=False), r.factual_summary,
            json.dumps(r.domain_manifestations, ensure_ascii=False),
            json.dumps([b.model_dump() for b in r.source_books], ensure_ascii=False),
            json.dumps(r.source_urls, ensure_ascii=False), r.source_tier,
            json.dumps(r.related_concept_ids, ensure_ascii=False),
            r.sha256, r.snapshot_at, 0,
            r.curation_status, int(r.fact_verified), r.reject_reason, r.quality_score,
            r.curation_notes, r.curated_at, r.curated_by,
            json.dumps(r.downstream_refs, ensure_ascii=False),
        )
        for r in records
    ]
    if not rows:
        return 0
    with _get_conn(db_path) as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO concept_assets (
                id, concept_kind, title, aliases_json, tag_aliases_json, origin_era, origin_region,
                primary_domains_json, factual_summary, domain_manifestations_json,
                source_books_json, source_urls_json, source_tier, related_concept_ids_json,
                sha256, snapshot_at, recommendable,
                curation_status, fact_verified, reject_reason, quality_score,
                curation_notes, curated_at, curated_by, downstream_refs_json
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?
            )
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def insert_person_assets(records: Iterable[PersonAssetRecord], db_path: Path = DB_PATH) -> int:
    rows = [
        (
            r.id, r.name, json.dumps(r.aliases, ensure_ascii=False), r.primary_domain,
            r.nationality, r.active_era, r.factual_bio,
            json.dumps(r.notable_works, ensure_ascii=False),
            json.dumps(r.related_concept_ids, ensure_ascii=False),
            json.dumps([b.model_dump() for b in r.source_books], ensure_ascii=False),
            json.dumps(r.source_urls, ensure_ascii=False),
            r.sha256, r.snapshot_at, 0, "imagery_anchor",
            r.curation_status, int(r.fact_verified), r.reject_reason, r.quality_score,
            r.curation_notes, r.curated_at, r.curated_by,
            json.dumps(r.downstream_refs, ensure_ascii=False),
        )
        for r in records
    ]
    if not rows:
        return 0
    with _get_conn(db_path) as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO person_assets (
                id, name, aliases_json, primary_domain, nationality, active_era,
                factual_bio, notable_works_json, related_concept_ids_json,
                source_books_json, source_urls_json,
                sha256, snapshot_at, recommendable, role_in_graph,
                curation_status, fact_verified, reject_reason, quality_score,
                curation_notes, curated_at, curated_by, downstream_refs_json
            ) VALUES (
                ?, ?, ?, ?, ?, ?,
                ?, ?, ?,
                ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?
            )
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def load_all_items(db_path: Path = DB_PATH) -> List[ItemAssetRecord]:
    if not db_path.exists():
        return []
    with _get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM item_assets ORDER BY brand_slug, category, id").fetchall()
    return [_item_from_row(r) for r in rows]


def load_all_home(db_path: Path = DB_PATH) -> List[HomeAssetRecord]:
    if not db_path.exists():
        return []
    with _get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM home_assets ORDER BY brand_slug, id").fetchall()
    return [_home_from_row(r) for r in rows]


def load_all_arch(db_path: Path = DB_PATH) -> List[ArchAssetRecord]:
    if not db_path.exists():
        return []
    with _get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM arch_assets ORDER BY architect_slug, id").fetchall()
    return [_arch_from_row(r) for r in rows]


def load_all_concepts(db_path: Path = DB_PATH) -> List[ConceptAssetRecord]:
    if not db_path.exists():
        return []
    with _get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM concept_assets ORDER BY concept_kind, id").fetchall()
    return [_concept_from_row(r) for r in rows]


def load_all_persons(db_path: Path = DB_PATH) -> List[PersonAssetRecord]:
    if not db_path.exists():
        return []
    with _get_conn(db_path) as conn:
        rows = conn.execute("SELECT * FROM person_assets ORDER BY primary_domain, id").fetchall()
    return [_person_from_row(r) for r in rows]


DomainRecord = Union[ItemAssetRecord, HomeAssetRecord, ArchAssetRecord, ConceptAssetRecord, PersonAssetRecord]


def get_domain_record_by_id(
    domain: str,
    record_id: str,
    db_path: Path = DB_PATH,
) -> Optional[DomainRecord]:
    if not db_path.exists():
        return None
    table_map = {
        "items": ("item_assets", _item_from_row),
        "home": ("home_assets", _home_from_row),
        "arch": ("arch_assets", _arch_from_row),
        "concepts": ("concept_assets", _concept_from_row),
        "persons": ("person_assets", _person_from_row),
    }
    if domain not in table_map:
        raise ValueError(f"Unknown domain: {domain}")
    table, parser = table_map[domain]
    with _get_conn(db_path) as conn:
        row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
    return parser(row) if row else None


def find_domain_records_by_sha256(
    sha_prefix: str,
    *,
    domain: Optional[str] = None,
    db_path: Path = DB_PATH,
) -> List[Tuple[str, DomainRecord]]:
    cleaned = sha_prefix.strip().lower()
    if not cleaned or not db_path.exists():
        return []
    targets = [domain] if domain else ["items", "home", "arch", "concepts", "persons"]
    table_map = {
        "items": ("item_assets", _item_from_row),
        "home": ("home_assets", _home_from_row),
        "arch": ("arch_assets", _arch_from_row),
        "concepts": ("concept_assets", _concept_from_row),
        "persons": ("person_assets", _person_from_row),
    }
    results: List[Tuple[str, DomainRecord]] = []
    with _get_conn(db_path) as conn:
        for dom in targets:
            table, parser = table_map[dom]
            rows = conn.execute(
                f"SELECT * FROM {table} WHERE sha256 LIKE ? ORDER BY id",
                (f"{cleaned}%",),
            ).fetchall()
            for r in rows:
                results.append((dom, parser(r)))
    return results


def get_max_seq_for_prefix(table: str, prefix: str, db_path: Path = DB_PATH) -> int:
    if not db_path.exists():
        return 0
    if table not in ("item_assets", "home_assets", "arch_assets"):
        raise ValueError(f"Unsupported seq table: {table}")
    max_num = 0
    with _get_conn(db_path) as conn:
        rows = conn.execute(f"SELECT id FROM {table} WHERE id LIKE ?", (f"{prefix}-%",)).fetchall()
    for row in rows:
        m = re.search(r"-(\d+)$", row["id"])
        if m:
            max_num = max(max_num, int(m.group(1)))
    return max_num


# ---------------- sha256-keyed Multi-Domain Curation Ledger ----------------

def _has_domain_curation(rec: DomainRecord) -> bool:
    base = (
        rec.curation_status != "unreviewed"
        or bool(rec.fact_verified)
        or bool(rec.reject_reason)
        or rec.quality_score is not None
        or bool(rec.curation_notes)
        or bool(rec.downstream_refs)
    )
    if isinstance(rec, ItemAssetRecord):
        return (
            base
            or rec.item_shot_type != "unknown"
            or rec.color_cast != "unknown"
            or rec.color_reliable is not None
        )
    if isinstance(rec, (HomeAssetRecord, ArchAssetRecord)):
        return (
            base
            or rec.shot_type != "unknown"
            or rec.color_cast != "unknown"
            or rec.color_reliable is not None
        )
    return base


def _ledger_entry_from_domain_record(domain: str, rec: DomainRecord) -> Dict[str, Any]:
    entry: Dict[str, Any] = {
        "domain": domain,
        "last_known_id": rec.id,
        "curation_status": rec.curation_status,
        "fact_verified": rec.fact_verified,
        "reject_reason": rec.reject_reason,
        "quality_score": rec.quality_score,
        "curation_notes": rec.curation_notes,
        "curated_at": rec.curated_at,
        "curated_by": rec.curated_by,
        "downstream_refs": rec.downstream_refs,
    }
    if isinstance(rec, ItemAssetRecord):
        entry["item_shot_type"] = rec.item_shot_type
        entry["color_cast"] = rec.color_cast
        entry["color_reliable"] = rec.color_reliable
    elif isinstance(rec, (HomeAssetRecord, ArchAssetRecord)):
        entry["shot_type"] = rec.shot_type
        entry["color_cast"] = rec.color_cast
        entry["color_reliable"] = rec.color_reliable
    return entry


def load_domain_ledger(
    ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
) -> Dict[str, Dict[str, Any]]:
    if not ledger_path.exists():
        return {}
    try:
        raw = json.loads(ledger_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    entries = raw.get("entries") if isinstance(raw, dict) else None
    return entries if isinstance(entries, dict) else {}


def save_domain_ledger(
    entries: Dict[str, Dict[str, Any]],
    ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
) -> int:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": DOMAIN_LEDGER_SCHEMA_VERSION,
        "updated_at": _utc_now_iso(),
        "total_curated": len(entries),
        "entries": dict(sorted(entries.items())),
    }
    ledger_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(entries)


def sync_domain_ledger_from_db(
    db_path: Path = DB_PATH,
    ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
) -> int:
    entries = load_domain_ledger(ledger_path)
    all_sets: List[Tuple[str, List[DomainRecord]]] = [
        ("items", load_all_items(db_path)),
        ("home", load_all_home(db_path)),
        ("arch", load_all_arch(db_path)),
        ("concepts", load_all_concepts(db_path)),
        ("persons", load_all_persons(db_path)),
    ]
    for domain, records in all_sets:
        for rec in records:
            if _has_domain_curation(rec):
                entries[rec.sha256] = _ledger_entry_from_domain_record(domain, rec)
            elif rec.sha256 in entries:
                del entries[rec.sha256]
    return save_domain_ledger(entries, ledger_path)


def export_domain_snapshots(
    db_path: Path = DB_PATH,
    *,
    items_path: Optional[Path] = None,
    home_path: Optional[Path] = None,
    arch_path: Optional[Path] = None,
    concepts_path: Optional[Path] = None,
    persons_path: Optional[Path] = None,
) -> Dict[str, int]:
    """把五个领域表导出成 JSON 快照。

    没传路径时写到 db_path 所在目录：正式库（DATA/data/snapshot.db）就是 DATA/data/，
    测试传临时库时写到临时目录，不会覆盖真实快照。
    """
    base = Path(db_path).parent
    items_path = items_path or (ITEMS_SNAPSHOT_PATH if Path(db_path) == DB_PATH else base / ITEMS_SNAPSHOT_PATH.name)
    home_path = home_path or (HOME_SNAPSHOT_PATH if Path(db_path) == DB_PATH else base / HOME_SNAPSHOT_PATH.name)
    arch_path = arch_path or (ARCH_SNAPSHOT_PATH if Path(db_path) == DB_PATH else base / ARCH_SNAPSHOT_PATH.name)
    concepts_path = concepts_path or (CONCEPTS_SNAPSHOT_PATH if Path(db_path) == DB_PATH else base / CONCEPTS_SNAPSHOT_PATH.name)
    persons_path = persons_path or (PERSONS_SNAPSHOT_PATH if Path(db_path) == DB_PATH else base / PERSONS_SNAPSHOT_PATH.name)
    counts: Dict[str, int] = {}
    mapping = [
        ("items", load_all_items(db_path), items_path),
        ("home", load_all_home(db_path), home_path),
        ("arch", load_all_arch(db_path), arch_path),
        ("concepts", load_all_concepts(db_path), concepts_path),
        ("persons", load_all_persons(db_path), persons_path),
    ]
    for name, records, path in mapping:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps([r.model_dump() for r in records], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        counts[name] = len(records)
    return counts


# ---------------- Curation update ----------------

def update_domain_curation(
    domain: str,
    record_id: str,
    *,
    curation_status: Optional[str] = None,
    shot_type: Optional[str] = None,
    color_cast: Optional[str] = None,
    color_reliable: Optional[bool] = None,
    fact_verified: Optional[bool] = None,
    reject_reason: Optional[str] = None,
    quality_score: Optional[int] = None,
    curation_notes: Optional[str] = None,
    curated_by: Optional[str] = None,
    downstream_refs: Optional[Dict[str, str]] = None,
    db_path: Path = DB_PATH,
    ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
    export_snapshots: bool = True,
) -> Optional[DomainRecord]:
    existing = get_domain_record_by_id(domain, record_id, db_path)
    if existing is None:
        return None

    new_status = curation_status if curation_status is not None else existing.curation_status
    if new_status not in CURATION_STATUSES:
        raise ValueError(f"Invalid curation_status: {new_status}")

    new_fact_verified = fact_verified if fact_verified is not None else existing.fact_verified
    new_reject_reason = reject_reason if reject_reason is not None else existing.reject_reason
    if new_reject_reason not in DOMAIN_REJECT_REASONS:
        raise ValueError(f"Invalid reject_reason: {new_reject_reason}")
    if new_status in ("approved", "featured", "unreviewed") and reject_reason is None:
        new_reject_reason = ""

    new_score = quality_score if quality_score is not None else existing.quality_score
    if new_score is not None and not (1 <= new_score <= 5):
        raise ValueError(f"Invalid quality_score: {new_score}")

    new_notes = curation_notes if curation_notes is not None else existing.curation_notes
    new_by = curated_by if curated_by is not None else (existing.curated_by or "manual")
    new_refs = dict(existing.downstream_refs)
    if downstream_refs is not None:
        new_refs.update(downstream_refs)
    new_curated_at = _utc_now_iso() if new_status != "unreviewed" or new_notes or new_fact_verified else None

    if domain == "items":
        assert isinstance(existing, ItemAssetRecord)
        new_shot = shot_type if shot_type is not None else existing.item_shot_type
        if new_shot not in ITEM_SHOT_TYPES:
            raise ValueError(f"Invalid items shot_type: {new_shot}")

        new_color_cast = color_cast if color_cast is not None else existing.color_cast
        if new_color_cast not in COLOR_CASTS:
            raise ValueError(f"Invalid color_cast: {new_color_cast}")

        new_color_reliable = color_reliable if color_reliable is not None else existing.color_reliable
        if new_color_cast in UNRELIABLE_COLOR_CASTS:
            if color_reliable is True:
                raise ValueError(f"color_cast={new_color_cast} implies color_reliable=false")
            new_color_reliable = False

        with _get_conn(db_path) as conn:
            conn.execute(
                """
                UPDATE item_assets
                SET curation_status = ?, item_shot_type = ?, color_cast = ?, color_reliable = ?,
                    fact_verified = ?, reject_reason = ?, quality_score = ?,
                    curation_notes = ?, curated_at = ?, curated_by = ?, downstream_refs_json = ?
                WHERE id = ?
                """,
                (
                    new_status, new_shot, new_color_cast,
                    None if new_color_reliable is None else int(new_color_reliable),
                    int(new_fact_verified), new_reject_reason, new_score,
                    new_notes, new_curated_at, new_by,
                    json.dumps(new_refs, ensure_ascii=False), record_id,
                ),
            )
            conn.commit()
    elif domain in ("home", "arch"):
        assert isinstance(existing, (HomeAssetRecord, ArchAssetRecord))
        allowed_shots = HOME_SHOT_TYPES if domain == "home" else ARCH_SHOT_TYPES
        new_shot = shot_type if shot_type is not None else existing.shot_type
        if new_shot not in allowed_shots:
            raise ValueError(f"Invalid {domain} shot_type: {new_shot}")

        new_color_cast = color_cast if color_cast is not None else existing.color_cast
        if new_color_cast not in COLOR_CASTS:
            raise ValueError(f"Invalid color_cast: {new_color_cast}")

        new_color_reliable = color_reliable if color_reliable is not None else existing.color_reliable
        if new_color_cast in UNRELIABLE_COLOR_CASTS:
            if color_reliable is True:
                raise ValueError(f"color_cast={new_color_cast} implies color_reliable=false")
            new_color_reliable = False

        table = "home_assets" if domain == "home" else "arch_assets"
        with _get_conn(db_path) as conn:
            conn.execute(
                f"""
                UPDATE {table}
                SET curation_status = ?, shot_type = ?, color_cast = ?, color_reliable = ?,
                    fact_verified = ?, reject_reason = ?, quality_score = ?,
                    curation_notes = ?, curated_at = ?, curated_by = ?, downstream_refs_json = ?
                WHERE id = ?
                """,
                (
                    new_status, new_shot, new_color_cast,
                    None if new_color_reliable is None else int(new_color_reliable),
                    int(new_fact_verified), new_reject_reason, new_score,
                    new_notes, new_curated_at, new_by,
                    json.dumps(new_refs, ensure_ascii=False), record_id,
                ),
            )
            conn.commit()
    elif domain in ("concepts", "persons"):
        table = "concept_assets" if domain == "concepts" else "person_assets"
        with _get_conn(db_path) as conn:
            conn.execute(
                f"""
                UPDATE {table}
                SET curation_status = ?, fact_verified = ?, reject_reason = ?,
                    quality_score = ?, curation_notes = ?, curated_at = ?,
                    curated_by = ?, downstream_refs_json = ?
                WHERE id = ?
                """,
                (
                    new_status, int(new_fact_verified), new_reject_reason,
                    new_score, new_notes, new_curated_at,
                    new_by, json.dumps(new_refs, ensure_ascii=False), record_id,
                ),
            )
            conn.commit()
    else:
        raise ValueError(f"Unknown domain: {domain}")

    updated = get_domain_record_by_id(domain, record_id, db_path)
    if updated is not None:
        ledger = load_domain_ledger(ledger_path)
        if _has_domain_curation(updated):
            ledger[updated.sha256] = _ledger_entry_from_domain_record(domain, updated)
        elif updated.sha256 in ledger:
            del ledger[updated.sha256]
        save_domain_ledger(ledger, ledger_path)
        if export_snapshots:
            export_domain_snapshots(db_path)
    return updated
