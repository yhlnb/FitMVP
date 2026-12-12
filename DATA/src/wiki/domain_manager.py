from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from src.config import (
    ARCH_SHOT_TYPES,
    BANNED_FLUFF_WORDS,
    COLOR_CASTS,
    CONCEPT_KIND_TO_FITMVP,
    CURATION_LEDGER_PATH,
    CURATION_STATUSES,
    DATA_DIR,
    DB_PATH,
    DOMAIN_CURATION_LEDGER_PATH,
    DOMAIN_NAMES,
    DOMAIN_REJECT_REASONS,
    HOME_CATEGORY_TO_FITMVP,
    HOME_SHOT_TYPES,
    ITEM_SHOT_TYPES,
    JSON_SNAPSHOT_PATH,
    PERSON_DOMAIN_TO_FITMVP,
    READY_CURATION_STATUSES,
    UNRELIABLE_COLOR_CASTS,
    VISIBLE_CATEGORY_TO_FITMVP,
    WIKI_DIR,
)
from src.db import (
    export_json_snapshot,
    get_look_by_id,
    load_all_looks,
    update_look_curation,
)
from src.domain_db import (
    DomainRecord,
    export_domain_snapshots,
    find_domain_records_by_sha256,
    get_domain_record_by_id,
    load_all_arch,
    load_all_concepts,
    load_all_home,
    load_all_items,
    load_all_persons,
    load_domain_ledger,
    update_domain_curation,
)
from src.domain_models import (
    ArchAssetRecord,
    BookSource,
    ConceptAssetRecord,
    HomeAssetRecord,
    ItemAssetRecord,
    PersonAssetRecord,
)


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _md_escape(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def _format_books(books: Sequence[BookSource]) -> str:
    if not books:
        return "-"
    parts = []
    for b in books:
        yr = f" ({b.year})" if b.year else ""
        parts.append(f"《{b.title}》— {b.author}{yr}")
    return "; ".join(parts)


def concept_slug(concept_id: str) -> str:
    """Return canonical slug part of a concept ID (e.g. 'aes-bauhaus_functionalism' -> 'bauhaus_functionalism')."""
    if "-" in concept_id:
        return concept_id.split("-", 1)[1].strip().lower()
    return concept_id.strip().lower()


def build_concept_tag_index(concepts: Sequence[ConceptAssetRecord]) -> Dict[str, List[str]]:
    """Map normalized tag tokens (concept id, canonical slug, and tag_aliases) -> sorted concept IDs."""
    mapping: Dict[str, Set[str]] = {}
    for c in concepts:
        keys = {c.id.lower(), concept_slug(c.id)}
        for ta in c.tag_aliases:
            cleaned = str(ta).strip().lower()
            if cleaned:
                keys.add(cleaned)
        for k in keys:
            mapping.setdefault(k, set()).add(c.id)
    return {k: sorted(v) for k, v in mapping.items()}


def resolve_tags_to_concepts(
    tags: Sequence[str],
    concepts: Sequence[ConceptAssetRecord],
    *,
    aesthetic_only: bool = False,
) -> List[str]:
    """Resolve entity tags to matching DATA concept IDs (deterministic order, deduped)."""
    tag_index = build_concept_tag_index(concepts)
    seen: Set[str] = set()
    ordered: List[str] = []
    for raw in tags:
        key = str(raw).strip().lower()
        for cid in tag_index.get(key, []):
            if aesthetic_only and not cid.startswith("aes-"):
                continue
            if cid not in seen:
                seen.add(cid)
                ordered.append(cid)
    return ordered


# ---------------- Quality Gate / Eval Validator ----------------

def validate_domain_curation_item(
    domain: str,
    item: Dict[str, Any],
    *,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """Validate a single curation update against multi-domain quality-gate rules."""
    errors: List[Dict[str, str]] = []
    if domain not in DOMAIN_NAMES:
        return {
            "id": str(item.get("id") or ""),
            "domain": domain,
            "passed": False,
            "errors": [{"code": "unknown_domain", "detail": f"非法 domain='{domain}'"}],
        }

    raw_id = str(item.get("id") or "").strip()
    raw_sha = str(item.get("sha256") or "").strip().lower()
    status = str(item.get("curation_status") or item.get("status") or "").strip()
    reject_reason = str(item.get("reject_reason") or "").strip()
    score = item.get("quality_score")
    notes = str(item.get("curation_notes") if "curation_notes" in item else item.get("notes", "") or "").strip()
    fact_verified = item.get("fact_verified")

    rec: Optional[DomainRecord] = get_domain_record_by_id(domain, raw_id, db_path) if raw_id else None
    if rec is None and raw_sha:
        matches = find_domain_records_by_sha256(raw_sha, domain=domain, db_path=db_path)
        if len(matches) == 1:
            rec = matches[0][1]
            raw_id = rec.id
    if rec is None:
        errors.append({"code": "unknown_record_id", "detail": f"{domain} id='{raw_id}' 不存在于 snapshot.db"})
    elif raw_sha and not rec.sha256.startswith(raw_sha):
        errors.append(
            {
                "code": "sha256_id_mismatch",
                "detail": f"id='{rec.id}' 实际 sha256={rec.sha256[:12]}，与传入 {raw_sha} 不一致",
            }
        )

    if status not in CURATION_STATUSES:
        errors.append({"code": "invalid_curation_status", "detail": f"非法 curation_status='{status}'"})
    if reject_reason and reject_reason not in DOMAIN_REJECT_REASONS:
        errors.append({"code": "invalid_reject_reason", "detail": f"非法 reject_reason='{reject_reason}'"})
    if status == "rejected" and not reject_reason:
        errors.append({"code": "missing_reject_reason", "detail": "rejected 时必须填写 reject_reason"})
    if status in READY_CURATION_STATUSES and reject_reason:
        errors.append({"code": "ready_with_reject_reason", "detail": f"{status} 不应携带 reject_reason"})

    if score is not None and (not isinstance(score, int) or score < 1 or score > 5):
        errors.append({"code": "invalid_quality_score", "detail": f"quality_score 须为 1–5 整数，当前 {score}"})
    if status == "featured" and score is not None and score < 4:
        errors.append({"code": "featured_low_score", "detail": f"featured 标杆素材 quality_score 须 >= 4，当前 {score}"})

    # Banned AI fluff check
    hit_fluff = [w for w in BANNED_FLUFF_WORDS if w in notes]
    if hit_fluff:
        errors.append({"code": "banned_fluff_word", "detail": f"curation_notes 命中禁用空词：{', '.join(hit_fluff)}"})

    # Fact verification requirement for ready pool
    effective_verified = fact_verified if fact_verified is not None else (rec.fact_verified if rec else False)
    if status in READY_CURATION_STATUSES and not effective_verified:
        errors.append({"code": "ready_unverified_fact", "detail": f"{status} 状态要求 fact_verified=true"})

    # Domain-specific rules
    if domain == "items":
        shot_type = str(
            item.get("item_shot_type")
            or item.get("shot_type")
            or (rec.item_shot_type if isinstance(rec, ItemAssetRecord) else "unknown")
        ).strip()
        color_cast = str(item.get("color_cast") or (rec.color_cast if isinstance(rec, ItemAssetRecord) else "unknown")).strip()
        color_reliable = item.get("color_reliable")
        if color_reliable is None and isinstance(rec, ItemAssetRecord):
            color_reliable = rec.color_reliable

        if shot_type not in ITEM_SHOT_TYPES:
            errors.append({"code": "invalid_shot_type", "detail": f"非法 items shot_type='{shot_type}'"})
        if color_cast not in COLOR_CASTS:
            errors.append({"code": "invalid_color_cast", "detail": f"非法 color_cast='{color_cast}'"})
        if color_cast in UNRELIABLE_COLOR_CASTS and color_reliable is True:
            errors.append({"code": "color_cast_reliable_conflict", "detail": f"color_cast='{color_cast}' 时 color_reliable 必须为 false"})

        if status in READY_CURATION_STATUSES:
            if shot_type in ("unknown", "collage"):
                errors.append({"code": "ready_bad_shot_type", "detail": f"{status} 状态不允许 item_shot_type='{shot_type}'"})
            if color_cast == "unknown":
                errors.append({"code": "ready_unknown_color_cast", "detail": f"{status} 状态必须标注 color_cast"})
            if color_reliable is None and color_cast not in UNRELIABLE_COLOR_CASTS:
                errors.append({"code": "ready_missing_color_reliable", "detail": f"{status} 状态必须标注 color_reliable"})

    elif domain in ("home", "arch"):
        allowed_shots = HOME_SHOT_TYPES if domain == "home" else ARCH_SHOT_TYPES
        shot_type = str(item.get("shot_type") or (rec.shot_type if isinstance(rec, (HomeAssetRecord, ArchAssetRecord)) else "unknown")).strip()
        color_cast = str(item.get("color_cast") or (rec.color_cast if isinstance(rec, (HomeAssetRecord, ArchAssetRecord)) else "unknown")).strip()
        color_reliable = item.get("color_reliable")
        if color_reliable is None and isinstance(rec, (HomeAssetRecord, ArchAssetRecord)):
            color_reliable = rec.color_reliable

        if shot_type not in allowed_shots:
            errors.append({"code": "invalid_shot_type", "detail": f"非法 {domain} shot_type='{shot_type}'"})
        if color_cast not in COLOR_CASTS:
            errors.append({"code": "invalid_color_cast", "detail": f"非法 color_cast='{color_cast}'"})
        if color_cast in UNRELIABLE_COLOR_CASTS and color_reliable is True:
            errors.append({"code": "color_cast_reliable_conflict", "detail": f"color_cast='{color_cast}' 时 color_reliable 必须为 false"})

        if status in READY_CURATION_STATUSES:
            if shot_type in ("unknown", "collage"):
                errors.append({"code": "ready_bad_shot_type", "detail": f"{status} 状态不允许 shot_type='{shot_type}'"})
            if color_cast == "unknown":
                errors.append({"code": "ready_unknown_color_cast", "detail": f"{status} 状态必须标注 color_cast"})
            if color_reliable is None and color_cast not in UNRELIABLE_COLOR_CASTS:
                errors.append({"code": "ready_missing_color_reliable", "detail": f"{status} 状态必须标注 color_reliable"})

    elif domain == "concepts" and isinstance(rec, ConceptAssetRecord):
        if item.get("recommendable") is True:
            errors.append({"code": "concept_not_recommendable", "detail": "概念卡（AES/IDEA）不可标记为独立推荐实体"})
        summary_fluff = [w for w in BANNED_FLUFF_WORDS if w in rec.factual_summary]
        if summary_fluff:
            errors.append({"code": "summary_banned_fluff", "detail": f"factual_summary 命中禁用空词：{summary_fluff}"})
        if status in READY_CURATION_STATUSES:
            valid_books = [b for b in rec.source_books if b.title.strip() and b.author.strip()]
            if not valid_books:
                errors.append({"code": "concept_missing_book_source", "detail": "概念入可用池必须至少附带 1 本结构化书籍出处（title + author）"})

    elif domain == "persons" and isinstance(rec, PersonAssetRecord):
        if item.get("recommendable") is True:
            errors.append({"code": "person_not_recommendable", "detail": "人物仅作意象锚点，严禁标记为独立推荐实体（recommendable 必须为 false）"})
        bio_fluff = [w for w in BANNED_FLUFF_WORDS if w in rec.factual_bio]
        if bio_fluff:
            errors.append({"code": "bio_banned_fluff", "detail": f"factual_bio 命中禁用空词：{bio_fluff}"})
        if status in READY_CURATION_STATUSES:
            has_source = bool([b for b in rec.source_books if b.title.strip() and b.author.strip()]) or bool(rec.source_urls)
            if not has_source:
                errors.append({"code": "person_missing_source", "detail": "人物锚点入可用池须至少附带 1 本专著/访谈录或权威出处链接"})

    return {
        "id": raw_id,
        "domain": domain,
        "passed": len(errors) == 0,
        "errors": errors,
    }


# ---------------- Wiki Sync for Multi-Domain Catalogs ----------------

def sync_domain_wiki(
    *,
    db_path: Path = DB_PATH,
    wiki_dir: Path = WIKI_DIR,
) -> Dict[str, Any]:
    """Generate structured Markdown catalogs for home, arch, concepts, and persons."""
    catalog_dir = wiki_dir / "catalog"
    catalog_dir.mkdir(parents=True, exist_ok=True)
    synced_at = _utc_now_str()

    items = load_all_items(db_path)
    homes = load_all_home(db_path)
    arches = load_all_arch(db_path)
    concepts = load_all_concepts(db_path)
    persons = load_all_persons(db_path)

    # 0. Items approved catalog (single-item product shots -> items_db / ITM-)
    ready_items = sorted(
        [r for r in items if r.curation_status in READY_CURATION_STATUSES],
        key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0), r.brand_slug, r.id),
    )
    item_lines = [
        "# FitMVP 单品可用素材总表（Items Approved & Featured Catalog）",
        "",
        f"> 自动同步时间：`{synced_at}` · 共 **{len(ready_items)}** 条可用（可推荐单品图 → 下游 `items_db/` `ITM-`；SQLite 视图 `fitmvp_ready_items`）。",
        "",
    ]
    if ready_items:
        item_lines.append("| ID | FitMVP 编号 | sha256 | 状态 | 品类 | 构图 | 评分 | 品牌 | 商品名 | 成分原文 | FitMVP 相对路径 | 质检备注 | 来源页 |")
        item_lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in ready_items:
            cat_cn = VISIBLE_CATEGORY_TO_FITMVP.get(r.category, r.category)
            fitmvp_ref = r.downstream_refs.get("fitmvp") or "-"
            url = r.product_url or r.source_page_url
            item_lines.append(
                f"| `{r.id}` | `{fitmvp_ref}` | `{r.sha256[:12]}` | `{r.curation_status}` | {cat_cn} | `{r.item_shot_type}` | "
                f"{r.quality_score or '-'} | {_md_escape(r.brand)} | {_md_escape(r.product_name)} | "
                f"{_md_escape(r.materials_raw or '-')} | `DATA/data/{r.image_path}` | "
                f"{_md_escape(r.curation_notes)} | {url} |"
            )
    else:
        item_lines.append("_暂无已通过质检的单品素材。_")
    (catalog_dir / "items_approved.md").write_text("\n".join(item_lines) + "\n", encoding="utf-8")

    # 1. Home approved catalog
    ready_home = sorted(
        [r for r in homes if r.curation_status in READY_CURATION_STATUSES],
        key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0), r.id),
    )
    home_lines = [
        "# FitMVP 家居可用素材总表（Home Approved & Featured Catalog）",
        "",
        f"> 自动同步时间：`{synced_at}` · 共 **{len(ready_home)}** 条可用（可推荐实体 → 下游 `home_db/` `HOM-`；SQLite 视图 `fitmvp_ready_home`）。",
        "",
    ]
    if ready_home:
        home_lines.append("| ID | FitMVP 编号 | sha256 | 状态 | 类别 | 评分 | 标题 | 设计师 / 品牌 | 材料 | 年份 | 概念候选 | FitMVP 相对路径 | 授权说明 | 质检备注 | 来源页 |")
        home_lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in ready_home:
            cat_cn = HOME_CATEGORY_TO_FITMVP.get(r.home_category, r.home_category)
            maker = " / ".join(x for x in (r.designer, r.brand) if x) or "-"
            cands = ", ".join(f"`{c}`" for c in resolve_tags_to_concepts(r.tags, concepts)) or "-"
            fitmvp_ref = r.downstream_refs.get("fitmvp") or "-"
            home_lines.append(
                f"| `{r.id}` | `{fitmvp_ref}` | `{r.sha256[:12]}` | `{r.curation_status}` | {cat_cn} | {r.quality_score or '-'} | "
                f"{_md_escape(r.title)} | {_md_escape(maker)} | {_md_escape('、'.join(r.materials))} | "
                f"{r.year or '-'} | {cands} | `DATA/data/{r.image_path}` | {_md_escape(r.license_note)} | "
                f"{_md_escape(r.curation_notes)} | {r.source_page_url} |"
            )
    else:
        home_lines.append("_暂无已通过质检的家居素材。_")
    (catalog_dir / "home_approved.md").write_text("\n".join(home_lines) + "\n", encoding="utf-8")

    # 2. Arch approved catalog
    ready_arch = sorted(
        [r for r in arches if r.curation_status in READY_CURATION_STATUSES],
        key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0), r.id),
    )
    arch_lines = [
        "# FitMVP 建筑可用素材总表（Architecture Approved & Featured Catalog）",
        "",
        f"> 自动同步时间：`{synced_at}` · 共 **{len(ready_arch)}** 条可用（可推荐实体 → 下游 `arch_db/` `ARC-`；SQLite 视图 `fitmvp_ready_arch`）。",
        "",
    ]
    if ready_arch:
        arch_lines.append("| ID | FitMVP 编号 | sha256 | 状态 | 评分 | 建筑名称 | 建筑师 | 地点 | 材料 | 建成年份 | 概念候选 | FitMVP 相对路径 | 授权说明 | 质检备注 | 来源页 |")
        arch_lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in ready_arch:
            loc = f"{r.location_city}, {r.location_country}".strip(", ")
            cands = ", ".join(f"`{c}`" for c in resolve_tags_to_concepts(r.tags, concepts)) or "-"
            fitmvp_ref = r.downstream_refs.get("fitmvp") or "-"
            arch_lines.append(
                f"| `{r.id}` | `{fitmvp_ref}` | `{r.sha256[:12]}` | `{r.curation_status}` | {r.quality_score or '-'} | "
                f"{_md_escape(r.title)} | {_md_escape(r.architect)} | {_md_escape(loc)} | "
                f"{_md_escape('、'.join(r.materials))} | {r.year_completed or '-'} | {cands} | "
                f"`DATA/data/{r.image_path}` | {_md_escape(r.license_note)} | "
                f"{_md_escape(r.curation_notes)} | {r.source_page_url} |"
            )
    else:
        arch_lines.append("_暂无已通过质检的建筑素材。_")
    (catalog_dir / "arch_approved.md").write_text("\n".join(arch_lines) + "\n", encoding="utf-8")

    # 3. Concepts approved catalog (book-curated: Aesthetic hubs + Philosophical Ideas)
    ready_aes = sorted(
        [r for r in concepts if r.concept_kind == "aesthetic" and r.curation_status in READY_CURATION_STATUSES],
        key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0), r.id),
    )
    ready_idea = sorted(
        [r for r in concepts if r.concept_kind == "idea" and r.curation_status in READY_CURATION_STATUSES],
        key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0), r.id),
    )
    concept_lines = [
        "# FitMVP 概念与思想可用素材总表（Book-Curated Concepts Catalog）",
        "",
        f"> 自动同步时间：`{synced_at}` · 审美概念 **{len(ready_aes)}** 条（枢纽 → `AES-`），思想/哲学概念 **{len(ready_idea)}** 条（只作解释、**不可独立推荐** → `IDEA-`）。",
        "> 全部按书籍/原典整理，入池均须通过书目核查（`source_books` 非空且 `fact_verified=true`）。",
        "",
        "## 一、审美概念枢纽（`fitmvp_ready_aesthetic_concepts` → `AES-`）",
        "",
    ]
    if ready_aes:
        concept_lines.append("| ID | sha256 | 状态 | 名称 | 别名 | 标签别名 (`tag_aliases`) | 源起年代/地域 | 核心书目来源 | 客观摘要 |")
        concept_lines.append("|---|---|---|---|---|---|---|---|---|")
        for r in ready_aes:
            origin = " · ".join(x for x in (r.origin_era, r.origin_region) if x) or "-"
            ta_str = ", ".join(f"`{t}`" for t in r.tag_aliases) if r.tag_aliases else f"`{concept_slug(r.id)}`"
            concept_lines.append(
                f"| `{r.id}` | `{r.sha256[:12]}` | `{r.curation_status}` | {_md_escape(r.title)} | "
                f"{_md_escape(', '.join(r.aliases))} | {ta_str} | {_md_escape(origin)} | "
                f"{_md_escape(_format_books(r.source_books))} | {_md_escape(r.factual_summary)} |"
            )
    else:
        concept_lines.append("_暂无已通过质检的审美概念。_")

    concept_lines.extend(
        [
            "",
            "## 二、哲学与思想概念（`fitmvp_ready_idea_concepts` → `IDEA-` · 严禁独立推荐，只作解释）",
            "",
        ]
    )
    if ready_idea:
        concept_lines.append("| ID | sha256 | 状态 | 名称 | 别名 | 源起年代/地域 | 核心书目来源 | 关联审美 | 客观摘要 |")
        concept_lines.append("|---|---|---|---|---|---|---|---|---|")
        for r in ready_idea:
            origin = " · ".join(x for x in (r.origin_era, r.origin_region) if x) or "-"
            concept_lines.append(
                f"| `{r.id}` | `{r.sha256[:12]}` | `{r.curation_status}` | {_md_escape(r.title)} | "
                f"{_md_escape(', '.join(r.aliases))} | {_md_escape(origin)} | "
                f"{_md_escape(_format_books(r.source_books))} | {_md_escape(', '.join(r.related_concept_ids))} | "
                f"{_md_escape(r.factual_summary)} |"
            )
    else:
        concept_lines.append("_暂无已通过质检的思想概念。_")
    (catalog_dir / "concepts_approved.md").write_text("\n".join(concept_lines) + "\n", encoding="utf-8")

    # 4. Persons anchor-only catalog (independent table, NEVER recommended)
    ready_persons = sorted(
        [r for r in persons if r.curation_status in READY_CURATION_STATUSES],
        key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0), r.id),
    )
    person_lines = [
        "# FitMVP 人物意象锚点总表（Persons Imagery Anchors · 非推荐实体）",
        "",
        f"> 自动同步时间：`{synced_at}` · 共 **{len(ready_persons)}** 位可用（SQLite 视图 `fitmvp_ready_persons_anchor_only` → 下游 `concepts_db/` `PER-`）。",
        "> **核心红线**：人物在图谱中独立建库，仅作「很有某某的感觉」的**意象锚点（`recommendable = false`）**，**绝不作为独立推荐结果输出**。",
        "",
    ]
    if ready_persons:
        person_lines.append("| ID | sha256 | 状态 | 姓名 | 别名 | 主领域 | 国籍/活跃年代 | 代表作（客观） | 关联概念 | 专著/出处 | 客观特征摘要 |")
        person_lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
        for r in ready_persons:
            dom_cn = PERSON_DOMAIN_TO_FITMVP.get(r.primary_domain, r.primary_domain)
            bg = " · ".join(x for x in (r.nationality, r.active_era) if x) or "-"
            src_str = _format_books(r.source_books) if r.source_books else (r.source_urls[0] if r.source_urls else "-")
            person_lines.append(
                f"| `{r.id}` | `{r.sha256[:12]}` | `{r.curation_status}` | {_md_escape(r.name)} | "
                f"{_md_escape(', '.join(r.aliases))} | {dom_cn} | {_md_escape(bg)} | "
                f"{_md_escape('、'.join(r.notable_works))} | {_md_escape(', '.join(r.related_concept_ids))} | "
                f"{_md_escape(src_str)} | {_md_escape(r.factual_bio)} |"
            )
    else:
        person_lines.append("_暂无已通过质检的人物锚点。_")
    (catalog_dir / "persons_anchor_approved.md").write_text("\n".join(person_lines) + "\n", encoding="utf-8")

    # 5. Multi-domain unreviewed queue & rejected ledger
    unrev_rows: List[Tuple[str, str, str, str]] = []
    rej_rows: List[Tuple[str, str, str, str, str]] = []
    for dom, recs in (("items", items), ("home", homes), ("arch", arches), ("concepts", concepts), ("persons", persons)):
        for r in recs:
            label = r.name if isinstance(r, PersonAssetRecord) else (r.product_name if isinstance(r, ItemAssetRecord) else r.title)
            if r.curation_status == "unreviewed":
                unrev_rows.append((dom, r.id, r.sha256[:12], label))
            elif r.curation_status == "rejected":
                rej_rows.append((dom, r.id, r.sha256[:12], r.reject_reason or "unspecified", r.curation_notes))

    q_lines = [
        "# 多域待质检队列（Multi-Domain Unreviewed Queue）",
        "",
        f"> 自动同步时间：`{synced_at}` · 当前积压 **{len(unrev_rows)}** 条（涵盖家居 / 建筑 / 概念 / 人物）。",
        "",
        "| 资产域 | ID | sha256 | 名称 / 标题 |",
        "|---|---|---|---|",
    ]
    if unrev_rows:
        for dom, rid, sha12, label in unrev_rows:
            q_lines.append(f"| `{dom}` | `{rid}` | `{sha12}` | {_md_escape(label)} |")
    else:
        q_lines.append("| - | - | - | 全部多域素材已质检完毕 |")
    (catalog_dir / "domain_unreviewed_queue.md").write_text("\n".join(q_lines) + "\n", encoding="utf-8")

    rej_lines = [
        "# 多域已废弃账本（Multi-Domain Rejected Ledger）",
        "",
        f"> 自动同步时间：`{synced_at}` · 共 **{len(rej_rows)}** 条软废弃（保留 sha256 防重，隔离于 FitMVP 之外）。",
        "",
        "| 资产域 | ID | sha256 | 废弃原因 | 备注 |",
        "|---|---|---|---|---|",
    ]
    if rej_rows:
        for dom, rid, sha12, reason, notes in rej_rows:
            rej_lines.append(f"| `{dom}` | `{rid}` | `{sha12}` | `{reason}` | {_md_escape(notes)} |")
    else:
        rej_lines.append("| - | - | - | - | 暂无已废弃多域素材 |")
    (catalog_dir / "domain_rejected.md").write_text("\n".join(rej_lines) + "\n", encoding="utf-8")

    def _counts(recs: Sequence[DomainRecord]) -> Dict[str, int]:
        c = Counter(r.curation_status for r in recs)
        return {
            "total": len(recs),
            "ready": c["approved"] + c["featured"],
            "featured": c["featured"],
            "approved": c["approved"],
            "unreviewed": c["unreviewed"],
            "rejected": c["rejected"],
        }

    return {
        "synced_at": synced_at,
        "items": _counts(items),
        "home": _counts(homes),
        "arch": _counts(arches),
        "concepts": _counts(concepts),
        "concepts_aesthetic_ready": len(ready_aes),
        "concepts_idea_ready": len(ready_idea),
        "persons": _counts(persons),
    }


