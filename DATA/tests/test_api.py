from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from src.api.main import app
from src.config import DATA_DIR, DB_PATH, JSON_SNAPSHOT_PATH, MANIFEST_PATH
from src.db import load_all_looks

client = TestClient(app)


def test_snapshot_files_exist_and_meet_target() -> None:
    assert DB_PATH.exists(), "snapshot.db should exist"
    assert JSON_SNAPSHOT_PATH.exists(), "snapshot.json should exist"
    assert MANIFEST_PATH.exists(), "manifest.json should exist"

    looks = load_all_looks()
    assert len(looks) >= 500, f"Expected at least 500 looks, got {len(looks)}"

    # Verify every record's local image and thumbnail exist on disk and match declared formats
    for idx, rec in enumerate(looks):
        img_file = DATA_DIR / rec.image_path
        thumb_file = DATA_DIR / rec.thumb_path
        assert img_file.exists() and img_file.stat().st_size > 1024, f"Missing/tiny image: {img_file}"
        assert thumb_file.exists() and thumb_file.stat().st_size > 256, f"Missing/tiny thumb: {thumb_file}"
        if idx % 5 == 0:
            with Image.open(img_file) as im:
                assert im.format == "JPEG", f"Expected JPEG for {img_file}, got {im.format}"
            with Image.open(thumb_file) as th:
                assert th.format == "WEBP", f"Expected WEBP for {thumb_file}, got {th.format}"


def test_preview_page_and_api_index() -> None:
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "Lookbook Archive" in resp.text

    idx_resp = client.get("/api/v1")
    assert idx_resp.status_code == 200
    assert idx_resp.json()["preview_ui"] == "/"


def test_health_and_stats() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["total_looks"] >= 500

    stats_resp = client.get("/api/v1/stats")
    assert stats_resp.status_code == 200
    stats = stats_resp.json()
    assert stats["total_looks"] >= 500
    assert stats["total_brands"] >= 4


def test_facets_and_filtering() -> None:
    facets_resp = client.get("/api/v1/facets")
    assert facets_resp.status_code == 200
    facets = facets_resp.json()
    assert facets["total_looks"] >= 500
    assert len(facets["brands"]) >= 4
    assert len(facets["styles"]) >= 2

    first_brand = facets["brands"][0]["value"]
    list_resp = client.get("/api/v1/looks", params={"brand": first_brand, "page": 1, "page_size": 10})
    assert list_resp.status_code == 200
    data = list_resp.json()
    assert data["total"] > 0
    assert len(data["items"]) <= 10
    assert all(item["brand"] == first_brand for item in data["items"])

    # Detail endpoint & static image + thumb serving
    sample = data["items"][0]
    detail_resp = client.get(f"/api/v1/looks/{sample['id']}")
    assert detail_resp.status_code == 200
    assert detail_resp.json()["id"] == sample["id"]

    img_resp = client.get(sample["image_url"])
    assert img_resp.status_code == 200
    assert len(img_resp.content) > 1024

    thumb_resp = client.get(sample["thumb_url"])
    assert thumb_resp.status_code == 200
    assert len(thumb_resp.content) > 256


def test_random_and_search() -> None:
    rand_resp = client.get("/api/v1/looks/random", params={"count": 5, "seed": 123})
    assert rand_resp.status_code == 200
    items = rand_resp.json()
    assert len(items) == 5

    # Deterministic random pagination
    p1 = client.get("/api/v1/looks", params={"sort": "random", "seed": 7, "page": 1, "page_size": 5}).json()
    p1_again = client.get("/api/v1/looks", params={"sort": "random", "seed": 7, "page": 1, "page_size": 5}).json()
    assert [i["id"] for i in p1["items"]] == [i["id"] for i in p1_again["items"]]
