from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.config import (
    COLOR_CASTS,
    CURATION_LEDGER_PATH,
    CURATION_SCHEMA_VERSION,
    CURATION_STATUSES,
    DB_PATH,
    JSON_SNAPSHOT_PATH,
    SHOT_TYPES,
    SOURCE_CONTEXTS,
    UNRELIABLE_COLOR_CASTS,
    VIEW_ANGLES,
    VISIBLE_CATEGORIES,
)
from src.models import LookRecord


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS looks (
    id TEXT PRIMARY KEY,
    brand TEXT NOT NULL,
    brand_slug TEXT NOT NULL,
    source TEXT NOT NULL,
    season TEXT NOT NULL,
    collection TEXT NOT NULL,
    look_number INTEGER,
    gender TEXT NOT NULL,
    styles_json TEXT NOT NULL,
    tags_json TEXT NOT NULL,
    dominant_colors_json TEXT NOT NULL,
    color_families_json TEXT NOT NULL,
    image_path TEXT NOT NULL,
    image_url TEXT NOT NULL,
    thumb_path TEXT NOT NULL,
    thumb_url TEXT NOT NULL,
    original_image_url TEXT NOT NULL,
    source_page_url TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    aspect_ratio REAL NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    dhash TEXT NOT NULL,
    snapshot_at TEXT NOT NULL,
    curation_status TEXT NOT NULL DEFAULT 'unreviewed',
    shot_type TEXT NOT NULL DEFAULT 'unknown',
    reject_reason TEXT NOT NULL DEFAULT '',
    quality_score INTEGER,
    curation_notes TEXT NOT NULL DEFAULT '',
    curated_at TEXT,
    curated_by TEXT NOT NULL DEFAULT '',
    downstream_refs_json TEXT NOT NULL DEFAULT '{}',
    source_context TEXT NOT NULL DEFAULT 'unknown',
    view_angle TEXT NOT NULL DEFAULT 'unknown',
    visible_categories_json TEXT NOT NULL DEFAULT '[]',
    color_reliable INTEGER,
    color_cast TEXT NOT NULL DEFAULT 'unknown'
);

CREATE INDEX IF NOT EXISTS idx_looks_brand_slug ON looks(brand_slug);
CREATE INDEX IF NOT EXISTS idx_looks_source ON looks(source);
CREATE INDEX IF NOT EXISTS idx_looks_season ON looks(season);
CREATE INDEX IF NOT EXISTS idx_looks_gender ON looks(gender);
CREATE INDEX IF NOT EXISTS idx_looks_dhash ON looks(dhash);
"""

MIGRATION_COLUMNS: List[Tuple[str, str]] = [
    ("curation_status", "TEXT NOT NULL DEFAULT 'unreviewed'"),
    ("shot_type", "TEXT NOT NULL DEFAULT 'unknown'"),
    ("reject_reason", "TEXT NOT NULL DEFAULT ''"),
    ("quality_score", "INTEGER"),
    ("curation_notes", "TEXT NOT NULL DEFAULT ''"),
    ("curated_at", "TEXT"),
    ("curated_by", "TEXT NOT NULL DEFAULT ''"),
    ("downstream_refs_json", "TEXT NOT NULL DEFAULT '{}'"),
    # curation schema v2
    ("source_context", "TEXT NOT NULL DEFAULT 'unknown'"),
    ("view_angle", "TEXT NOT NULL DEFAULT 'unknown'"),
    ("visible_categories_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("color_reliable", "INTEGER"),
    ("color_cast", "TEXT NOT NULL DEFAULT 'unknown'"),
]

POST_MIGRATION_SQL = """
CREATE INDEX IF NOT EXISTS idx_looks_curation_status ON looks(curation_status);
CREATE INDEX IF NOT EXISTS idx_looks_shot_type ON looks(shot_type);
CREATE INDEX IF NOT EXISTS idx_looks_source_context ON looks(source_context);
CREATE INDEX IF NOT EXISTS idx_looks_view_angle ON looks(view_angle);

CREATE VIEW IF NOT EXISTS fitmvp_ready_looks AS
SELECT *
FROM looks
WHERE curation_status IN ('approved', 'featured');

CREATE VIEW IF NOT EXISTS unreviewed_looks AS
SELECT *
FROM looks
WHERE curation_status = 'unreviewed';