# ---------------- Multi-Domain Lint ----------------

def lint_domains(
    *,
    db_path: Path = DB_PATH,
    data_dir: Path = DATA_DIR,
    ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
    verify_sha256: bool = False,
) -> Dict[str, Any]:
    """Check integrity, book citations, non-recommendable invariants, images, and ledger across all 4 new domains."""
    issues: List[Dict[str, str]] = []
    tracked_images: Set[Path] = set()
    tracked_thumbs: Set[Path] = set()

    items = load_all_items(db_path)
    homes = load_all_home(db_path)
    arches = load_all_arch(db_path)
    concepts = load_all_concepts(db_path)
    persons = load_all_persons(db_path)

    for r in items:
        img_file = (data_dir / r.image_path).resolve()
        thumb_file = (data_dir / r.thumb_path).resolve()
        tracked_images.add(img_file)
        tracked_thumbs.add(thumb_file)
        if not img_file.exists() or img_file.stat().st_size == 0:
            issues.append({"severity": "error", "code": "items_missing_image", "id": r.id, "detail": r.image_path})
        elif verify_sha256:
            actual = hashlib.sha256(img_file.read_bytes()).hexdigest()
            if actual != r.sha256:
                issues.append(
                    {
                        "severity": "error",
                        "code": "items_sha256_mismatch",
                        "id": r.id,
                        "detail": f"db={r.sha256[:12]} disk={actual[:12]}",
                    }
                )
        if not thumb_file.exists() or thumb_file.stat().st_size == 0:
            issues.append({"severity": "error", "code": "items_missing_thumb", "id": r.id, "detail": r.thumb_path})
        if r.curation_status in READY_CURATION_STATUSES:
            chk = validate_domain_curation_item(
                "items",
                {
                    "id": r.id,
                    "curation_status": r.curation_status,
                    "item_shot_type": r.item_shot_type,
                    "color_cast": r.color_cast,
                    "color_reliable": r.color_reliable,
                    "fact_verified": r.fact_verified,
                    "quality_score": r.quality_score,
                    "curation_notes": r.curation_notes,
                },
                db_path=db_path,
            )
            for err in chk["errors"]:
                issues.append({"severity": "warning", "code": f"items_{err['code']}", "id": r.id, "detail": err["detail"]})

    for domain, records in (("home", homes), ("arch", arches)):
        for r in records:
            img_file = (data_dir / r.image_path).resolve()
            thumb_file = (data_dir / r.thumb_path).resolve()
            tracked_images.add(img_file)
            tracked_thumbs.add(thumb_file)

            if not img_file.exists() or img_file.stat().st_size == 0:
                issues.append({"severity": "error", "code": f"{domain}_missing_image", "id": r.id, "detail": r.image_path})
            elif verify_sha256:
                actual = hashlib.sha256(img_file.read_bytes()).hexdigest()
                if actual != r.sha256:
                    issues.append(
                        {
                            "severity": "error",
                            "code": f"{domain}_sha256_mismatch",
                            "id": r.id,
                            "detail": f"db={r.sha256[:12]} disk={actual[:12]}",
                        }
                    )
            if not thumb_file.exists() or thumb_file.stat().st_size == 0:
                issues.append({"severity": "error", "code": f"{domain}_missing_thumb", "id": r.id, "detail": r.thumb_path})

            if r.curation_status in READY_CURATION_STATUSES:
                chk = validate_domain_curation_item(
                    domain,
                    {
                        "id": r.id,
                        "curation_status": r.curation_status,
                        "shot_type": r.shot_type,
                        "color_cast": r.color_cast,
                        "color_reliable": r.color_reliable,
                        "fact_verified": r.fact_verified,
                        "quality_score": r.quality_score,
                        "curation_notes": r.curation_notes,
                    },
                    db_path=db_path,
                )
                for err in chk["errors"]:
                    issues.append({"severity": "warning", "code": f"{domain}_{err['code']}", "id": r.id, "detail": err["detail"]})
                if concepts:
                    aes_cands = resolve_tags_to_concepts(r.tags, concepts, aesthetic_only=True)
                    if not aes_cands:
                        issues.append(
                            {
                                "severity": "warning",
                                "code": f"{domain}_no_concept_candidate",
                                "id": r.id,
                                "detail": f"tags={r.tags} 未命中任何审美概念 slug 或 tag_aliases",
                            }
                        )

    for r in concepts:
        if r.curation_status in READY_CURATION_STATUSES:
            chk = validate_domain_curation_item(
                "concepts",
                {
                    "id": r.id,
                    "curation_status": r.curation_status,
                    "fact_verified": r.fact_verified,
                    "quality_score": r.quality_score,
                    "curation_notes": r.curation_notes,
                },
                db_path=db_path,
            )
            for err in chk["errors"]:
                issues.append({"severity": "warning", "code": f"concepts_{err['code']}", "id": r.id, "detail": err["detail"]})

    for r in persons:
        if r.curation_status in READY_CURATION_STATUSES:
            chk = validate_domain_curation_item(
                "persons",
                {
                    "id": r.id,
                    "curation_status": r.curation_status,
                    "fact_verified": r.fact_verified,
                    "quality_score": r.quality_score,
                    "curation_notes": r.curation_notes,
                },
                db_path=db_path,
            )
            for err in chk["errors"]:
                issues.append({"severity": "warning", "code": f"persons_{err['code']}", "id": r.id, "detail": err["detail"]})

    # Check domain ledger consistency
    ledger = load_domain_ledger(ledger_path)
    curated_shas: Set[str] = set()
    for recs in (items, homes, arches, concepts, persons):
        for r in recs:
            if r.curation_status != "unreviewed" or r.fact_verified or r.curation_notes:
                curated_shas.add(r.sha256)
    missing_ledger = curated_shas - set(ledger.keys())
    if missing_ledger:
        issues.append(
            {
                "severity": "warning",
                "code": "domain_ledger_out_of_sync",
                "id": "*",
                "detail": f"{len(missing_ledger)} curated multi-domain records missing from domain_curation_ledger.json",
            }
        )

    return {
        "tracked_images": tracked_images,
        "tracked_thumbs": tracked_thumbs,
        "counts": {
            "items": len(items),
            "home": len(homes),
            "arch": len(arches),
            "concepts": len(concepts),
            "persons": len(persons),
        },
        "issues": issues,
    }


