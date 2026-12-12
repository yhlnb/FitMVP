from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from src.api import main as api_main
from src.db import init_db
from src.domain_db import (
    load_all_arch,
    load_all_concepts,
    load_all_home,
    load_all_persons,
    load_domain_ledger,
    update_domain_curation,
)
from src.pipeline.ingest_domains import ingest_concepts, ingest_persons, ingest_visual_domain
from src.wiki.domain_manager import export_domain_for_fitmvp, validate_domain_curation_item
from src.wiki.manager import lint_data_and_wiki, sync_wiki


def _make_test_jpg(path: Path, color: tuple[int, int, int], size: tuple[int, int] = (900, 1200)) -> None:
    img = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(img)
    draw.rectangle([120, 140, size[0] - 120, size[1] - 140], fill=(200, 195, 185))
    img.save(path, format="JPEG", quality=92)


def test_multidomain_schema_views_and_non_recommendable_invariants(tmp_path: Path) -> None:
    db_path = tmp_path / "snapshot.db"
    init_db(db_path)

    with sqlite3.connect(str(db_path)) as conn:
        views = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='view'").fetchall()}
        assert {
            "fitmvp_ready_looks",
            "fitmvp_ready_home",
            "fitmvp_ready_arch",
            "fitmvp_ready_aesthetic_concepts",
            "fitmvp_ready_idea_concepts",
            "fitmvp_ready_persons_anchor_only",
        }.issubset(views)

        # Hard DB constraint: persons cannot ever be inserted with recommendable=1
        try:
            conn.execute(
                """
                INSERT INTO person_assets (id, name, primary_domain, factual_bio, sha256, snapshot_at, recommendable)
                VALUES ('per-bad', 'Bad', 'arch', 'bio', 'abc', '2026-12-09T00:00:00Z', 1)
                """
            )
            assert False, "Expected sqlite3.IntegrityError for person_assets recommendable=1"
        except sqlite3.IntegrityError:
            pass