CREATE VIEW IF NOT EXISTS rejected_looks AS
SELECT *
FROM looks
WHERE curation_status = 'rejected';
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def ensure_schema(conn: sqlite3.Connection) -> bool:
    """Create tables if missing and safely migrate older snapshot.db files in-place."""
    conn.executescript(SCHEMA_SQL)
    existing_cols = {row["name"] for row in conn.execute("PRAGMA table_info(looks)").fetchall()}
    migrated = False
    for col_name, col_def in MIGRATION_COLUMNS:
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE looks ADD COLUMN {col_name} {col_def}")
            migrated = True
    conn.executescript(POST_MIGRATION_SQL)
    from src.domain_db import ensure_domain_schema

    ensure_domain_schema(conn)
    conn.commit()
    return migrated


def init_db(db_path: Path = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        return ensure_schema(conn)


def reset_db(db_path: Path = DB_PATH) -> None:
    if db_path.exists():
        db_path.unlink()
    init_db(db_path)


def _record_to_row(r: LookRecord) -> Tuple[Any, ...]:
    return (
        r.id,
        r.brand,
        r.brand_slug,
        r.source,
        r.season,
        r.collection,
        r.look_number,
        r.gender,
        json.dumps(r.styles, ensure_ascii=False),
        json.dumps(r.tags, ensure_ascii=False),
        json.dumps(r.dominant_colors, ensure_ascii=False),
        json.dumps(r.color_families, ensure_ascii=False),
        r.image_path,
        r.image_url,
        r.thumb_path,
        r.thumb_url,
        r.original_image_url,
        r.source_page_url,
        r.width,
        r.height,
        r.aspect_ratio,
        r.file_size_bytes,
        r.sha256,
        r.dhash,
        r.snapshot_at,
        r.curation_status,
        r.shot_type,
        r.reject_reason,
        r.quality_score,
        r.curation_notes,
        r.curated_at,
        r.curated_by,
        json.dumps(r.downstream_refs, ensure_ascii=False),
        r.source_context,
        r.view_angle,
        json.dumps(list(r.visible_categories), ensure_ascii=False),
        None if r.color_reliable is None else int(r.color_reliable),
        r.color_cast,
    )


def insert_looks(records: Iterable[LookRecord], db_path: Path = DB_PATH) -> int:
    init_db(db_path)
    rows = [_record_to_row(r) for r in records]
    if not rows:
        return 0
    with get_connection(db_path) as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO looks (
                id, brand, brand_slug, source, season, collection, look_number,
                gender, styles_json, tags_json, dominant_colors_json, color_families_json,
                image_path, image_url, thumb_path, thumb_url,
                original_image_url, source_page_url,
                width, height, aspect_ratio, file_size_bytes, sha256, dhash, snapshot_at,
                curation_status, shot_type, reject_reason, quality_score,
                curation_notes, curated_at, curated_by, downstream_refs_json,
                source_context, view_angle, visible_categories_json, color_reliable, color_cast
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?, ?
            )
            """,
            rows,
        )
        conn.commit()
    return len(rows)


def _row_to_record(row: sqlite3.Row) -> LookRecord:
    keys = set(row.keys())
    downstream_raw = row["downstream_refs_json"] if "downstream_refs_json" in keys else "{}"
    try:
        downstream_refs = json.loads(downstream_raw) if downstream_raw else {}
    except json.JSONDecodeError:
        downstream_refs = {}
    visible_raw = row["visible_categories_json"] if "visible_categories_json" in keys else "[]"
    try:
        visible_categories = json.loads(visible_raw) if visible_raw else []
    except json.JSONDecodeError:
        visible_categories = []
    color_reliable_raw = row["color_reliable"] if "color_reliable" in keys else None

    return LookRecord(
        id=row["id"],
        brand=row["brand"],
        brand_slug=row["brand_slug"],
        source=row["source"],
        season=row["season"],
        collection=row["collection"],
        look_number=row["look_number"],
        gender=row["gender"],
        styles=json.loads(row["styles_json"]),
        tags=json.loads(row["tags_json"]),
        dominant_colors=json.loads(row["dominant_colors_json"]),
        color_families=json.loads(row["color_families_json"]),
        image_path=row["image_path"],
        image_url=row["image_url"],
        thumb_path=row["thumb_path"],
        thumb_url=row["thumb_url"],
        original_image_url=row["original_image_url"],
        source_page_url=row["source_page_url"],
        width=row["width"],
        height=row["height"],
        aspect_ratio=row["aspect_ratio"],
        file_size_bytes=row["file_size_bytes"],
        sha256=row["sha256"],
        dhash=row["dhash"],
        snapshot_at=row["snapshot_at"],
        curation_status=row["curation_status"] if "curation_status" in keys and row["curation_status"] else "unreviewed",
        shot_type=row["shot_type"] if "shot_type" in keys and row["shot_type"] else "unknown",
        reject_reason=row["reject_reason"] if "reject_reason" in keys and row["reject_reason"] else "",
        quality_score=row["quality_score"] if "quality_score" in keys else None,
        curation_notes=row["curation_notes"] if "curation_notes" in keys and row["curation_notes"] else "",
        curated_at=row["curated_at"] if "curated_at" in keys else None,
        curated_by=row["curated_by"] if "curated_by" in keys and row["curated_by"] else "",
        downstream_refs=downstream_refs,
        source_context=row["source_context"] if "source_context" in keys and row["source_context"] else "unknown",
        view_angle=row["view_angle"] if "view_angle" in keys and row["view_angle"] else "unknown",
        visible_categories=visible_categories,
        color_reliable=None if color_reliable_raw is None else bool(color_reliable_raw),
        color_cast=row["color_cast"] if "color_cast" in keys and row["color_cast"] else "unknown",
    )


def normalize_visible_categories(values: Optional[Iterable[str]]) -> List[str]:
    """Validate, de-duplicate and canonically order visible_categories."""
    if values is None:
        return []
    if isinstance(values, str):
        values = [v for v in re.split(r"[,\s]+", values) if v]
    cleaned = {str(v).strip().lower() for v in values if str(v).strip()}
    unknown = sorted(cleaned - set(VISIBLE_CATEGORIES))
    if unknown:
        raise ValueError(f"Invalid visible_categories: {', '.join(unknown)}")
    return [c for c in VISIBLE_CATEGORIES if c in cleaned]


def load_all_looks(db_path: Path = DB_PATH) -> List[LookRecord]:
    if not db_path.exists():
        return []
    with get_connection(db_path) as conn:
        ensure_schema(conn)
        rows = conn.execute("SELECT * FROM looks ORDER BY brand_slug, season, id").fetchall()
    return [_row_to_record(row) for row in rows]


def get_look_by_id(look_id: str, db_path: Path = DB_PATH) -> Optional[LookRecord]:
    if not db_path.exists():
        return None
    with get_connection(db_path) as conn:
        ensure_schema(conn)
        row = conn.execute("SELECT * FROM looks WHERE id = ?", (look_id,)).fetchone()
    return _row_to_record(row) if row else None


def find_looks_by_sha256(sha_prefix: str, db_path: Path = DB_PATH) -> List[LookRecord]:
    cleaned = sha_prefix.strip().lower()
    if not cleaned or not db_path.exists():
        return []
    with get_connection(db_path) as conn:
        ensure_schema(conn)
        rows = conn.execute(
            "SELECT * FROM looks WHERE sha256 LIKE ? ORDER BY id",
            (f"{cleaned}%",),
        ).fetchall()
    return [_row_to_record(row) for row in rows]


def _has_curation_data(rec: LookRecord) -> bool:
    return (
        rec.curation_status != "unreviewed"
        or rec.shot_type != "unknown"
        or bool(rec.reject_reason)
        or rec.quality_score is not None
        or bool(rec.curation_notes)
        or bool(rec.downstream_refs)
        or rec.source_context != "unknown"
        or rec.view_angle != "unknown"
        or bool(rec.visible_categories)
        or rec.color_reliable is not None
        or rec.color_cast != "unknown"
    )


def _curation_entry_from_record(rec: LookRecord) -> Dict[str, Any]:
    return {
        "last_known_id": rec.id,
        "brand_slug": rec.brand_slug,
        "curation_status": rec.curation_status,
        "shot_type": rec.shot_type,
        "reject_reason": rec.reject_reason,
        "quality_score": rec.quality_score,
        "curation_notes": rec.curation_notes,
        "curated_at": rec.curated_at,
        "curated_by": rec.curated_by,
        "downstream_refs": rec.downstream_refs,
        "source_context": rec.source_context,
        "view_angle": rec.view_angle,
        "visible_categories": list(rec.visible_categories),
        "color_reliable": rec.color_reliable,
        "color_cast": rec.color_cast,
    }


def load_curation_ledger(ledger_path: Path = CURATION_LEDGER_PATH) -> Dict[str, Dict[str, Any]]:
    if not ledger_path.exists():
        return {}
    try:
        raw = json.loads(ledger_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    entries = raw.get("entries") if isinstance(raw, dict) else None
    return entries if isinstance(entries, dict) else {}


def save_curation_ledger(
    entries: Dict[str, Dict[str, Any]],
    ledger_path: Path = CURATION_LEDGER_PATH,
) -> int:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": CURATION_SCHEMA_VERSION,
        "updated_at": _utc_now_iso(),
        "total_curated": len(entries),
        "entries": dict(sorted(entries.items())),
    }
    ledger_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(entries)


def sync_ledger_from_db(
    db_path: Path = DB_PATH,
    ledger_path: Path = CURATION_LEDGER_PATH,
) -> int:
    """Persist all non-default curation records from SQLite into the sha256-keyed ledger."""
    entries = load_curation_ledger(ledger_path)
    for rec in load_all_looks(db_path):
        if _has_curation_data(rec):
            entries[rec.sha256] = _curation_entry_from_record(rec)
        elif rec.sha256 in entries:
            # Explicit reset back to unreviewed clears the override
            del entries[rec.sha256]
    return save_curation_ledger(entries, ledger_path)


def apply_curation_ledger_to_record(
    rec: LookRecord,
    ledger: Dict[str, Dict[str, Any]],
) -> LookRecord:
    entry = ledger.get(rec.sha256)
    if not entry:
        return rec
    return rec.model_copy(
        update={
            "curation_status": entry.get("curation_status", rec.curation_status),
            "shot_type": entry.get("shot_type", rec.shot_type),
            "reject_reason": entry.get("reject_reason", rec.reject_reason),
            "quality_score": entry.get("quality_score", rec.quality_score),
            "curation_notes": entry.get("curation_notes", rec.curation_notes),
            "curated_at": entry.get("curated_at", rec.curated_at),
            "curated_by": entry.get("curated_by", rec.curated_by),
            "downstream_refs": entry.get("downstream_refs", rec.downstream_refs),
            # v1 ledger entries lack these keys → keep record defaults
            "source_context": entry.get("source_context", rec.source_context),
            "view_angle": entry.get("view_angle", rec.view_angle),
            "visible_categories": entry.get("visible_categories", rec.visible_categories),
            "color_reliable": entry.get("color_reliable", rec.color_reliable),
            "color_cast": entry.get("color_cast", rec.color_cast),
        }
    )


def update_look_curation(
    look_id: str,
    *,
    curation_status: Optional[str] = None,
    shot_type: Optional[str] = None,
    reject_reason: Optional[str] = None,
    quality_score: Optional[int] = None,
    clear_quality_score: bool = False,
    curation_notes: Optional[str] = None,
    curated_by: Optional[str] = None,
    downstream_refs: Optional[Dict[str, str]] = None,
    source_context: Optional[str] = None,
    view_angle: Optional[str] = None,
    visible_categories: Optional[Iterable[str]] = None,
    color_reliable: Optional[bool] = None,
    color_cast: Optional[str] = None,
    db_path: Path = DB_PATH,
    ledger_path: Path = CURATION_LEDGER_PATH,
    json_path: Optional[Path] = JSON_SNAPSHOT_PATH,
) -> Optional[LookRecord]:
    existing = get_look_by_id(look_id, db_path)
    if existing is None:
        return None

    new_status = curation_status if curation_status is not None else existing.curation_status
    if new_status not in CURATION_STATUSES:
        raise ValueError(f"Invalid curation_status: {new_status}")

    new_shot = shot_type if shot_type is not None else existing.shot_type
    if new_shot not in SHOT_TYPES:
        raise ValueError(f"Invalid shot_type: {new_shot}")

    new_source_context = source_context if source_context is not None else existing.source_context
    if new_source_context not in SOURCE_CONTEXTS:
        raise ValueError(f"Invalid source_context: {new_source_context}")

    new_view_angle = view_angle if view_angle is not None else existing.view_angle
    if new_view_angle not in VIEW_ANGLES:
        raise ValueError(f"Invalid view_angle: {new_view_angle}")

    new_visible = (
        normalize_visible_categories(visible_categories)
        if visible_categories is not None
        else list(existing.visible_categories)
    )

    new_color_cast = color_cast if color_cast is not None else existing.color_cast
    if new_color_cast not in COLOR_CASTS:
        raise ValueError(f"Invalid color_cast: {new_color_cast}")
    new_color_reliable = color_reliable if color_reliable is not None else existing.color_reliable
    if new_color_cast in UNRELIABLE_COLOR_CASTS:
        if color_reliable is True:
            raise ValueError(f"color_cast={new_color_cast} implies color_reliable=false")
        new_color_reliable = False

    new_reject_reason = reject_reason if reject_reason is not None else existing.reject_reason
    if new_status in ("approved", "featured", "unreviewed") and reject_reason is None:
        new_reject_reason = ""

    if clear_quality_score:
        new_score = None
    elif quality_score is not None:
        new_score = quality_score
    else:
        new_score = existing.quality_score

    new_notes = curation_notes if curation_notes is not None else existing.curation_notes
    new_by = curated_by if curated_by is not None else (existing.curated_by or "manual")
    new_refs = dict(existing.downstream_refs)
    if downstream_refs is not None:
        new_refs.update(downstream_refs)
    new_curated_at = (
        _utc_now_iso()
        if new_status != "unreviewed"
        or new_shot != "unknown"
        or new_notes
        or new_source_context != "unknown"
        or new_view_angle != "unknown"
        or new_visible
        or new_color_cast != "unknown"
        or new_color_reliable is not None
        else None
    )

    with get_connection(db_path) as conn:
        ensure_schema(conn)
        conn.execute(
            """
            UPDATE looks
            SET curation_status = ?,
                shot_type = ?,
                reject_reason = ?,
                quality_score = ?,
                curation_notes = ?,
                curated_at = ?,
                curated_by = ?,
                downstream_refs_json = ?,
                source_context = ?,
                view_angle = ?,
                visible_categories_json = ?,
                color_reliable = ?,
                color_cast = ?
            WHERE id = ?
            """,
            (
                new_status,
                new_shot,
                new_reject_reason,
                new_score,
                new_notes,
                new_curated_at,
                new_by,
                json.dumps(new_refs, ensure_ascii=False),
                new_source_context,
                new_view_angle,
                json.dumps(new_visible, ensure_ascii=False),
                None if new_color_reliable is None else int(new_color_reliable),
                new_color_cast,
                look_id,
            ),
        )
        conn.commit()

    updated = get_look_by_id(look_id, db_path)
    if updated is not None:
        ledger = load_curation_ledger(ledger_path)
        if _has_curation_data(updated):
            ledger[updated.sha256] = _curation_entry_from_record(updated)
        elif updated.sha256 in ledger:
            del ledger[updated.sha256]
        save_curation_ledger(ledger, ledger_path)
        if json_path is not None:
            export_json_snapshot(db_path, json_path)
    return updated


def get_max_seq_by_brand_season(db_path: Path = DB_PATH) -> Dict[Tuple[str, str], int]:
    """Return the highest numeric sequence suffix per (brand_slug, season_slug) for drift-free incremental IDs."""
    seq_map: Dict[Tuple[str, str], int] = {}
    for rec in load_all_looks(db_path):
        season_slug = re.sub(r"[^a-z0-9]+", "_", rec.season.lower()).strip("_") or "unknown"
        m = re.search(r"-(\d+)$", rec.id)
        num = int(m.group(1)) if m else 0
        key = (rec.brand_slug, season_slug)
        if num > seq_map.get(key, 0):
            seq_map[key] = num
    return seq_map


def export_json_snapshot(
    db_path: Path = DB_PATH,
    json_path: Path = JSON_SNAPSHOT_PATH,
) -> int:
    records = load_all_looks(db_path)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    payload = [r.model_dump() for r in records]
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(records)