# ---------------- Export for FitMVP ----------------

def export_domain_for_fitmvp(
    domain: str,
    *,
    db_path: Path = DB_PATH,
    concept_kind: Optional[str] = None,
    featured_only: bool = False,
    limit: int = 30,
    mark_exported: bool = False,
    ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
) -> List[DomainRecord]:
    if domain not in DOMAIN_NAMES:
        raise ValueError(f"Unknown domain: {domain}")
    allowed = {"featured"} if featured_only else set(READY_CURATION_STATUSES)

    if domain == "items":
        pool: List[DomainRecord] = [r for r in load_all_items(db_path) if r.curation_status in allowed]
    elif domain == "home":
        pool = [r for r in load_all_home(db_path) if r.curation_status in allowed]
    elif domain == "arch":
        pool = [r for r in load_all_arch(db_path) if r.curation_status in allowed]
    elif domain == "concepts":
        pool = [
            r for r in load_all_concepts(db_path)
            if r.curation_status in allowed and (not concept_kind or r.concept_kind == concept_kind)
        ]
    else:
        pool = [r for r in load_all_persons(db_path) if r.curation_status in allowed]

    pool.sort(key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0), r.id))
    selected = pool[:limit]

    if mark_exported and selected:
        tag = f"supplied:{_today_str()}"
        for r in selected:
            # Never overwrite an already-linked FitMVP card ID (e.g. HOM-001) with a generic supplied:date tag
            existing_ref = r.downstream_refs.get("fitmvp", "")
            refs_update: Dict[str, str] = {"fitmvp_exported_at": _today_str()}
            if not existing_ref or existing_ref.startswith("supplied:"):
                refs_update["fitmvp"] = tag
            update_domain_curation(
                domain,
                r.id,
                downstream_refs=refs_update,
                db_path=db_path,
                ledger_path=ledger_path,
                export_snapshots=False,
            )
        export_domain_snapshots(db_path)

    return selected