def test_multidomain_ingest_curation_gate_wiki_and_lint(tmp_path: Path) -> None:
    db_path = tmp_path / "snapshot.db"
    data_dir = tmp_path / "data"
    wiki_dir = tmp_path / "wiki"
    ledger_path = data_dir / "domain_curation_ledger.json"
    init_db(db_path)

    src_imgs = tmp_path / "src_imgs"
    src_imgs.mkdir()
    home_jpg = src_imgs / "stool60.jpg"
    arch_jpg = src_imgs / "church.jpg"
    _make_test_jpg(home_jpg, (185, 160, 120), size=(900, 1100))
    _make_test_jpg(arch_jpg, (110, 115, 120), size=(1200, 800))

    # 1. Ingest home + arch + book-curated concepts + independent person
    res_home = ingest_visual_domain(
        "home",
        [
            {
                "title": "Stool 60 三腿圆凳",
                "title_en": "Stool 60",
                "home_category": "furniture",
                "designer": "Alvar Aalto",
                "brand": "Artek",
                "brand_slug": "artek",
                "materials": ["芬兰桦木"],
                "tags": ["wabi_sabi"],
                "year": 1933,
                "origin_country": "Finland",
                "local_image_path": str(home_jpg),
                "source_page_url": "https://www.artek.fi/en/products/stool-60",
                "source": "artek_official",
                "license_note": "Test sample",
            }
        ],
        db_path=db_path,
        data_dir=data_dir,
        ledger_path=ledger_path,
        export_snapshots=False,
    )
    assert res_home["imported"] == 1
    home_id = res_home["imported_ids"][0]

    res_arch = ingest_visual_domain(
        "arch",
        [
            {
                "title": "光之教会",
                "title_en": "Church of the Light",
                "architect": "安藤忠雄",
                "architect_slug": "tadao_ando",
                "location_city": "茨木市",
                "location_country": "日本",
                "building_type": "religious",
                "materials": ["清水混凝土", "玻璃"],
                "tags": ["wabi_sabi"],
                "year_completed": 1989,
                "local_image_path": str(arch_jpg),
                "source_page_url": "https://commons.wikimedia.org/wiki/File:Church_of_the_Light.jpg",
                "source": "wikimedia_commons",
                "license_note": "CC-BY-SA-4.0",
            }
        ],
        db_path=db_path,
        data_dir=data_dir,
        ledger_path=ledger_path,
        export_snapshots=False,
    )
    assert res_arch["imported"] == 1
    arch_id = res_arch["imported_ids"][0]

    res_concepts = ingest_concepts(
        [
            {
                "id": "aes-wabi_sabi",
                "concept_kind": "aesthetic",
                "title": "侘寂",
                "aliases": ["wabi-sabi", "侘び寂び"],
                "origin_era": "15–16 世纪",
                "origin_region": "日本",
                "primary_domains": ["fashion", "home", "arch"],
                "factual_summary": "源自日本茶道传统，关注自然材料随时间推移呈现的粗糙表面、不对称形态与使用痕迹。",
                "source_books": [
                    {
                        "title": "Wabi-Sabi: for Artists, Designers, Poets & Philosophers",
                        "author": "Leonard Koren",
                        "year": 1994,
                        "key_takeaway": "系统界定侘寂的材料质地与非对称视觉特征",
                    }
                ],
            },
            {
                "id": "idea-no_book",
                "concept_kind": "idea",
                "title": "无书目测试概念",
                "factual_summary": "缺少书籍出处的概念应被质检门禁拦截。",
                "source_books": [],
            },
        ],
        db_path=db_path,
        ledger_path=ledger_path,
        export_snapshots=False,
    )
    assert res_concepts["imported"] == 2

    res_persons = ingest_persons(
        [
            {
                "id": "per-tadao_ando",
                "name": "安藤忠雄",
                "aliases": ["Tadao Ando"],
                "primary_domain": "arch",
                "nationality": "日本",
                "active_era": "1969–present",
                "factual_bio": "日本自学成才建筑师，以平整浇筑的清水混凝土墙面、几何轴线与狭缝自然采光著称。",
                "notable_works": ["光之教会", "住吉的长屋"],
                "related_concept_ids": ["aes-minimalism"],
                "source_books": [
                    {"title": "Tadao Ando: Complete Works", "author": "Francesco Dal Co", "year": 1995}
                ],
                "source_urls": ["https://www.pritzkerprize.com/laureates/1995"],
            }
        ],
        db_path=db_path,
        ledger_path=ledger_path,
        export_snapshots=False,
    )
    assert res_persons["imported"] == 1

    # 2. Quality gate checks (must catch missing book, banned fluff, person recommendable=True, bw+reliable conflict)
    bad_concept = validate_domain_curation_item(
        "concepts",
        {"id": "idea-no_book", "curation_status": "approved", "fact_verified": True, "curation_notes": "测试"},
        db_path=db_path,
    )
    assert not bad_concept["passed"]
    assert "concept_missing_book_source" in [e["code"] for e in bad_concept["errors"]]

    bad_person = validate_domain_curation_item(
        "persons",
        {
            "id": "per-tadao_ando",
            "curation_status": "approved",
            "fact_verified": True,
            "recommendable": True,
            "curation_notes": "高级感建筑师",
        },
        db_path=db_path,
    )
    assert not bad_person["passed"]
    bad_codes = {e["code"] for e in bad_person["errors"]}
    assert {"person_not_recommendable", "banned_fluff_word"}.issubset(bad_codes)

    bad_arch = validate_domain_curation_item(
        "arch",
        {
            "id": arch_id,
            "curation_status": "approved",
            "shot_type": "interior_space",
            "color_cast": "bw",
            "color_reliable": True,
            "fact_verified": True,
            "curation_notes": "黑白建筑内景",
        },
        db_path=db_path,
    )
    assert not bad_arch["passed"]
    assert "color_cast_reliable_conflict" in [e["code"] for e in bad_arch["errors"]]

    # 3. Curate valid records into featured/approved
    update_domain_curation(
        "home",
        home_id,
        curation_status="featured",
        shot_type="full_product",
        color_cast="none",
        color_reliable=True,
        fact_verified=True,
        quality_score=5,
        curation_notes="完整单品正面，弯曲桦木L形腿结构与自然木纹清晰",
        curated_by="test",
        db_path=db_path,
        ledger_path=ledger_path,
        export_snapshots=False,
    )
    update_domain_curation(
        "arch",
        arch_id,
        curation_status="featured",
        shot_type="interior_space",
        color_cast="none",
        color_reliable=True,
        fact_verified=True,
        quality_score=5,
        curation_notes="清水混凝土圣坛十字切缝采光与暗部层次清晰",
        curated_by="test",
        db_path=db_path,
        ledger_path=ledger_path,
        export_snapshots=False,
    )
    update_domain_curation(
        "concepts",
        "aes-wabi_sabi",
        curation_status="featured",
        fact_verified=True,
        quality_score=5,
        curation_notes="书目作者与年代核验完成，涵盖材质与非对称特征",
        curated_by="test",
        db_path=db_path,
        ledger_path=ledger_path,
        export_snapshots=False,
    )
    update_domain_curation(
        "persons",
        "per-tadao_ando",
        curation_status="featured",
        fact_verified=True,
        quality_score=5,
        curation_notes="普利兹克奖官网与专著核验完成，仅作建筑冷灰秩序意象锚点",
        curated_by="test",
        db_path=db_path,
        ledger_path=ledger_path,
        export_snapshots=False,
    )

    assert len(load_domain_ledger(ledger_path)) == 4

    # 4. Sync Wiki & Lint (verify home/arch images are NOT flagged as orphan_image!)
    summary = sync_wiki(db_path=db_path, wiki_dir=wiki_dir)
    assert summary["domains"]["home"]["ready"] == 1
    assert summary["domains"]["arch"]["ready"] == 1
    assert summary["domains"]["concepts_aesthetic_ready"] == 1
    assert summary["domains"]["persons"]["ready"] == 1
    assert (wiki_dir / "catalog" / "home_approved.md").exists()
    assert (wiki_dir / "catalog" / "arch_approved.md").exists()
    assert (wiki_dir / "catalog" / "concepts_approved.md").exists()
    assert (wiki_dir / "catalog" / "persons_anchor_approved.md").exists()
    assert "绝不作为独立推荐结果输出" in (wiki_dir / "catalog" / "persons_anchor_approved.md").read_text(encoding="utf-8")

    lint_report = lint_data_and_wiki(
        db_path=db_path,
        data_dir=data_dir,
        images_dir=data_dir / "images",
        thumbs_dir=data_dir / "thumbs",
        ledger_path=data_dir / "curation_ledger.json",
        verify_sha256=True,
        log_path=None,
        wiki_dir=wiki_dir,
    )
    assert lint_report["error_count"] == 0
    assert lint_report["warning_count"] == 0

    # 5. Export & API check
    ready_persons = export_domain_for_fitmvp("persons", db_path=db_path, ledger_path=ledger_path)
    assert len(ready_persons) == 1
    assert ready_persons[0].recommendable is False

    orig_db = api_main.DB_PATH
    try:
        api_main.DB_PATH = db_path
        client = TestClient(api_main.app)
        assert client.get("/api/v1/domains/stats").json()["home"]["ready"] == 1
        p_resp = client.get("/api/v1/persons?ready_only=true").json()
        assert p_resp["recommendable"] is False
        assert p_resp["role_in_graph"] == "imagery_anchor"
        assert p_resp["total"] == 1
    finally:
        api_main.DB_PATH = orig_db


