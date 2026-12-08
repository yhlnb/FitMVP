from __future__ import annotations

import json
import sys
from typing import Any, Dict, List
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.collectors.base import PoliteHttpClient, looks_like_waf_challenge
from src.config import BRAND_SPECS, PROBE_REPORT_PATH


def probe_brands() -> List[Dict[str, Any]]:
    results: List[Dict[str, Any]] = []
    with PoliteHttpClient(min_interval=0.4, timeout=15.0) as client:
        for spec in BRAND_SPECS:
            brand_result: Dict[str, Any] = {
                "slug": spec.slug,
                "name": spec.name,
                "tier": spec.tier,
                "base_url": spec.base_url,
                "status": "unreachable",
                "accessible_urls": [],
                "discovered_links": [],
                "img_count_sample": 0,
                "notes": [],
            }
            for url in spec.probe_urls:
                resp, err = client.get(url, check_robots=True)
                if err:
                    brand_result["notes"].append(f"{url} -> {err}")
                    continue
                if resp is None:
                    continue
                html = resp.text
                if looks_like_waf_challenge(html):
                    brand_result["notes"].append(f"{url} -> waf_challenge")
                    continue

                soup = BeautifulSoup(html, "lxml")
                imgs = soup.find_all("img")
                links: List[str] = []
                for a in soup.find_all("a", href=True):
                    href = str(a["href"])
                    low = href.lower()
                    if any(
                        kw in low
                        for kw in (
                            "lookbook",
                            "collection",
                            "runway",
                            "project",
                            "look",
                            "archive",
                            "editorial",
                            "aw2",
                            "fw2",
                            "ss2",
                            "autumn",
                            "winter",
                            "spring",
                            "summer",
                        )
                    ):
                        full = urljoin(str(resp.url), href)
                        if full not in links and len(links) < 12:
                            links.append(full)

                brand_result["accessible_urls"].append(
                    {
                        "url": str(resp.url),
                        "status_code": resp.status_code,
                        "img_tags": len(imgs),
                        "title": (soup.title.string.strip() if soup.title and soup.title.string else "")[:80],
                    }
                )
                brand_result["img_count_sample"] = max(brand_result["img_count_sample"], len(imgs))
                for l in links:
                    if l not in brand_result["discovered_links"]:
                        brand_result["discovered_links"].append(l)

            if brand_result["accessible_urls"]:
                brand_result["status"] = "accessible"
            elif any("robots" in n for n in brand_result["notes"]):
                brand_result["status"] = "disallowed_by_robots"
            elif any("waf" in n or "blocked" in n for n in brand_result["notes"]):
                brand_result["status"] = "blocked_by_waf"

            results.append(brand_result)
            print(
                f"[{brand_result['status']:20s}] {spec.name:18s} | "
                f"ok_urls={len(brand_result['accessible_urls'])} | "
                f"imgs={brand_result['img_count_sample']:3d} | "
                f"links={len(brand_result['discovered_links']):2d}",
                flush=True,
            )

    PROBE_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROBE_REPORT_PATH.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return results


if __name__ == "__main__":
    probe_brands()