# ---------------- Bidirectional DATA <-> FitMVP Card ID Mapping & Frontmatter Lint ----------------

FITMVP_CARD_DIRS = ("looks_db", "items_db", "home_db", "arch_db", "concepts_db")
FITMVP_TYPE_TO_DOMAIN = {
    "look": "looks",
    "item": "items",
    "home": "home",
    "arch": "arch",
    "aesthetic": "concepts",
    "idea": "concepts",
    "person": "persons",
}


def parse_fitmvp_card_frontmatter(md_path: Path) -> Optional[Dict[str, str]]:
    """Read-only parser for top-level scalar fields in a FitMVP card YAML frontmatter."""
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError:
        return None
    if not text.startswith("---"):
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    fm_block = parts[1]
    fields: Dict[str, str] = {}
    for line in fm_block.splitlines():
        if not line.strip() or line.startswith((" ", "\t", "#", "-")):
            continue
        m = re.match(r"^([^:#\s]+)\s*:\s*(.*)$", line)
        if not m:
            continue
        key = m.group(1).strip()
        val = m.group(2).strip()
        # Strip inline comment outside quotes
        if val and val[0] not in ('"', "'") and " #" in val:
            val = val.split(" #", 1)[0].strip()
        val = val.strip().strip('"').strip("'")
        if val:
            fields[key] = val
    return fields if fields else None


