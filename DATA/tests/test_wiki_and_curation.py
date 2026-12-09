from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from src.api import main as api_main
from src.db import (
    apply_curation_ledger_to_record,
    find_looks_by_sha256,
    get_connection,
    init_db,
    insert_looks,
    load_all_looks,
    load_curation_ledger,
    update_look_curation,
)
from src.models import LookRecord
from src.pipeline.import_local import import_local_directory
from src.wiki.manager import (
    BRAND_TRAITS_END,
    BRAND_TRAITS_START,
    MANUAL_END,
    MANUAL_START,
    export_for_fitmvp,
    format_fitmvp_sources_rows,
    lint_data_and_wiki,
    sync_wiki,
)


def _make_jpeg_bytes(color: tuple[int, int, int], size: tuple[int, int] = (900, 1200)) -> bytes:
    import io

    img = Image.new("RGB", size, color)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _seed_isolated_env(tmp_path: Path) -> dict[str, Path]:
    data_dir = tmp_path / "data"
    images_dir = data_dir / "images"
    thumbs_dir = data_dir / "thumbs"
    db_path = data_dir / "snapshot.db"
    json_path = data_dir / "snapshot.json"
    ledger_path = data_dir / "curation_ledger.json"
    wiki_dir = tmp_path / "wiki"
    images_dir.mkdir(parents=True)
    thumbs_dir.mkdir(parents=True)

    records: list[LookRecord] = []
    samples = [
        ("auralee-aw25-001", "Auralee", "auralee", "AW25", (30, 35, 40)),
        ("auralee-aw25-002", "Auralee", "auralee", "AW25", (210, 200, 185)),
        ("our_legacy-aw25-001", "Our Legacy", "our_legacy", "AW25", (70, 55, 45)),
        ("lemaire-ss26-001", "Lemaire", "lemaire", "SS26", (120, 125, 118)),
    ]
    for idx, (look_id, brand, slug, season, rgb) in enumerate(samples, start=1):
        raw = _make_jpeg_bytes(rgb)
        sha = hashlib.sha256(raw).hexdigest()
        rel_img = f"images/{slug}/{season.lower()}/{look_id}.jpg"
        rel_thumb = f"thumbs/{slug}/{season.lower()}/{look_id}.webp"
        abs_img = data_dir / rel_img
        abs_thumb = data_dir / rel_thumb
        abs_img.parent.mkdir(parents=True, exist_ok=True)
        abs_thumb.parent.mkdir(parents=True, exist_ok=True)
        abs_img.write_bytes(raw)
        Image.new("RGB", (480, 640), rgb).save(abs_thumb, format="WEBP")

        records.append(
            LookRecord(
                id=look_id,
                brand=brand,
                brand_slug=slug,
                source=f"{slug}_official",
                season=season,
                collection=f"{brand} {season}",
                look_number=idx,
                gender="menswear",
                styles=["minimalist", "japanese_clean"],
                tags=[slug, "minimalist"],
                dominant_colors=["#222222"],
                color_families=["black"],
                image_path=rel_img,
                image_url=f"/{rel_img}",
                thumb_path=rel_thumb,
                thumb_url=f"/{rel_thumb}",
                original_image_url=f"https://example.com/{look_id}.jpg",
                source_page_url=f"https://example.com/{slug}/{season}",
                width=900,
                height=1200,
                aspect_ratio=0.75,
                file_size_bytes=len(raw),
                sha256=sha,
                dhash=f"{idx:016x}",
                snapshot_at="2026-12-08T14:00:00Z",
            )
        )

    insert_looks(records, db_path)
    return {
        "data_dir": data_dir,
        "images_dir": images_dir,
        "thumbs_dir": thumbs_dir,
        "db_path": db_path,
        "json_path": json_path,
        "ledger_path": ledger_path,
        "wiki_dir": wiki_dir,
    }


