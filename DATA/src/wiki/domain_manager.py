from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from src.config import (
    ARCH_SHOT_TYPES,
    BANNED_FLUFF_WORDS,
    COLOR_CASTS,
    CONCEPT_KIND_TO_FITMVP,
    CURATION_STATUSES,
    DATA_DIR,
    DB_PATH,
    DOMAIN_CURATION_LEDGER_PATH,
    DOMAIN_NAMES,
    DOMAIN_REJECT_REASONS,
    HOME_CATEGORY_TO_FITMVP,
    HOME_SHOT_TYPES,
    PERSON_DOMAIN_TO_FITMVP,
    READY_CURATION_STATUSES,
    UNRELIABLE_COLOR_CASTS,
    WIKI_DIR,
)
from src.domain_db import (
    DomainRecord,
    export_domain_snapshots,
    find_domain_records_by_sha256,
    get_domain_record_by_id,
    load_all_arch,
    load_all_concepts,
    load_all_home,
    load_all_persons,
    load_domain_ledger,
    update_domain_curation,
)
from src.domain_models import (
    ArchAssetRecord,
    BookSource,
    ConceptAssetRecord,
    HomeAssetRecord,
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
    if domain in ("home", "arch"):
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

    homes = load_all_home(db_path)
    arches = load_all_arch(db_path)
    concepts = load_all_concepts(db_path)
    persons = load_all_persons(db_path)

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
        home_lines.append("| ID | sha256 | 状态 | 类别 | 评分 | 标题 | 设计师 / 品牌 | 材料 | 年份 | FitMVP 相对路径 | 授权说明 | 质检备注 | 来源页 |")
        home_lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in ready_home:
            cat_cn = HOME_CATEGORY_TO_FITMVP.get(r.home_category, r.home_category)
            maker = " / ".join(x for x in (r.designer, r.brand) if x) or "-"
            home_lines.append(
                f"| `{r.id}` | `{r.sha256[:12]}` | `{r.curation_status}` | {cat_cn} | {r.quality_score or '-'} | "
                f"{_md_escape(r.title)} | {_md_escape(maker)} | {_md_escape('、'.join(r.materials))} | "
                f"{r.year or '-'} | `DATA/data/{r.image_path}` | {_md_escape(r.license_note)} | "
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
        arch_lines.append("| ID | sha256 | 状态 | 评分 | 建筑名称 | 建筑师 | 地点 | 材料 | 建成年份 | FitMVP 相对路径 | 授权说明 | 质检备注 | 来源页 |")
        arch_lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in ready_arch:
            loc = f"{r.location_city}, {r.location_country}".strip(", ")
            arch_lines.append(
                f"| `{r.id}` | `{r.sha256[:12]}` | `{r.curation_status}` | {r.quality_score or '-'} | "
                f"{_md_escape(r.title)} | {_md_escape(r.architect)} | {_md_escape(loc)} | "
                f"{_md_escape('、'.join(r.materials))} | {r.year_completed or '-'} | "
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
        concept_lines.append("| ID | sha256 | 状态 | 名称 | 别名 | 源起年代/地域 | 核心书目来源 | 客观摘要 |")
        concept_lines.append("|---|---|---|---|---|---|---|---|")
        for r in ready_aes:
            origin = " · ".join(x for x in (r.origin_era, r.origin_region) if x) or "-"
            concept_lines.append(
                f"| `{r.id}` | `{r.sha256[:12]}` | `{r.curation_status}` | {_md_escape(r.title)} | "
                f"{_md_escape(', '.join(r.aliases))} | {_md_escape(origin)} | "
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
    for dom, recs in (("home", homes), ("arch", arches), ("concepts", concepts), ("persons", persons)):
        for r in recs:
            label = r.name if isinstance(r, PersonAssetRecord) else r.title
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

    homes = load_all_home(db_path)
    arches = load_all_arch(db_path)
    concepts = load_all_concepts(db_path)
    persons = load_all_persons(db_path)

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
    for recs in (homes, arches, concepts, persons):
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

    if domain == "home":
        pool: List[DomainRecord] = [r for r in load_all_home(db_path) if r.curation_status in allowed]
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
            update_domain_curation(
                domain,
                r.id,
                downstream_refs={"fitmvp": tag},
                db_path=db_path,
                ledger_path=ledger_path,
                export_snapshots=False,
            )
        export_domain_snapshots(db_path)

    return selected