def scan_fitmvp_cards(fitmvp_root: Path) -> List[Dict[str, str]]:
    """Strictly read-only scan of FitMVP card directories for cards referencing DATA via 源ID/sha256."""
    cards: List[Dict[str, str]] = []
    if not fitmvp_root.exists():
        return cards
    for sub in FITMVP_CARD_DIRS:
        d = fitmvp_root / sub
        if not d.exists():
            continue
        for md in sorted(d.glob("*.md")):
            if md.name in ("index.md", "sources.md"):
                continue
            fm = parse_fitmvp_card_frontmatter(md)
            if not fm:
                continue
            card_id = fm.get("id", "")
            # Reserve 000 as example cards per schema/cards.md
            if not card_id or card_id.endswith("-000") or card_id == "000":
                continue
            source_id = fm.get("源ID", "")
            sha = fm.get("sha256", "").lower()
            if not source_id and not sha:
                continue
            cards.append(
                {
                    "fitmvp_id": card_id,
                    "type": fm.get("type", ""),
                    "source_id": source_id,
                    "sha256": sha,
                    "tier": fm.get("tier", ""),
                    "file": str(md.relative_to(fitmvp_root)),
                }
            )
    return cards


def _lookup_any_data_record(
    source_id: str,
    sha_prefix: str,
    *,
    db_path: Path = DB_PATH,
) -> Tuple[Optional[str], Optional[Any]]:
    """Find a DATA record across looks, home, arch, concepts, persons by ID or sha256 prefix."""
    if source_id:
        lk = get_look_by_id(source_id, db_path)
        if lk is not None:
            return "looks", lk
        for dom in DOMAIN_NAMES:
            rec = get_domain_record_by_id(dom, source_id, db_path)
            if rec is not None:
                return dom, rec
    if sha_prefix:
        for lk in load_all_looks(db_path):
            if lk.sha256.startswith(sha_prefix):
                return "looks", lk
        matches = find_domain_records_by_sha256(sha_prefix, db_path=db_path)
        if len(matches) == 1:
            return matches[0]
    return None, None