def test_legacy_db_auto_migration_and_views(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        """
        CREATE TABLE looks (
            id TEXT PRIMARY KEY, brand TEXT NOT NULL, brand_slug TEXT NOT NULL,
            source TEXT NOT NULL, season TEXT NOT NULL, collection TEXT NOT NULL,
            look_number INTEGER, gender TEXT NOT NULL, styles_json TEXT NOT NULL,
            tags_json TEXT NOT NULL, dominant_colors_json TEXT NOT NULL,
            color_families_json TEXT NOT NULL, image_path TEXT NOT NULL,
            image_url TEXT NOT NULL, thumb_path TEXT NOT NULL, thumb_url TEXT NOT NULL,
            original_image_url TEXT NOT NULL, source_page_url TEXT NOT NULL,
            width INTEGER NOT NULL, height INTEGER NOT NULL, aspect_ratio REAL NOT NULL,
            file_size_bytes INTEGER NOT NULL, sha256 TEXT NOT NULL UNIQUE,
            dhash TEXT NOT NULL, snapshot_at TEXT NOT NULL
        );
        """
    )
    conn.execute(
        """
        INSERT INTO looks VALUES (
            'auralee-2025-001', 'Auralee', 'auralee', 'auralee_official', '2025',
            'Auralee 2025', 1, 'unisex', '["minimalist"]', '["auralee"]',
            '["#111111"]', '["black"]', 'images/auralee/2025/auralee-2025-001.jpg',
            '/images/auralee/2025/auralee-2025-001.jpg',
            'thumbs/auralee/2025/auralee-2025-001.webp',
            '/thumbs/auralee/2025/auralee-2025-001.webp',
            'https://example.com/1.jpg', 'https://example.com/1',
            900, 1200, 0.75, 100000, 'abcdef1234567890', '0000000000000001',
            '2026-12-08T13:00:00Z'
        );
        """
    )
    conn.commit()
    conn.close()

    migrated = init_db(db_path)
    assert migrated is True
    looks = load_all_looks(db_path)
    assert len(looks) == 1
    assert looks[0].curation_status == "unreviewed"
    assert looks[0].shot_type == "unknown"

    # fitmvp_ready_looks view starts empty when all rows are unreviewed
    with get_connection(db_path) as c:
        ready_count = c.execute("SELECT COUNT(*) FROM fitmvp_ready_looks").fetchone()[0]
    assert ready_count == 0