def test_tag_concept_resolution_and_fitmvp_frontmatter_linking(tmp_path: Path) -> None:
    from src.wiki.domain_manager import (
        link_fitmvp_id,
        lint_fitmvp_frontmatter,
        resolve_tags_to_concepts,
        sync_links_from_fitmvp_root,
    )

    db_path = tmp_path / "snapshot.db"
    data_dir = tmp_path / "data"
    ledger_path = data_dir / "domain_curation_ledger.json"
    init_db(db_path)

    src_imgs = tmp_path / "imgs"
    src_imgs.mkdir()
    jpg = src_imgs / "chair.jpg"
    _make_test_jpg(jpg, (140, 140, 140), size=(900, 1000))

    ingest_concepts(
        [
            {
                "id": "aes-bauhaus_functionalism",
                "concept_kind": "aesthetic",
                "title": "包豪斯功能主义",
                "aliases": ["Bauhaus"],
                "tag_aliases": ["bauhaus_functionalism", "bauhaus", "functionalism"],
                "factual_summary": "包豪斯强调功能与工业标准化结构。",
                "source_books": [{"title": "Bauhaus 1919-1933", "author": "Magdalena Droste", "year": 1990}],
            }
        ],
        db_path=db_path,
        ledger_path=ledger_path,
        export_snapshots=False,
    )
    update_domain_curation(
        "concepts",
        "aes-bauhaus_functionalism",
        curation_status="featured",
        fact_verified=True,
        quality_score=5,
        curation_notes="书目核验通过",
        db_path=db_path,
        ledger_path=ledger_path,
        export_snapshots=False,
    )

    res = ingest_visual_domain(
        "home",
        [
            {
                "title": "Wassily Chair",
                "home_category": "furniture",
                "designer": "Marcel Breuer",
                "brand": "Knoll",
                "brand_slug": "knoll",
                "materials": ["弯管钢", "皮革"],
                "tags": ["bauhaus"],
                "local_image_path": str(jpg),
                "source_page_url": "https://commons.wikimedia.org/wiki/File:Test.jpg",
            }
        ],
        db_path=db_path,
        data_dir=data_dir,
        ledger_path=ledger_path,
        export_snapshots=False,
    )
    hid = res["imported_ids"][0]
    update_domain_curation(
        "home",
        hid,
        curation_status="featured",
        shot_type="full_product",
        color_cast="none",
        color_reliable=True,
        fact_verified=True,
        quality_score=5,
        curation_notes="完整单品正面清晰",
        db_path=db_path,
        ledger_path=ledger_path,
        export_snapshots=False,
    )

    # 1. Verify tag_aliases resolves 'bauhaus' -> 'aes-bauhaus_functionalism'
    concepts = load_all_concepts(db_path)
    homes = load_all_home(db_path)
    assert resolve_tags_to_concepts(["bauhaus"], concepts) == ["aes-bauhaus_functionalism"]
    assert resolve_tags_to_concepts(["bauhaus_functionalism"], concepts) == ["aes-bauhaus_functionalism"]

    # 2. Build a mock FitMVP root with card frontmatter referencing DATA 源ID + sha256
    fitmvp_root = tmp_path / "FitMVP_mock"
    (fitmvp_root / "home_db").mkdir(parents=True)
    (fitmvp_root / "concepts_db").mkdir(parents=True)
    sha12 = homes[0].sha256[:12]
    home_card = fitmvp_root / "home_db" / "HOM-001_Wassily.md"
    home_card.write_text(
        f"---\nid: HOM-001\ntype: home\ntitle: Wassily Chair\n源ID: {hid}\nsha256: {sha12}\ntier: 草稿\n---\nbody\n",
        encoding="utf-8",
    )
    bad_card = fitmvp_root / "concepts_db" / "AES-009_Bad.md"
    bad_card.write_text(
        "---\nid: AES-009\ntype: aesthetic\ntitle: Bad\n源ID: aes-bauhaus_functionalism\nsha256: 000000000000\ntier: 草稿\n---\n",
        encoding="utf-8",
    )

    # Read-only frontmatter lint detects sha mismatch + unlinked HOM-001
    fm_rep = lint_fitmvp_frontmatter(fitmvp_root, db_path=db_path)
    assert fm_rep["cards_checked"] == 2
    codes = {i["code"] for i in fm_rep["issues"]}
    assert "fitmvp_card_sha256_mismatch" in codes
    assert "fitmvp_card_not_linked_in_data" in codes

    # Auto-sync links only verified cards (HOM-001 linked, AES-009 skipped for sha mismatch)
    sync_res = sync_links_from_fitmvp_root(
        fitmvp_root,
        db_path=db_path,
        looks_ledger_path=data_dir / "curation_ledger.json",
        domain_ledger_path=ledger_path,
        looks_json_path=None,
        export_snapshots=False,
    )
    assert sync_res["linked_count"] == 1
    assert sync_res["linked"][0]["fitmvp_id"] == "HOM-001"
    assert len(sync_res["skipped"]) == 1
    assert load_all_home(db_path)[0].downstream_refs["fitmvp"] == "HOM-001"

    # Explicit manual link also works
    link_fitmvp_id(
        "concepts",
        "aes-bauhaus_functionalism",
        "AES-001",
        db_path=db_path,
        domain_ledger_path=ledger_path,
        export_snapshots=False,
    )
    assert load_all_concepts(db_path)[0].downstream_refs["fitmvp"] == "AES-001"


