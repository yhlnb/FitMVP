from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List

from PIL import Image

from src.config import DATA_DIR, DB_PATH, READY_CURATION_STATUSES
from src.db import load_all_looks
from src.pipeline.prefilter import analyze_image_signals, check_candidate_url_noise


def tier_for_yield(yield_pct: float) -> str:
    if yield_pct >= 70.0:
        return "tier1_high"
    if yield_pct >= 30.0:
        return "tier2_medium"
    return "tier3_low"


def run_acquisition_audit(*, db_path: Path = DB_PATH, backtest: bool = False) -> Dict[str, Any]:
    looks = load_all_looks(db_path)

    by_brand: Dict[str, List[Any]] = defaultdict(list)
    by_page: Dict[str, List[Any]] = defaultdict(list)
    reject_reasons: Counter[str] = Counter()

    for rec in looks:
        by_brand[rec.brand_slug].append(rec)
        by_page[f"{rec.brand_slug} | {rec.source_page_url}"].append(rec)
        if rec.curation_status == "rejected":
            reject_reasons[rec.reject_reason or "unspecified"] += 1

    brand_stats: List[Dict[str, Any]] = []
    for slug, items in by_brand.items():
        total = len(items)
        ready = sum(1 for r in items if r.curation_status in READY_CURATION_STATUSES)
        archived = sum(1 for r in items if r.curation_status == "archived")
        rejected = sum(1 for r in items if r.curation_status == "rejected")
        yp = round(100.0 * ready / total, 1) if total else 0.0
        top_rej = Counter(r.reject_reason for r in items if r.curation_status == "rejected").most_common(2)
        brand_stats.append(
            {
                "brand_slug": slug,
                "brand": items[0].brand,
                "total": total,
                "ready": ready,
                "archived": archived,
                "rejected": rejected,
                "yield_pct": yp,
                "tier": tier_for_yield(yp),
                "top_reject_reasons": [f"{k}({v})" for k, v in top_rej if k],
            }
        )
    brand_stats.sort(key=lambda x: (-x["yield_pct"], -x["total"]))

    low_yield_pages: List[Dict[str, Any]] = []
    for key, items in by_page.items():
        if len(items) < 5:
            continue
        ready = sum(1 for r in items if r.curation_status in READY_CURATION_STATUSES)
        yp = round(100.0 * ready / len(items), 1)
        if yp < 25.0:
            slug, page_url = key.split(" | ", 1)
            low_yield_pages.append(
                {
                    "brand_slug": slug,
                    "source_page_url": page_url,
                    "total": len(items),
                    "ready": ready,
                    "yield_pct": yp,
                }
            )
    low_yield_pages.sort(key=lambda x: (x["yield_pct"], -x["total"]))

    result: Dict[str, Any] = {
        "total_looks": len(looks),
        "ready_looks": sum(1 for r in looks if r.curation_status in READY_CURATION_STATUSES),
        "archived_looks": sum(1 for r in looks if r.curation_status == "archived"),
        "rejected_looks": sum(1 for r in looks if r.curation_status == "rejected"),
        "overall_yield_pct": round(
            100.0 * sum(1 for r in looks if r.curation_status in READY_CURATION_STATUSES) / max(len(looks), 1), 1
        ),
        "reject_reasons": dict(reject_reasons.most_common()),
        "brands": brand_stats,
        "low_yield_pages_under_25pct": low_yield_pages,
    }

    if backtest:
        bt = _backtest_prefilters(looks)
        result["prefilter_backtest"] = bt

    return result


def _backtest_prefilters(looks: List[Any]) -> Dict[str, Any]:
    """Measure prefilter recall on ready looks vs interception rate on rejected/archived looks."""
    ready_total = 0
    ready_kept = 0
    ready_dropped: List[Dict[str, str]] = []
    non_ready_total = 0
    non_ready_caught = 0
    caught_by_rule: Counter[str] = Counter()

    for rec in looks:
        is_ready = rec.curation_status in READY_CURATION_STATUSES
        reasons: List[str] = []

        url_hit = check_candidate_url_noise(rec.original_image_url)
        if url_hit:
            reasons.append(url_hit.split(":", 1)[0])
        if rec.brand_slug == "margaret_howell" and "-look-" not in rec.original_image_url.lower():
            reasons.append("mh_non_look_sku")
        if rec.brand_slug == "our_legacy" and rec.source_page_url.rstrip("/").endswith("/spring-2025"):
            reasons.append("our_legacy_skip_ss25")

        img_path = DATA_DIR / rec.image_path
        if img_path.exists():
            with Image.open(img_path) as im:
                sig = analyze_image_signals(im)
            if not sig.is_portrait:
                reasons.append("non_portrait")
            if sig.is_grayscale:
                reasons.append("grayscale")

        if is_ready:
            ready_total += 1
            if reasons:
                ready_dropped.append({"id": rec.id, "reasons": ",".join(reasons)})
            else:
                ready_kept += 1
        else:
            non_ready_total += 1
            if reasons:
                non_ready_caught += 1
                caught_by_rule[reasons[0]] += 1

    return {
        "ready_total": ready_total,
        "ready_kept": ready_kept,
        "ready_recall_pct": round(100.0 * ready_kept / max(ready_total, 1), 1),
        "ready_false_positives": ready_dropped,
        "non_ready_total": non_ready_total,
        "non_ready_caught_before_triage": non_ready_caught,
        "non_ready_catch_pct": round(100.0 * non_ready_caught / max(non_ready_total, 1), 1),
        "caught_by_rule": dict(caught_by_rule.most_common()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit DATA acquisition yield and backtest prefilter rules.")
    parser.add_argument("--backtest", action="store_true", help="Backtest prefilter rules against all local looks")
    args = parser.parse_args()
    res = run_acquisition_audit(backtest=args.backtest)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