def test_curation_ledger_wiki_sync_and_fitmvp_export(tmp_path: Path) -> None:
    env = _seed_isolated_env(tmp_path)
    db_path = env["db_path"]
    ledger_path = env["ledger_path"]
    json_path = env["json_path"]
    wiki_dir = env["wiki_dir"]

    # Curate 3 items: 1 featured, 1 approved, 1 rejected; leave 1 unreviewed
    r1 = update_look_curation(
        "auralee-aw25-001",
        curation_status="featured",
        shot_type="full_body",
        quality_score=5,
        curation_notes="正面全身、自然光清晰",
        curated_by="llm_triage",
        source_context="lookbook",
        view_angle="front",
        visible_categories=["footwear", "outerwear", "bottom", "outerwear"],
        color_cast="none",
        color_reliable=True,
        db_path=db_path,
        ledger_path=ledger_path,
        json_path=json_path,
    )
    r2 = update_look_curation(
        "our_legacy-aw25-001",
        curation_status="approved",
        shot_type="three_quarter",
        quality_score=4,
        curation_notes="大半身、鞋出框",
        curated_by="human_ui",
        source_context="pdp_on_model",
        view_angle="three_quarter",
        visible_categories=["top", "bottom"],
        color_cast="warm",
        color_reliable=False,
        db_path=db_path,
        ledger_path=ledger_path,
        json_path=json_path,
    )
    r3 = update_look_curation(
        "auralee-aw25-002",
        curation_status="rejected",
        shot_type="flatlay_product",
        reject_reason="flatlay_product",
        curation_notes="单品平铺图",
        curated_by="llm_triage",
        db_path=db_path,
        ledger_path=ledger_path,
        json_path=json_path,
    )
    assert r1 is not None and r2 is not None and r3 is not None

    # Verify SQLite fitmvp_ready_looks view only exposes approved + featured
    with get_connection(db_path) as conn:
        ready_ids = [row["id"] for row in conn.execute("SELECT id FROM fitmvp_ready_looks ORDER BY id").fetchall()]
    assert ready_ids == ["auralee-aw25-001", "our_legacy-aw25-001"]

    # Verify sha256-keyed ledger survives rebuild re-attachment
    ledger = load_curation_ledger(ledger_path)
    assert r1.sha256 in ledger and r3.sha256 in ledger
    fresh_clone = r1.model_copy(update={"curation_status": "unreviewed", "shot_type": "unknown", "curation_notes": ""})
    restored = apply_curation_ledger_to_record(fresh_clone, ledger)
    assert restored.curation_status == "featured"
    assert restored.shot_type == "full_body"
    assert restored.quality_score == 5
    # v2 fields: normalized (dedup + canonical order) and restored from the sha256 ledger
    assert r1.visible_categories == ["outerwear", "bottom", "footwear"]
    assert restored.source_context == "lookbook"
    assert restored.view_angle == "front"
    assert restored.visible_categories == ["outerwear", "bottom", "footwear"]
    assert restored.color_reliable is True and restored.color_cast == "none"
    assert r2.color_reliable is False

    # Verify sha256 prefix lookup
    found = find_looks_by_sha256(r1.sha256[:12], db_path)
    assert len(found) == 1 and found[0].id == "auralee-aw25-001"

    # Sync wiki and verify manual notes preservation
    res = sync_wiki(db_path=db_path, wiki_dir=wiki_dir, manifest_path=tmp_path / "missing.json", probe_report_path=tmp_path / "missing_probe.json")
    assert res["ready_looks"] == 2
    assert res["rejected"] == 1
    assert res["unreviewed"] == 1
    assert (wiki_dir / "index.md").exists()
    assert (wiki_dir / "catalog" / "approved.md").exists()
    assert (wiki_dir / "catalog" / "rejected.md").exists()

    auralee_doc = wiki_dir / "brands" / "auralee.md"
    original_md = auralee_doc.read_text(encoding="utf-8")
    custom_note = "Auralee AW25 棚拍光线非常稳定，适合优先拆图。"
    patched_md = original_md.replace(
        original_md[original_md.index(MANUAL_START) : original_md.index(MANUAL_END) + len(MANUAL_END)],
        f"{MANUAL_START}\n{custom_note}\n{MANUAL_END}",
    )
    auralee_doc.write_text(patched_md, encoding="utf-8")
    sync_wiki(db_path=db_path, wiki_dir=wiki_dir, manifest_path=tmp_path / "missing.json", probe_report_path=tmp_path / "missing_probe.json")
    assert custom_note in auralee_doc.read_text(encoding="utf-8")

    # Export for FitMVP: simulate FitMVP/looks_db/sources.md already having r1
    fitmvp_sources = tmp_path / "sources.md"
    fitmvp_sources.write_text(
        "| 源 ID | sha256 | 原图路径 | 来源 | 来源页 | 登记日期 | 状态 | 派生卡片 | 入库日期 | 备注 |\n"
        "|---|---|---|---|---|---|---|---|---|---|\n"
        f"| auralee-aw25-001 | {r1.sha256[:12]} | DATA/data/{r1.image_path} | Auralee · AW25 | {r1.source_page_url} | 2026-12-08 | pending | - | - | - |\n",
        encoding="utf-8",
    )
    exported = export_for_fitmvp(
        db_path=db_path,
        fitmvp_sources_path=fitmvp_sources,
        limit=10,
        mark_exported=True,
        ledger_path=ledger_path,
        json_path=json_path,
        log_path=wiki_dir / "log.md",
    )
    # Only r2 should be exported (r1 already in sources.md, r3 rejected, lemaire unreviewed)
    assert [x.id for x in exported] == ["our_legacy-aw25-001"]
    rows_md = format_fitmvp_sources_rows(exported)
    assert f"DATA/data/{r2.image_path}" in rows_md
    assert r2.sha256[:12] in rows_md

    # Cross-repo lint should report 0 issues
    lint_report = lint_data_and_wiki(
        db_path=db_path,
        data_dir=env["data_dir"],
        images_dir=env["images_dir"],
        thumbs_dir=env["thumbs_dir"],
        ledger_path=ledger_path,
        fitmvp_sources_path=fitmvp_sources,
        verify_sha256=True,
        log_path=wiki_dir / "log.md",
        wiki_dir=wiki_dir,
    )
    assert lint_report["error_count"] == 0
    assert lint_report["warning_count"] == 0
    assert lint_report["fitmvp_sources_checked"] == 1


def test_incremental_local_import_zero_id_drift(tmp_path: Path) -> None:
    env = _seed_isolated_env(tmp_path)
    inbox = tmp_path / "local_inbox"
    inbox.mkdir()
    # Create a distinct high-contrast gradient/block image so dhash is genuinely unique
    img = Image.new("RGB", (900, 1200), (240, 240, 240))
    from PIL import ImageDraw

    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 450, 600], fill=(15, 25, 45))
    draw.rectangle([450, 600, 900, 1200], fill=(180, 60, 30))
    draw.ellipse([200, 300, 700, 900], fill=(40, 150, 110))
    img.save(inbox / "look_new.jpg", format="JPEG", quality=92)

    result = import_local_directory(
        inbox,
        brand="Auralee",
        brand_slug="auralee",
        season="AW25",
        gender="menswear",
        curation_status="approved",
        shot_type="full_body",
        notes="本地增量导入测试",
        db_path=env["db_path"],
        data_dir=env["data_dir"],
        ledger_path=env["ledger_path"],
        json_path=env["json_path"],
    )
    assert result["imported"] == 1
    # Existing auralee-aw25-001 & 002 stay untouched; new one gets 003
    assert result["imported_ids"] == ["auralee-aw25-003"]
    all_ids = [r.id for r in load_all_looks(env["db_path"])]
    assert "auralee-aw25-001" in all_ids
    assert "auralee-aw25-002" in all_ids
    assert "auralee-aw25-003" in all_ids