def lint_fitmvp_frontmatter(
    fitmvp_root: Path,
    *,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """Read-only cross-repo verification between FitMVP card frontmatter (源ID/sha256) and DATA."""
    cards = scan_fitmvp_cards(fitmvp_root)
    issues: List[Dict[str, str]] = []
    id_map: Dict[str, str] = {}

    for card in cards:
        fitmvp_id = card["fitmvp_id"]
        src_id = card["source_id"]
        sha = card["sha256"]
        dom, rec = _lookup_any_data_record(src_id, sha, db_path=db_path)
        if rec is None:
            issues.append(
                {
                    "severity": "error",
                    "code": "fitmvp_card_missing_in_data",
                    "id": fitmvp_id,
                    "detail": f"{card['file']} 引用 源ID='{src_id}' sha256='{sha}' 在 DATA 中不存在",
                }
            )
            continue

        id_map[rec.id] = fitmvp_id
        if src_id and rec.id != src_id:
            issues.append(
                {
                    "severity": "warning",
                    "code": "fitmvp_card_id_drift",
                    "id": fitmvp_id,
                    "detail": f"{card['file']} 写 源ID='{src_id}'，但按 sha256 在 DATA 对应 '{rec.id}'",
                }
            )
        if sha and not rec.sha256.startswith(sha):
            issues.append(
                {
                    "severity": "error",
                    "code": "fitmvp_card_sha256_mismatch",
                    "id": fitmvp_id,
                    "detail": f"{card['file']} 写 sha256='{sha}'，DATA ({rec.id}) 实际为 '{rec.sha256[:12]}'",
                }
            )
        if rec.curation_status == "rejected":
            issues.append(
                {
                    "severity": "warning",
                    "code": "fitmvp_card_uses_rejected",
                    "id": fitmvp_id,
                    "detail": f"{card['file']} 引用了 DATA 已软废弃素材 {rec.id} ({rec.reject_reason})",
                }
            )
        linked = (rec.downstream_refs or {}).get("fitmvp", "")
        if linked != fitmvp_id:
            issues.append(
                {
                    "severity": "warning",
                    "code": "fitmvp_card_not_linked_in_data",
                    "id": rec.id,
                    "detail": f"FitMVP 卡片 {fitmvp_id} ({card['file']}) 尚未写回 DATA downstream_refs.fitmvp（当前='{linked or '-'}'），可运行 link-fitmvp --from-fitmvp-root 同步",
                }
            )

    return {
        "cards_checked": len(cards),
        "id_map": id_map,
        "issues": issues,
    }


def link_fitmvp_id(
    domain: str,
    record_id: str,
    fitmvp_id: str,
    *,
    db_path: Path = DB_PATH,
    looks_ledger_path: Path = CURATION_LEDGER_PATH,
    domain_ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
    looks_json_path: Optional[Path] = JSON_SNAPSHOT_PATH,
    export_snapshots: bool = True,
) -> Optional[Any]:
    """Write an assigned FitMVP card ID (e.g. HOM-001, ARC-001, AES-001, IDEA-001, PER-001, 061) into downstream_refs."""
    refs = {"fitmvp": fitmvp_id.strip(), "fitmvp_linked_at": _today_str()}
    if domain == "looks":
        return update_look_curation(
            record_id,
            downstream_refs=refs,
            db_path=db_path,
            ledger_path=looks_ledger_path,
            json_path=looks_json_path,
        )
    if domain in DOMAIN_NAMES:
        return update_domain_curation(
            domain,
            record_id,
            downstream_refs=refs,
            db_path=db_path,
            ledger_path=domain_ledger_path,
            export_snapshots=export_snapshots,
        )
    raise ValueError(f"Unsupported domain: {domain}")


def sync_links_from_fitmvp_root(
    fitmvp_root: Path,
    *,
    db_path: Path = DB_PATH,
    looks_ledger_path: Path = CURATION_LEDGER_PATH,
    domain_ledger_path: Path = DOMAIN_CURATION_LEDGER_PATH,
    looks_json_path: Optional[Path] = JSON_SNAPSHOT_PATH,
    export_snapshots: bool = True,
) -> Dict[str, Any]:
    """Read-only scan of FitMVP cards to write verified FitMVP IDs back into DATA downstream_refs."""
    cards = scan_fitmvp_cards(fitmvp_root)
    linked: List[Dict[str, str]] = []
    skipped: List[Dict[str, str]] = []
    looks_touched = False
    domains_touched = False

    for card in cards:
        dom, rec = _lookup_any_data_record(card["source_id"], card["sha256"], db_path=db_path)
        if dom is None or rec is None:
            skipped.append({"fitmvp_id": card["fitmvp_id"], "reason": "missing_in_data"})
            continue
        if card["sha256"] and not rec.sha256.startswith(card["sha256"]):
            skipped.append({"fitmvp_id": card["fitmvp_id"], "reason": "sha256_mismatch"})
            continue
        link_fitmvp_id(
            dom,
            rec.id,
            card["fitmvp_id"],
            db_path=db_path,
            looks_ledger_path=looks_ledger_path,
            domain_ledger_path=domain_ledger_path,
            looks_json_path=None,
            export_snapshots=False,
        )
        if dom == "looks":
            looks_touched = True
        else:
            domains_touched = True
        linked.append({"domain": dom, "data_id": rec.id, "fitmvp_id": card["fitmvp_id"], "file": card["file"]})

    if looks_touched and looks_json_path is not None:
        export_json_snapshot(db_path, looks_json_path)
    if domains_touched and export_snapshots:
        export_domain_snapshots(db_path)

    return {
        "fitmvp_root": str(fitmvp_root),
        "cards_scanned": len(cards),
        "linked_count": len(linked),
        "linked": linked,
        "skipped": skipped,
    }