def test_items_domain_rescue_curation_export_and_crop(tmp_path: Path) -> None:
    import hashlib
    from src.db import init_db, insert_looks
    from src.domain_db import export_domain_snapshots, load_all_items, update_domain_curation
    from src.models import LookRecord
    from src.pipeline.ingest_items import crop_item_from_look, rescue_flatlays_from_looks
    from src.wiki.domain_manager import (
        export_domain_for_fitmvp,
        lint_domains,
        sync_domain_wiki,
        validate_domain_curation_item,
    )

    db_path = tmp_path / "snapshot.db"
    data_dir = tmp_path / "data"
    wiki_dir = tmp_path / "wiki"
    ledger_path = data_dir / "domain_curation_ledger.json"
    init_db(db_path)

    # Create two looks: one flatlay clothing shot, one non-apparel flatlay, one full_body look
    img_dir = data_dir / "images" / "sunflower" / "aw26"
    thumb_dir = data_dir / "thumbs" / "sunflower" / "aw26"
    img_dir.mkdir(parents=True)
    thumb_dir.mkdir(parents=True)

    f1 = img_dir / "sunflower-aw26-002.jpg"
    t1 = thumb_dir / "sunflower-aw26-002.jpg"
    _make_test_jpg(f1, (80, 50, 40), size=(800, 1000))
    _make_test_jpg(t1, (80, 50, 40), size=(400, 500))

    f2 = img_dir / "sunflower-aw26-toy.jpg"
    t2 = thumb_dir / "sunflower-aw26-toy.jpg"
    _make_test_jpg(f2, (120, 120, 40), size=(800, 1000))
    _make_test_jpg(t2, (120, 120, 40), size=(400, 500))

    f3 = img_dir / "sunflower-aw26-003.jpg"
    t3 = thumb_dir / "sunflower-aw26-003.jpg"
    _make_test_jpg(f3, (60, 60, 80), size=(800, 1000))
    _make_test_jpg(t3, (60, 60, 80), size=(400, 500))

    def _mk_look(lid: str, path: Path, tpath: Path, shot: str, status: str, notes: str) -> LookRecord:
        raw = path.read_bytes()
        return LookRecord(
            id=lid,
            brand="Sunflower",
            brand_slug="sunflower",
            source="test",
            season="aw26",
            image_path=str(path.relative_to(data_dir)),
            image_url=f"/static/{path.relative_to(data_dir)}",
            thumb_path=str(tpath.relative_to(data_dir)),
            thumb_url=f"/static/{tpath.relative_to(data_dir)}",
            original_image_url="https://example.com/img.jpg",
            source_page_url="https://example.com/suiting",
            width=800,
            height=1000,
            aspect_ratio=0.8,
            file_size_bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
            dhash="0" * 16,
            snapshot_at="2026-12-12T00:00:00Z",
            curation_status=status,
            shot_type=shot,
            curation_notes=notes,
        )

    insert_looks(
        [
            _mk_look("sunflower-aw26-002", f1, t1, "flatlay_product", "rejected", "白底单品平铺静物图，展示深棕色三扣单排扣西装外套，无人模特穿搭。"),
            _mk_look("sunflower-aw26-toy", f2, t2, "flatlay_product", "rejected", "黑胶唱机单品静物图，非服装穿搭"),
            _mk_look("sunflower-aw26-003", f3, t3, "full_body", "featured", "正面全身棚拍西装套装"),
        ],
        db_path,
    )

    # 1. Rescue flatlays: imports clothing flatlay, skips non-apparel
    res = rescue_flatlays_from_looks(db_path=db_path, ledger_path=ledger_path)
    assert res["imported_count"] == 1
    assert res["skipped_count"] == 1
    # 临时库的快照必须写在临时目录，不能覆盖真实 DATA/data/*_snapshot.json
    assert (db_path.parent / "items_snapshot.json").exists()
    assert (db_path.parent / "home_snapshot.json").exists()
    iid = res["imported_ids"][0]
    assert iid == "item-sunflower-aw26-002"
    items = load_all_items(db_path)
    assert items[0].category == "outerwear"
    assert items[0].curation_status == "unreviewed"

    # 2. Eval gate blocks approving without shot_type / color_cast / fact_verified
    bad_chk = validate_domain_curation_item(
        "items",
        {"id": iid, "curation_status": "featured", "curation_notes": "高级感西装"},
        db_path=db_path,
    )
    assert not bad_chk["passed"]
    err_codes = {e["code"] for e in bad_chk["errors"]}
    assert "banned_fluff_word" in err_codes
    assert "ready_unverified_fact" in err_codes
    assert "ready_bad_shot_type" in err_codes

    # 3. Valid curation passes and appears in export & wiki
    ok_chk = validate_domain_curation_item(
        "items",
        {
            "id": iid,
            "curation_status": "featured",
            "shot_type": "packshot_white",
            "color_cast": "none",
            "color_reliable": True,
            "fact_verified": True,
            "quality_score": 5,
            "curation_notes": "白底平铺深棕色三扣西装外套，细节清晰无偏色",
        },
        db_path=db_path,
    )
    assert ok_chk["passed"], ok_chk
    update_domain_curation(
        "items",
        iid,
        curation_status="featured",
        shot_type="packshot_white",
        color_cast="none",
        color_reliable=True,
        fact_verified=True,
        quality_score=5,
        curation_notes="白底平铺深棕色三扣西装外套，细节清晰无偏色",
        db_path=db_path,
        ledger_path=ledger_path,
        export_snapshots=False,
    )
    export_domain_snapshots(
        db_path,
        items_path=data_dir / "items_snapshot.json",
        home_path=data_dir / "home_snapshot.json",
        arch_path=data_dir / "arch_snapshot.json",
        concepts_path=data_dir / "concepts_snapshot.json",
        persons_path=data_dir / "persons_snapshot.json",
    )
    exported = export_domain_for_fitmvp("items", db_path=db_path)
    assert len(exported) == 1 and exported[0].id == iid

    # 4. Crop single item from a full-body look
    cropped = crop_item_from_look(
        "sunflower-aw26-003",
        [100, 150, 700, 650],
        category="outerwear",
        product_name="Cropped Blazer",
        materials_raw="100% Wool",
        db_path=db_path,
        data_dir=data_dir,
        images_dir=data_dir / "images",
        thumbs_dir=data_dir / "thumbs",
    )
    assert cropped.item_shot_type == "look_crop"
    assert cropped.crop_bbox == [100, 150, 700, 650]
    assert (data_dir / cropped.image_path).exists()
    assert (data_dir / cropped.thumb_path).exists()

    # 5. Wiki sync & domain lint clean
    summary = sync_domain_wiki(db_path=db_path, wiki_dir=wiki_dir)
    assert summary["items"]["total"] == 2
    assert summary["items"]["ready"] == 1
    assert (wiki_dir / "catalog" / "items_approved.md").exists()
    lint_rep = lint_domains(db_path=db_path, data_dir=data_dir, ledger_path=ledger_path, verify_sha256=True)
    assert lint_rep["issues"] == [], lint_rep["issues"]