def test_api_curation_and_sha256_endpoints_isolated(tmp_path: Path, monkeypatch) -> None:
    env = _seed_isolated_env(tmp_path)
    monkeypatch.setattr(api_main, "DB_PATH", env["db_path"])
    monkeypatch.setattr(api_main, "CURATION_LEDGER_PATH", env["ledger_path"])
    monkeypatch.setattr(api_main, "JSON_SNAPSHOT_PATH", env["json_path"])
    monkeypatch.setattr(api_main, "_load_snapshot", lambda db_path=env["db_path"]: load_all_looks(env["db_path"]))
    monkeypatch.setattr(api_main, "get_look_by_id", lambda lid: load_all_looks_by_id(lid, env["db_path"]))
    monkeypatch.setattr(api_main, "find_looks_by_sha256", lambda p: find_looks_by_sha256(p, env["db_path"]))

    client = TestClient(api_main.app)

    # Initially ready_only returns 0
    r_empty = client.get("/api/v1/looks", params={"ready_only": "true"})
    assert r_empty.status_code == 200
    assert r_empty.json()["total"] == 0

    # PATCH curation to featured
    patch_resp = client.patch(
        "/api/v1/looks/auralee-aw25-001/curation",
        json={
            "curation_status": "featured",
            "shot_type": "full_body",
            "quality_score": 5,
            "curation_notes": "测试精选",
            "curated_by": "test_suite",
        },
    )
    assert patch_resp.status_code == 200
    body = patch_resp.json()
    assert body["curation_status"] == "featured"
    assert body["shot_type"] == "full_body"

    # Now ready_only returns 1
    r_ready = client.get("/api/v1/looks", params={"ready_only": "true"})
    assert r_ready.status_code == 200
    assert r_ready.json()["total"] == 1
    assert r_ready.json()["items"][0]["id"] == "auralee-aw25-001"

    # Lookup by sha256 prefix
    sha12 = body["sha256"][:12]
    sha_resp = client.get(f"/api/v1/looks/by-sha256/{sha12}")
    assert sha_resp.status_code == 200
    assert sha_resp.json()[0]["id"] == "auralee-aw25-001"

    # Facets reflect ready_looks = 1
    facets = client.get("/api/v1/facets").json()
    assert facets["ready_looks"] == 1


def load_all_looks_by_id(look_id: str, db_path: Path) -> LookRecord | None:
    for r in load_all_looks(db_path):
        if r.id == look_id:
            return r
    return None


