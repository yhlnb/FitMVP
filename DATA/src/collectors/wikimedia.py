from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from src.collectors.base import PoliteHttpClient
from src.pipeline.ingest_domains import ingest_visual_domain


COMMONS_API = "https://commons.wikimedia.org/w/api.php"
ENWIKI_API = "https://en.wikipedia.org/w/api.php"
NOISY_FILENAME_TOKENS = ("360", "panorama", "plan", "floorplan", "section", "diagram", "map", "logo", "poster", "sign", "plaque", "stamp")


def _clean_html(text: str) -> str:
    return re.sub(r"<[^>]+>", "", text or "").strip()


def _is_noisy_filename(name: str) -> bool:
    low = name.lower()
    return any(tok in low for tok in NOISY_FILENAME_TOKENS)


def _lookup_wikipedia_lead_file(client: PoliteHttpClient, wiki_title: str) -> Optional[str]:
    """Fetch the canonical lead Wikimedia Commons filename from an English Wikipedia article."""
    url = f"{ENWIKI_API}?action=query&titles={quote(wiki_title)}&prop=pageimages&piprop=name&redirects=1&format=json"
    resp, err = client.get(url, check_robots=False)
    if err or resp is None:
        return None
    pages = resp.json().get("query", {}).get("pages", {})
    for page in pages.values():
        img_name = page.get("pageimage")
        if img_name and str(img_name).lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            return f"File:{img_name}"
    return None


def resolve_wikimedia_image(
    client: PoliteHttpClient,
    *,
    wiki_title: Optional[str] = None,
    commons_file: Optional[str] = None,
    search_query: Optional[str] = None,
    preferred_width: int = 1600,
) -> Optional[Dict[str, str]]:
    """Query Wikipedia/Wikimedia Commons public API for a canonical image URL, license, and file page."""
    file_title = commons_file
    if not file_title and wiki_title:
        file_title = _lookup_wikipedia_lead_file(client, wiki_title)

    if not file_title and search_query:
        search_url = (
            f"{COMMONS_API}?action=query&list=search&srnamespace=6"
            f"&srlimit=10&format=json&srsearch={quote(search_query)}"
        )
        resp, err = client.get(search_url, check_robots=False)
        if err or resp is None:
            return None
        hits = resp.json().get("query", {}).get("search", [])
        for h in hits:
            t = str(h.get("title") or "")
            if t.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) and not _is_noisy_filename(t):
                file_title = t
                break

    if not file_title:
        return None
    if not file_title.startswith("File:"):
        file_title = f"File:{file_title}"

    info_url = (
        f"{COMMONS_API}?action=query&titles={quote(file_title)}"
        f"&prop=imageinfo&iiprop=url|size|mime|extmetadata&iiurlwidth={preferred_width}&format=json"
    )
    resp, err = client.get(info_url, check_robots=False)
    if err or resp is None:
        return None
    pages = resp.json().get("query", {}).get("pages", {})
    for page in pages.values():
        infos = page.get("imageinfo") or []
        if not infos:
            continue
        info = infos[0]
        mime = str(info.get("mime") or "")
        if not mime.startswith("image/") or "svg" in mime or "tiff" in mime:
            continue
        meta = info.get("extmetadata") or {}
        lic_short = _clean_html(meta.get("LicenseShortName", {}).get("value", ""))
        artist = _clean_html(meta.get("Artist", {}).get("value", ""))
        license_note = f"Wikimedia Commons ({lic_short or 'CC/PD'})" + (f" · Photo: {artist[:60]}" if artist else "")
        img_url = info.get("thumburl") or info.get("url")
        page_url = info.get("descriptionurl") or f"https://commons.wikimedia.org/wiki/{quote(file_title)}"
        if img_url:
            return {
                "image_url": img_url,
                "original_image_url": info.get("url") or img_url,
                "source_page_url": page_url,
                "license_note": license_note,
                "commons_title": file_title,
            }
    return None


def collect_from_wikimedia_manifest(
    domain: str,
    manifest_path: Path,
) -> Dict[str, Any]:
    """Resolve Wikimedia Commons open-licensed photos from a manifest JSON and ingest them incrementally."""
    items = json.loads(manifest_path.read_text(encoding="utf-8"))
    resolved_entries: List[Dict[str, Any]] = []
    unresolved: List[Dict[str, str]] = []

    with PoliteHttpClient(min_interval=1.3) as client:
        for item in items:
            meta = None
            if item.get("wiki_title"):
                meta = resolve_wikimedia_image(client, wiki_title=item["wiki_title"])
            if not meta:
                for candidate_file in item.get("commons_files") or []:
                    meta = resolve_wikimedia_image(client, commons_file=candidate_file)
                    if meta:
                        break
            if not meta and item.get("commons_search"):
                meta = resolve_wikimedia_image(client, search_query=item["commons_search"])
            if not meta:
                unresolved.append({"title": item.get("title", ""), "reason": "no_commons_image_found"})
                continue
            enriched = dict(item)
            enriched.update(
                {
                    "image_url": meta["image_url"],
                    "original_image_url": meta["original_image_url"],
                    "source_page_url": meta["source_page_url"],
                    "license_note": meta["license_note"],
                    "source": "wikimedia_commons",
                }
            )
            resolved_entries.append(enriched)

    ingest_res = ingest_visual_domain(domain, resolved_entries)
    ingest_res["unresolved"] = unresolved
    return ingest_res


def main() -> None:
    parser = argparse.ArgumentParser(description="Collect open-licensed home/arch images from Wikimedia Commons.")
    parser.add_argument("--domain", required=True, choices=["home", "arch"])
    parser.add_argument("--manifest", required=True, type=Path)
    args = parser.parse_args()
    res = collect_from_wikimedia_manifest(args.domain, args.manifest)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