def test_curation_v2_fields_validation_and_export_filters(tmp_path: Path, monkeypatch) -> None:
    env = _seed_isolated_env(tmp_path)
    kw = dict(db_path=env["db_path"], ledger_path=env["ledger_path"], json_path=env["json_path"])

    # bw / heavy_filter force color_reliable=false; explicit true is rejected
    rec = update_look_curation("auralee-aw25-001", curation_status="approved", shot_type="full_body", color_cast="bw", **kw)
    assert rec is not None and rec.color_reliable is False
    try:
        update_look_curation("auralee-aw25-001", color_cast="heavy_filter", color_reliable=True, **kw)
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "color_reliable" in str(exc)

    # invalid vocab is rejected
    for bad in ({"view_angle": "overhead"}, {"source_context": "tiktok"}, {"visible_categories": ["hat"]}):
        try:
            update_look_curation("auralee-aw25-001", **bad, **kw)
            raise AssertionError(f"expected ValueError for {bad}")
        except ValueError:
            pass

    # rows never curated keep neutral v2 defaults
    untouched = next(r for r in load_all_looks(env["db_path"]) if r.id == "lemaire-ss26-001")
    assert untouched.source_context == "unknown" and untouched.visible_categories == [] and untouched.color_reliable is None

    update_look_curation(
        "auralee-aw25-001", source_context="lookbook", view_angle="front",
        visible_categories=["outerwear", "bottom", "footwear"], color_cast="none", color_reliable=True, **kw,
    )
    update_look_curation(
        "our_legacy-aw25-001", curation_status="approved", shot_type="three_quarter",
        source_context="pdp_on_model", view_angle="back", visible_categories=["top", "bottom"],
        color_cast="warm", color_reliable=False, **kw,
    )

    def pick(**filters):
        return [r.id for r in export_for_fitmvp(db_path=env["db_path"], limit=10, log_path=None, json_path=None, **filters)]

    assert pick(require_visible=["footwear"]) == ["auralee-aw25-001"]
    assert pick(color_reliable_only=True) == ["auralee-aw25-001"]
    assert pick(source_contexts=["pdp_on_model"]) == ["our_legacy-aw25-001"]
    assert pick(view_angles=["back"]) == ["our_legacy-aw25-001"]

    rows = format_fitmvp_sources_rows(export_for_fitmvp(db_path=env["db_path"], view_angles=["back"], log_path=None, json_path=None))
    assert "视角back" in rows and "可见:内搭/下装" in rows and "颜色不可信(warm)" in rows

    # API PATCH accepts v2 fields and maps ValueError → 400
    monkeypatch.setattr(api_main, "DB_PATH", env["db_path"])
    monkeypatch.setattr(api_main, "CURATION_LEDGER_PATH", env["ledger_path"])
    monkeypatch.setattr(api_main, "JSON_SNAPSHOT_PATH", env["json_path"])
    client = TestClient(api_main.app)
    ok = client.patch("/api/v1/looks/lemaire-ss26-001/curation", json={"view_angle": "side", "visible_categories": ["top", "bottom"]})
    assert ok.status_code == 200 and ok.json()["view_angle"] == "side"
    bad = client.patch("/api/v1/looks/lemaire-ss26-001/curation", json={"color_cast": "bw", "color_reliable": True})
    assert bad.status_code == 400


def test_brand_traits_block_preserved_and_linted(tmp_path: Path) -> None:
    env = _seed_isolated_env(tmp_path)
    wiki_dir = env["wiki_dir"]
    kw = dict(db_path=env["db_path"], manifest_path=tmp_path / "missing.json", probe_report_path=tmp_path / "missing_probe.json")
    sync_wiki(wiki_dir=wiki_dir, **kw)

    doc = wiki_dir / "brands" / "auralee.md"
    md = doc.read_text(encoding="utf-8")
    # Default template: 5 fixed sections, all placeholders, and lint stays quiet on it
    for title in ("版型与尺码", "常用面料", "色板", "价格带", "拍摄惯例"):
        assert f"### {title}" in md
    assert md.count("_待梳理_") == 5

    filled = chr(10).join(
        [
            "### 版型与尺码",
            "- 西装外套落肩、裤型直筒宽松｜证据：auralee-aw25-001, auralee-aw25-002",
            "### 常用面料",
            "- 精纺羊毛为主｜来源：https://example.com/auralee/size",
            "### 色板",
            "- 灰色系与藏青色系反复出现",
            "### 价格带",
            "- 外套高级感拉满｜证据：our_legacy-aw25-001",
            "### 拍摄惯例",
            "- 棚拍｜证据：auralee-aw25-999",
        ]
    )
    start, end = md.index(BRAND_TRAITS_START), md.index(BRAND_TRAITS_END) + len(BRAND_TRAITS_END)
    doc.write_text(md[:start] + BRAND_TRAITS_START + chr(10) + filled + chr(10) + BRAND_TRAITS_END + md[end:], encoding="utf-8")

    # sync must keep hand-written traits
    sync_wiki(wiki_dir=wiki_dir, **kw)
    assert "精纺羊毛为主" in doc.read_text(encoding="utf-8")

    report = lint_data_and_wiki(
        db_path=env["db_path"],
        data_dir=env["data_dir"],
        images_dir=env["images_dir"],
        thumbs_dir=env["thumbs_dir"],
        ledger_path=env["ledger_path"],
        log_path=None,
        wiki_dir=wiki_dir,
    )
    codes = sorted(i["code"] for i in report["issues"] if i["code"].startswith("brand_trait"))
    assert codes == [
        "brand_trait_bad_evidence",  # our_legacy ID cited for auralee
        "brand_trait_bad_evidence",  # auralee-aw25-999 does not exist
        "brand_trait_fluff",
        "brand_trait_no_evidence",  # 色板 line has neither ID nor URL
    ]
