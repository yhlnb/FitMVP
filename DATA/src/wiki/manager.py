from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from src.config import (
    ARCH_SHOT_TYPES,
    BANNED_FLUFF_WORDS,
    BRAND_MAP,
    COLOR_CASTS,
    CONCEPT_KINDS,
    CURATION_LEDGER_PATH,
    CURATION_STATUSES,
    DATA_DIR,
    DB_PATH,
    DOMAIN_CURATION_LEDGER_PATH,
    DOMAIN_NAMES,
    EVAL_CASES_DIR,
    EVAL_LOG_PATH,
    HOME_SHOT_TYPES,
    IMAGES_DIR,
    JSON_SNAPSHOT_PATH,
    MANIFEST_PATH,
    PROBE_REPORT_PATH,
    READY_CURATION_STATUSES,
    SHOT_TYPES,
    SOURCE_CONTEXTS,
    THUMBS_DIR,
    VIEW_ANGLES,
    VISIBLE_CATEGORIES,
    VISIBLE_CATEGORY_TO_FITMVP,
    WIKI_DIR,
    WIKI_LOG_PATH,
)
from src.db import (
    export_json_snapshot,
    find_looks_by_sha256,
    get_look_by_id,
    load_all_looks,
    load_curation_ledger,
    sync_ledger_from_db,
    update_look_curation,
)
from src.domain_db import (
    export_domain_snapshots,
    find_domain_records_by_sha256,
    get_domain_record_by_id,
    load_all_concepts,
    update_domain_curation,
)
from src.models import LookRecord
from src.wiki.domain_manager import (
    export_domain_for_fitmvp,
    link_fitmvp_id,
    lint_domains,
    lint_fitmvp_frontmatter,
    resolve_tags_to_concepts,
    sync_domain_wiki,
    sync_links_from_fitmvp_root,
    validate_domain_curation_item,
)
from src.wiki.eval_runner import (
    append_badcase,
    evaluate_case_file,
    run_eval_suite,
    validate_triage_item,
)


MANUAL_START = "<!-- MANUAL_NOTES_START -->"
MANUAL_END = "<!-- MANUAL_NOTES_END -->"

NON_OUTFIT_SHOT_TYPES = {"closeup_detail", "flatlay_product", "editorial_mood", "collage"}


def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _visible_cn(r: LookRecord) -> str:
    """visible_categories rendered as FitMVP 品类 names, e.g. 外套/内搭/下装/鞋履."""
    if not r.visible_categories:
        return "-"
    return "/".join(VISIBLE_CATEGORY_TO_FITMVP.get(c, c) for c in r.visible_categories)


def _color_flag(r: LookRecord) -> str:
    if r.color_reliable is None:
        return "-"
    flag = "可信" if r.color_reliable else "不可信"
    return f"{flag}·{r.color_cast}" if r.color_cast != "unknown" else flag


def _utc_now_str() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _md_escape(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


BRAND_TRAITS_START = "<!-- BRAND_TRAITS_START -->"
BRAND_TRAITS_END = "<!-- BRAND_TRAITS_END -->"
BRAND_TRAIT_SECTIONS = ("版型与尺码", "常用面料", "色板", "价格带", "拍摄惯例")
BRAND_TRAIT_PLACEHOLDER = "_待梳理_"
# Look IDs look like `auralee-2025-034` / `j_press-curated-027`
LOOK_ID_PATTERN = re.compile(r"\b([a-z0-9_]+-[a-z0-9_]+-\d{3})\b")


def _default_brand_traits_block() -> str:
    parts: List[str] = []
    for title in BRAND_TRAIT_SECTIONS:
        parts.extend([f"### {title}", BRAND_TRAIT_PLACEHOLDER, ""])
    return "\n".join(parts).rstrip()


def _extract_marked_block(path: Path, start_marker: str, end_marker: str) -> str:
    if not path.exists():
        return ""
    content = path.read_text(encoding="utf-8")
    start = content.find(start_marker)
    end = content.find(end_marker)
    if start != -1 and end != -1 and end > start:
        return content[start + len(start_marker) : end].strip()
    return ""


def _extract_manual_block(path: Path) -> str:
    return _extract_marked_block(path, MANUAL_START, MANUAL_END)


def _extract_brand_traits_block(path: Path) -> str:
    return _extract_marked_block(path, BRAND_TRAITS_START, BRAND_TRAITS_END)


def lint_brand_traits(
    brand_slug: str,
    block: str,
    looks_by_id: Dict[str, LookRecord],
) -> List[Dict[str, str]]:
    """Check that each filled brand-trait bullet carries evidence (a Look ID of this brand or a source URL)
    and contains no banned fluff words. Placeholder sections are skipped."""
    issues: List[Dict[str, str]] = []
    present = {line[4:].strip() for line in block.splitlines() if line.startswith("### ")}
    for title in BRAND_TRAIT_SECTIONS:
        if title not in present:
            issues.append(
                {"severity": "warning", "code": "brand_trait_section_missing", "id": brand_slug, "detail": f"缺少小节：{title}"}
            )
    for raw in block.splitlines():
        line = raw.strip()
        if not line.startswith(("- ", "* ")):
            continue
        hit = [w for w in BANNED_FLUFF_WORDS if w in line]
        if hit:
            issues.append(
                {"severity": "warning", "code": "brand_trait_fluff", "id": brand_slug, "detail": f"命中禁用空词 {hit}：{line[:60]}"}
            )
        ids = LOOK_ID_PATTERN.findall(line)
        has_url = "http://" in line or "https://" in line
        if not ids and not has_url:
            issues.append(
                {"severity": "warning", "code": "brand_trait_no_evidence", "id": brand_slug, "detail": f"缺证据（库内 Look ID 或来源 URL）：{line[:60]}"}
            )
        for look_id in ids:
            rec = looks_by_id.get(look_id)
            if rec is None:
                issues.append(
                    {"severity": "warning", "code": "brand_trait_bad_evidence", "id": brand_slug, "detail": f"证据图不存在：{look_id}"}
                )
            elif rec.brand_slug != brand_slug:
                issues.append(
                    {
                        "severity": "warning",
                        "code": "brand_trait_bad_evidence",
                        "id": brand_slug,
                        "detail": f"证据图 {look_id} 属于 {rec.brand_slug}，不是本品牌",
                    }
                )
    return issues


def ensure_wiki_log(log_path: Path = WIKI_LOG_PATH) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if not log_path.exists():
        log_path.write_text(
            "# DATA LLM Wiki 操作日志\n\n"
            "> 只追加，不改写。每条以 `## [YYYY-MM-DD] 动作 | 对象` 开头，便于 `grep \"^## \\[\" wiki/log.md | tail -10` 查看最近操作。\n",
            encoding="utf-8",
        )


def append_wiki_log(
    action: str,
    target: str,
    details: Optional[Sequence[str]] = None,
    *,
    log_path: Path = WIKI_LOG_PATH,
) -> None:
    ensure_wiki_log(log_path)
    lines = [f"\n## [{_today_str()}] {action} | {target}"]
    for item in details or []:
        lines.append(f"- {item}")
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


def sync_wiki(
    *,
    db_path: Path = DB_PATH,
    wiki_dir: Path = WIKI_DIR,
    manifest_path: Path = MANIFEST_PATH,
    probe_report_path: Path = PROBE_REPORT_PATH,
) -> Dict[str, Any]:
    """Generate and refresh all structured Markdown knowledge pages in wiki/ from snapshot.db."""
    looks = load_all_looks(db_path)
    brands_dir = wiki_dir / "brands"
    catalog_dir = wiki_dir / "catalog"
    brands_dir.mkdir(parents=True, exist_ok=True)
    catalog_dir.mkdir(parents=True, exist_ok=True)
    ensure_wiki_log(wiki_dir / "log.md")

    status_counts = Counter(r.curation_status for r in looks)
    shot_counts = Counter(r.shot_type for r in looks)
    style_counts: Counter[str] = Counter()
    by_brand: Dict[str, List[LookRecord]] = defaultdict(list)

    for rec in looks:
        by_brand[rec.brand_slug].append(rec)
        for s in rec.styles:
            style_counts[s] += 1

    ready_looks = [r for r in looks if r.curation_status in READY_CURATION_STATUSES]
    rejected_looks = [r for r in looks if r.curation_status == "rejected"]
    unreviewed_looks = [r for r in looks if r.curation_status == "unreviewed"]

    manifest_meta: Dict[str, Any] = {}
    if manifest_path.exists():
        try:
            manifest_meta = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest_meta = {}

    snapshot_at = manifest_meta.get("snapshot_at") or max((r.snapshot_at for r in looks), default="-")
    synced_at = _utc_now_str()

    # 1. Per-brand dossier pages: wiki/brands/{brand_slug}.md
    brand_rows: List[Tuple[str, str, int, int, int, int, int, str]] = []
    for slug, items in sorted(by_brand.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        brand_name = items[0].brand
        spec = BRAND_MAP.get(slug)
        c_stat = Counter(r.curation_status for r in items)
        c_season = Counter(r.season for r in items)
        c_gender = Counter(r.gender for r in items)
        c_shot = Counter(r.shot_type for r in items)

        ready = sorted(
            [r for r in items if r.curation_status in READY_CURATION_STATUSES],
            key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0), r.id),
        )
        rejected = [r for r in items if r.curation_status == "rejected"]
        unreviewed = [r for r in items if r.curation_status == "unreviewed"]

        style_line = ", ".join(spec.styles) if spec else ", ".join(items[0].styles)
        brand_rows.append(
            (
                brand_name,
                slug,
                len(items),
                c_stat["featured"],
                c_stat["approved"],
                c_stat["unreviewed"],
                c_stat["rejected"],
                style_line,
            )
        )

        brand_file = brands_dir / f"{slug}.md"
        manual_notes = _extract_manual_block(brand_file)
        brand_traits = _extract_brand_traits_block(brand_file)

        lines: List[str] = [
            f"# {brand_name}（`{slug}`）",
            "",
            f"> 自动同步时间：`{synced_at}` · 上级索引：[wiki/index.md](../index.md)",
            "",
            "## 品牌档案",
            f"- **品牌名**：{brand_name}",
            f"- **Slug / Source**：`{slug}` / `{items[0].source}`",
            f"- **官网**：{spec.base_url if spec else '-'}",
            f"- **风格线（品牌级配置，仅供粗筛参考）**：`{style_line}`",
            f"- **当前素材数**：{len(items)} 张（精选 `{c_stat['featured']}` · 可用 `{c_stat['approved']}` · 待审 `{c_stat['unreviewed']}` · 已弃 `{c_stat['rejected']}` · 归档 `{c_stat['archived']}`）",
            f"- **季节分布**：" + " / ".join(f"`{k}` ({v})" for k, v in c_season.most_common()),
            f"- **性别分布**：" + " / ".join(f"`{k}` ({v})" for k, v in c_gender.most_common()),
            f"- **构图分布**：" + " / ".join(f"`{k}` ({v})" for k, v in c_shot.most_common()),
            "",
            "## 人工 / Agent 观察备注",
            MANUAL_START,
            manual_notes or "（可在此记录该品牌 Lookbook 的常见噪声类型、拍摄特点、最适合 FitMVP 的季节或版型亮点；sync 时会自动保留此区块。）",
            MANUAL_END,
            "",
            "## 品牌规律（版型 / 面料 / 色板 / 价格 / 拍摄）",
            "",
            "> 只写可验证的客观规律，每条以 `- ` 开头并附证据：本品牌库内 Look ID（看图得出）或官网来源 URL（尺码表、成分、价格）。",
            "> 仅作 FitMVP 拆图与导购的**先验**，不得替代逐图看图；写法见 `wiki/schema/curation.md` 第七节。sync 时自动保留此区块。",
            "",
            BRAND_TRAITS_START,
            brand_traits or _default_brand_traits_block(),
            BRAND_TRAITS_END,
            "",
            f"## 可供 FitMVP 选用清单（`approved` + `featured`：{len(ready)} 张）",
            "",
        ]

        if ready:
            lines.append("| ID | sha256 | 状态 | 构图 | 评分 | 季节 | 性别 | FitMVP 相对路径 | 备注 |")
            lines.append("|---|---|---|---|---|---|---|---|---|")
            for r in ready:
                score_str = str(r.quality_score) if r.quality_score is not None else "-"
                lines.append(
                    f"| `{r.id}` | `{r.sha256[:12]}` | `{r.curation_status}` | `{r.shot_type}` | {score_str} | "
                    f"{_md_escape(r.season)} | `{r.gender}` | `DATA/data/{r.image_path}` | {_md_escape(r.curation_notes)} |"
                )
        else:
            lines.append("_暂无已通过质检的素材。请先在画廊 UI 或通过 `python -m src.wiki.manager curate` 完成质检。_")

        lines.extend(
            [
                "",
                f"## 已废弃素材（`rejected`：{len(rejected)} 张）",
                "",
            ]
        )
        if rejected:
            lines.append("| ID | sha256 | 废弃原因 | 构图 | 备注 |")
            lines.append("|---|---|---|---|---|")
            for r in rejected:
                lines.append(
                    f"| `{r.id}` | `{r.sha256[:12]}` | `{r.reject_reason or 'unspecified'}` | `{r.shot_type}` | {_md_escape(r.curation_notes)} |"
                )
        else:
            lines.append("_无。_")

        lines.extend(
            [
                "",
                f"## 待审队列（`unreviewed`：{len(unreviewed)} 张）",
                "",
            ]
        )
        if unreviewed:
            preview_ids = ", ".join(f"`{r.id}`" for r in unreviewed[:12])
            suffix = f" 等共 {len(unreviewed)} 张" if len(unreviewed) > 12 else ""
            lines.append(f"- 下一批待审 ID：{preview_ids}{suffix}")
            lines.append(
                f"- 快速打开画廊质检：`http://127.0.0.1:8000/` 筛选 Brand=`{brand_name}` + Status=`unreviewed`"
            )
        else:
            lines.append("_全部已审毕。_")

        brand_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 2. Unreachable / skipped brands summary from probe_report.json
    if probe_report_path.exists():
        try:
            probe_entries = json.loads(probe_report_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            probe_entries = []
        skipped_probe = [e for e in probe_entries if e.get("status") != "accessible"]
        probe_lines = [
            "# 未采集 / 受阻品牌记录（Probe Archive）",
            "",
            f"> 自动同步自 `data/probe_report.json`（{synced_at}）。合规策略不绕过 WAF/登录墙；如需扩充这些品牌，请使用 `src.pipeline.import_local` 手动导入合规获取的本地图。",
            "",
            "| 品牌 | Slug | 探活状态 | 备注 |",
            "|---|---|---|---|",
        ]
        for entry in skipped_probe:
            notes = "; ".join(entry.get("notes", [])[:2])
            probe_lines.append(
                f"| {_md_escape(entry.get('name', ''))} | `{entry.get('slug', '')}` | `{entry.get('status', '')}` | {_md_escape(notes)} |"
            )
        if not skipped_probe:
            probe_lines.append("| - | - | - | 全部候选品牌均可达 |")
        (brands_dir / "_unreachable.md").write_text("\n".join(probe_lines) + "\n", encoding="utf-8")

    # 3. FitMVP-ready catalog: wiki/catalog/approved.md
    ready_sorted = sorted(
        ready_looks,
        key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0), r.brand_slug, r.id),
    )
    approved_lines = [
        "# FitMVP 可用素材总表（Approved & Featured Catalog）",
        "",
        f"> 自动同步时间：`{synced_at}` · 共 **{len(ready_sorted)}** 张可用（`featured`: {status_counts['featured']}，`approved`: {status_counts['approved']}）。",
        "> 下游 FitMVP 应**仅从此表或 SQLite 视图 `fitmvp_ready_looks` 选图**，禁止从未审或已弃池中抽图。",
        "",
    ]
    if ready_sorted:
        approved_lines.append(
            "| ID | sha256 | 状态 | 构图 | 评分 | 来源语境 | 视角 | 可见品类 | 颜色 | 品牌 | 季节 | 性别 | FitMVP 相对路径 | 质检备注 | 来源页 |"
        )
        approved_lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in ready_sorted:
            score_str = str(r.quality_score) if r.quality_score is not None else "-"
            approved_lines.append(
                f"| `{r.id}` | `{r.sha256[:12]}` | `{r.curation_status}` | `{r.shot_type}` | {score_str} | "
                f"`{r.source_context}` | `{r.view_angle}` | {_visible_cn(r)} | {_color_flag(r)} | "
                f"{_md_escape(r.brand)} | {_md_escape(r.season)} | `{r.gender}` | "
                f"`DATA/data/{r.image_path}` | {_md_escape(r.curation_notes)} | {r.source_page_url} |"
            )
    else:
        approved_lines.append(
            "_当前尚无已通过质检的素材。请通过本地画廊 (`http://127.0.0.1:8000/`) 或 LLM 视觉质检 (`python -m src.wiki.manager curate`) 审核 `unreviewed` 素材。_"
        )
    (catalog_dir / "approved.md").write_text("\n".join(approved_lines) + "\n", encoding="utf-8")

    # 4. Rejected ledger: wiki/catalog/rejected.md
    rejected_sorted = sorted(rejected_looks, key=lambda r: (r.reject_reason, r.brand_slug, r.id))
    rejected_lines = [
        "# 已废弃素材表（Rejected Ledger）",
        "",
        f"> 自动同步时间：`{synced_at}` · 共 **{len(rejected_sorted)}** 张软废弃（原图与 sha256 保留以便去重与防重复采集，不会推送给 FitMVP）。",
        "",
    ]
    if rejected_sorted:
        rejected_lines.append("| ID | sha256 | 品牌 | 季节 | 废弃原因 | 构图 | 备注 | 审核时间 |")
        rejected_lines.append("|---|---|---|---|---|---|---|---|")
        for r in rejected_sorted:
            rejected_lines.append(
                f"| `{r.id}` | `{r.sha256[:12]}` | {_md_escape(r.brand)} | {_md_escape(r.season)} | "
                f"`{r.reject_reason or 'unspecified'}` | `{r.shot_type}` | {_md_escape(r.curation_notes)} | `{r.curated_at or '-'}` |"
            )
    else:
        rejected_lines.append("_当前暂无已废弃素材。_")
    (catalog_dir / "rejected.md").write_text("\n".join(rejected_lines) + "\n", encoding="utf-8")

    # 5. Unreviewed queue: wiki/catalog/unreviewed_queue.md
    queue_by_brand: Dict[str, List[LookRecord]] = defaultdict(list)
    for r in unreviewed_looks:
        queue_by_brand[r.brand_slug].append(r)

    queue_lines = [
        "# 待质检素材队列（Unreviewed Queue）",
        "",
        f"> 自动同步时间：`{synced_at}` · 当前积压 **{len(unreviewed_looks)}** / {len(looks)} 张。",
        "> 质检标准见 [schema/curation.md](../schema/curation.md)。推荐使用画廊快捷键（`A` 通过 / `F` 精选 / `R` 废弃）或批量 LLM 视觉质检后执行 `curate --batch-json`。",
        "",
        "| 品牌 | Slug | 待审数 | 季节构成 | 示例待审 ID（前 5） |",
        "|---|---|---|---|---|",
    ]
    for slug, items in sorted(queue_by_brand.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        seasons_summary = ", ".join(f"{k}({v})" for k, v in Counter(r.season for r in items).most_common(4))
        sample_ids = ", ".join(f"`{r.id}`" for r in items[:5])
        queue_lines.append(
            f"| {_md_escape(items[0].brand)} | `{slug}` | {len(items)} | {_md_escape(seasons_summary)} | {sample_ids} |"
        )
    if not queue_by_brand:
        queue_lines.append("| - | - | 0 | - | 全部素材均已质检完毕 |")
    (catalog_dir / "unreviewed_queue.md").write_text("\n".join(queue_lines) + "\n", encoding="utf-8")

    # 5.5 Multi-domain catalogs (home, arch, concepts, persons)
    domain_summary = sync_domain_wiki(db_path=db_path, wiki_dir=wiki_dir)

    # 6. Master index: wiki/index.md
    reviewed_total = len(looks) - status_counts["unreviewed"]
    progress_pct = round((reviewed_total / len(looks)) * 100, 1) if looks else 0.0
    index_lines = [
        "# DATA LLM Wiki — 素材资产总索引",
        "",
        f"> 上游素材资产层与质检知识库（为下游 `FitMVP` 提供干净、稳定、零 ID 漂移的多域数据支持，兼作个人外置大脑与产品上游池）。",
        f"> 最近同步：`{synced_at}` · 快照版本：`{snapshot_at}`",
        "",
        "## 一、资产池概览（Dashboard）",
        "",
        "| 指标 | 数值 | 说明 |",
        "|---|---|---|",
        f"| 总素材数（穿搭 Looks） | **{len(looks)}** | 覆盖 **{len(by_brand)}** 个品牌 |",
        f"| FitMVP 穿搭可用池（`approved` + `featured`） | **{len(ready_looks)}** | 精选 `{status_counts['featured']}` + 可用 `{status_counts['approved']}`（对应 SQLite 视图 `fitmvp_ready_looks`） |",
        f"| 穿搭待质检（`unreviewed`） | **{status_counts['unreviewed']}** | 质检完成率 `{progress_pct}%` |",
        f"| 穿搭已软废弃（`rejected`） | **{status_counts['rejected']}** | 保留原图与 sha256 防重，隔离于 FitMVP 之外 |",
        f"| 历史归档（`archived`） | **{status_counts['archived']}** | 暂不推送给下游 |",
        f"| 单品图可用池（`items` · 可推荐单品） | **{domain_summary['items']['ready']}** / {domain_summary['items']['total']} | 精选 `{domain_summary['items']['featured']}` · 可用 `{domain_summary['items']['approved']}` · 待审 `{domain_summary['items']['unreviewed']}`（视图 `fitmvp_ready_items`） |",
        f"| 家居可用池（`home` · 可推荐实体） | **{domain_summary['home']['ready']}** / {domain_summary['home']['total']} | 精选 `{domain_summary['home']['featured']}` · 可用 `{domain_summary['home']['approved']}` · 待审 `{domain_summary['home']['unreviewed']}`（视图 `fitmvp_ready_home`） |",
        f"| 建筑可用池（`arch` · 可推荐实体） | **{domain_summary['arch']['ready']}** / {domain_summary['arch']['total']} | 精选 `{domain_summary['arch']['featured']}` · 可用 `{domain_summary['arch']['approved']}` · 待审 `{domain_summary['arch']['unreviewed']}`（视图 `fitmvp_ready_arch`） |",
        f"| 概念与哲学可用池（`concepts` · 书目整理） | **{domain_summary['concepts']['ready']}** / {domain_summary['concepts']['total']} | 审美枢纽 `{domain_summary['concepts_aesthetic_ready']}` + 思想概念 `{domain_summary['concepts_idea_ready']}`（不作独立推荐） |",
        f"| 人物意象锚点池（`persons` · 独立非推荐） | **{domain_summary['persons']['ready']}** / {domain_summary['persons']['total']} | 精选 `{domain_summary['persons']['featured']}` · 可用 `{domain_summary['persons']['approved']}`（`recommendable=false`，视图 `fitmvp_ready_persons_anchor_only`） |",
        "",
        "## 二、核心导航",
        "",
        "- **穿搭下游供数总表（FitMVP 入口）**：[catalog/approved.md](catalog/approved.md)",
        "- **单品图可用总表（`ITM-` 上游）**：[catalog/items_approved.md](catalog/items_approved.md)",
        "- **家居可用总表（`HOM-` 上游）**：[catalog/home_approved.md](catalog/home_approved.md)",
        "- **建筑可用总表（`ARC-` 上游）**：[catalog/arch_approved.md](catalog/arch_approved.md)",
        "- **概念与哲学书目总表（`AES-` / `IDEA-` 上游）**：[catalog/concepts_approved.md](catalog/concepts_approved.md)",
        "- **人物意象锚点总表（`PER-` 上游 · 不可独立推荐）**：[catalog/persons_anchor_approved.md](catalog/persons_anchor_approved.md)",
        "- **待质检队列**：[catalog/unreviewed_queue.md](catalog/unreviewed_queue.md) · 多域待审：[catalog/domain_unreviewed_queue.md](catalog/domain_unreviewed_queue.md)",
        "- **已废弃账本**：[catalog/rejected.md](catalog/rejected.md) · 多域已弃：[catalog/domain_rejected.md](catalog/domain_rejected.md)",
        "- **质检标准与枚举词表**：穿搭 [schema/curation.md](schema/curation.md) · 多域 [schema/domain-curation.md](schema/domain-curation.md)",
        "- **上游 ↔ FitMVP 对接契约**：[contracts/fitmvp-interface.md](contracts/fitmvp-interface.md)",
        "- **LLM 质检评估标准与 Badcase 台账**：[../eval/eval-log.md](../eval/eval-log.md)",
        "- **未采集 / 受阻品牌探活记录**：[brands/_unreachable.md](brands/_unreachable.md)",
        "- **海淘零售站可采性探测（FitMVP #36）**：[sources/retail-sites.md](sources/retail-sites.md)",
        "- **只追加操作日志**：[log.md](log.md)",
        "",
        "## 三、品牌档案与质检进度",
        "",
        "| 品牌 | 风格线（参考） | 总数 | 精选 | 可用 | 待审 | 已弃 | 档案页 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for brand_name, slug, total, feat, appr, unrev, rej, style_line in brand_rows:
        index_lines.append(
            f"| {_md_escape(brand_name)} | `{style_line}` | {total} | {feat} | {appr} | {unrev} | {rej} | [brands/{slug}.md](brands/{slug}.md) |"
        )

    index_lines.extend(
        [
            "",
            "## 四、构图类型分布（`shot_type`）",
            "",
            "| 构图类型 | 数量 |",
            "|---|---|",
        ]
    )
    for shot, cnt in shot_counts.most_common():
        index_lines.append(f"| `{shot}` | {cnt} |")

    (wiki_dir / "index.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8")

    return {
        "synced_at": synced_at,
        "total_looks": len(looks),
        "ready_looks": len(ready_looks),
        "unreviewed": status_counts["unreviewed"],
        "rejected": status_counts["rejected"],
        "brands": len(by_brand),
        "domains": domain_summary,
        "wiki_dir": str(wiki_dir),
    }


def parse_fitmvp_sources(sources_path: Path) -> List[Dict[str, str]]:
    """Parse FitMVP/looks_db/sources.md rows to read registered source IDs and sha256 prefixes."""
    if not sources_path.exists():
        return []
    rows: List[Dict[str, str]] = []
    for line in sources_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|") or stripped.startswith("|---") or "源 ID" in stripped:
            continue
        parts = [p.strip().strip("`") for p in stripped.strip("|").split("|")]
        if len(parts) < 7:
            continue
        rows.append(
            {
                "id": parts[0],
                "sha256": parts[1].lower(),
                "image_path": parts[2],
                "source": parts[3],
                "source_page_url": parts[4],
                "registered_at": parts[5],
                "status": parts[6],
            }
        )
    return rows


def lint_data_and_wiki(
    *,
    db_path: Path = DB_PATH,
    data_dir: Path = DATA_DIR,
    images_dir: Path = IMAGES_DIR,
    thumbs_dir: Path = THUMBS_DIR,
    ledger_path: Path = CURATION_LEDGER_PATH,
    fitmvp_sources_path: Optional[Path] = None,
    fitmvp_root_path: Optional[Path] = None,
    verify_sha256: bool = False,
    log_path: Optional[Path] = WIKI_LOG_PATH,
    wiki_dir: Optional[Path] = WIKI_DIR,
) -> Dict[str, Any]:
    """Run full integrity, hygiene, and optional FitMVP contract lint checks."""
    looks = load_all_looks(db_path)
    issues: List[Dict[str, str]] = []

    tracked_images: Set[Path] = set()
    tracked_thumbs: Set[Path] = set()
    by_id: Dict[str, LookRecord] = {}
    by_sha_prefix: Dict[str, LookRecord] = {}

    for r in looks:
        by_id[r.id] = r
        by_sha_prefix[r.sha256[:12]] = r

        img_file = (data_dir / r.image_path).resolve()
        thumb_file = (data_dir / r.thumb_path).resolve()
        tracked_images.add(img_file)
        tracked_thumbs.add(thumb_file)

        if not img_file.exists() or img_file.stat().st_size == 0:
            issues.append({"severity": "error", "code": "missing_image", "id": r.id, "detail": r.image_path})
        elif verify_sha256:
            actual_sha = hashlib.sha256(img_file.read_bytes()).hexdigest()
            if actual_sha != r.sha256:
                issues.append(
                    {
                        "severity": "error",
                        "code": "sha256_mismatch",
                        "id": r.id,
                        "detail": f"db={r.sha256[:12]} disk={actual_sha[:12]}",
                    }
                )

        if not thumb_file.exists() or thumb_file.stat().st_size == 0:
            issues.append({"severity": "error", "code": "missing_thumb", "id": r.id, "detail": r.thumb_path})

        if r.curation_status == "rejected" and not r.reject_reason:
            issues.append({"severity": "warning", "code": "rejected_without_reason", "id": r.id, "detail": "missing reject_reason"})

        if r.curation_status in READY_CURATION_STATUSES and r.shot_type in NON_OUTFIT_SHOT_TYPES:
            issues.append(
                {
                    "severity": "warning",
                    "code": "ready_non_outfit_shot",
                    "id": r.id,
                    "detail": f"status={r.curation_status} but shot_type={r.shot_type}",
                }
            )

        if r.curation_status in READY_CURATION_STATUSES:
            missing_v2 = [
                name
                for name, empty in (
                    ("source_context", r.source_context == "unknown"),
                    ("view_angle", r.view_angle == "unknown"),
                    ("visible_categories", not r.visible_categories),
                    ("color_cast", r.color_cast == "unknown"),
                    ("color_reliable", r.color_reliable is None),
                )
                if empty
            ]
            if missing_v2:
                issues.append(
                    {
                        "severity": "warning",
                        "code": "ready_missing_v2_fields",
                        "id": r.id,
                        "detail": "needs re-look backfill: " + ", ".join(missing_v2),
                    }
                )

    # Multi-domain integrity & ledger checks (home, arch, concepts, persons)
    domain_ledger_path = ledger_path.parent / "domain_curation_ledger.json"
    domain_lint = lint_domains(
        db_path=db_path,
        data_dir=data_dir,
        ledger_path=domain_ledger_path,
        verify_sha256=verify_sha256,
    )
    tracked_images.update(domain_lint["tracked_images"])
    tracked_thumbs.update(domain_lint["tracked_thumbs"])
    issues.extend(domain_lint["issues"])

    # Check orphan files on disk
    if images_dir.exists():
        for p in images_dir.rglob("*.jpg"):
            if p.resolve() not in tracked_images:
                issues.append({"severity": "warning", "code": "orphan_image", "id": p.stem, "detail": str(p.relative_to(data_dir))})
    if thumbs_dir.exists():
        for p in thumbs_dir.rglob("*.webp"):
            if p.resolve() not in tracked_thumbs:
                issues.append({"severity": "warning", "code": "orphan_thumb", "id": p.stem, "detail": str(p.relative_to(data_dir))})

    # Brand trait blocks: evidence & fluff checks
    if wiki_dir is not None and (wiki_dir / "brands").exists():
        looks_by_id = {r.id: r for r in looks}
        for brand_file in sorted((wiki_dir / "brands").glob("*.md")):
            if brand_file.name.startswith("_"):
                continue
            block = _extract_brand_traits_block(brand_file)
            if block:
                issues.extend(lint_brand_traits(brand_file.stem, block, looks_by_id))

    # Check ledger consistency
    ledger = load_curation_ledger(ledger_path)
    curated_in_db = {r.sha256 for r in looks if r.curation_status != "unreviewed" or r.shot_type != "unknown" or r.curation_notes}
    missing_in_ledger = curated_in_db - set(ledger.keys())
    if missing_in_ledger:
        issues.append(
            {
                "severity": "warning",
                "code": "ledger_out_of_sync",
                "id": "*",
                "detail": f"{len(missing_in_ledger)} curated DB records missing from curation_ledger.json",
            }
        )

    # Optional cross-project check with FitMVP sources.md
    fitmvp_checked = 0
    if fitmvp_sources_path is not None and fitmvp_sources_path.exists():
        f_rows = parse_fitmvp_sources(fitmvp_sources_path)
        fitmvp_checked = len(f_rows)
        for row in f_rows:
            sha12 = row["sha256"][:12]
            matched = by_sha_prefix.get(sha12)
            if matched is None:
                issues.append(
                    {
                        "severity": "error",
                        "code": "fitmvp_missing_sha256",
                        "id": row["id"],
                        "detail": f"sha256 {sha12} not found in DATA",
                    }
                )
            else:
                if matched.id != row["id"]:
                    issues.append(
                        {
                            "severity": "warning",
                            "code": "fitmvp_id_drift",
                            "id": row["id"],
                            "detail": f"FitMVP has {row['id']}, DATA has {matched.id} (sha256 {sha12})",
                        }
                    )
                if matched.curation_status == "rejected":
                    issues.append(
                        {
                            "severity": "warning",
                            "code": "fitmvp_uses_rejected",
                            "id": matched.id,
                            "detail": f"DATA marked rejected ({matched.reject_reason}); FitMVP status={row['status']}",
                        }
                    )

    # Optional read-only cross-repo check against FitMVP card frontmatter (源ID / sha256)
    fitmvp_cards_checked = 0
    fitmvp_id_map: Dict[str, str] = {}
    if fitmvp_root_path is not None and fitmvp_root_path.exists():
        fm_report = lint_fitmvp_frontmatter(fitmvp_root_path, db_path=db_path)
        fitmvp_cards_checked = fm_report["cards_checked"]
        fitmvp_id_map = fm_report["id_map"]
        issues.extend(fm_report["issues"])

    errors = [i for i in issues if i["severity"] == "error"]
    warnings = [i for i in issues if i["severity"] == "warning"]
    unreviewed_cnt = sum(1 for r in looks if r.curation_status == "unreviewed")
    ready_cnt = sum(1 for r in looks if r.curation_status in READY_CURATION_STATUSES)

    report = {
        "checked_at": _utc_now_str(),
        "total_looks": len(looks),
        "ready_looks": ready_cnt,
        "unreviewed_looks": unreviewed_cnt,
        "domain_counts": domain_lint["counts"],
        "fitmvp_sources_checked": fitmvp_checked,
        "fitmvp_cards_checked": fitmvp_cards_checked,
        "fitmvp_id_map": fitmvp_id_map,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "issues": issues,
    }

    if log_path is not None:
        details = [
            f"总计 {len(looks)} 张（可用 {ready_cnt} · 待审 {unreviewed_cnt}），错误 {len(errors)} 项，警告 {len(warnings)} 项"
        ]
        for iss in issues[:15]:
            details.append(f"[{iss['severity']}] `{iss['code']}` `{iss['id']}`: {iss['detail']}")
        append_wiki_log("lint", f"发现 {len(issues)} 项（err={len(errors)}, warn={len(warnings)}）", details, log_path=log_path)

    return report


def export_for_fitmvp(
    *,
    db_path: Path = DB_PATH,
    brands: Optional[List[str]] = None,
    styles: Optional[List[str]] = None,
    seasons: Optional[List[str]] = None,
    genders: Optional[List[str]] = None,
    shot_types: Optional[List[str]] = None,
    featured_only: bool = False,
    limit: int = 20,
    seed: Optional[int] = None,
    exclude_sha256: Optional[Sequence[str]] = None,
    fitmvp_sources_path: Optional[Path] = None,
    mark_exported: bool = False,
    source_contexts: Optional[Sequence[str]] = None,
    view_angles: Optional[Sequence[str]] = None,
    require_visible: Optional[Sequence[str]] = None,
    color_reliable_only: bool = False,
    ledger_path: Path = CURATION_LEDGER_PATH,
    json_path: Optional[Path] = JSON_SNAPSHOT_PATH,
    log_path: Optional[Path] = WIKI_LOG_PATH,
) -> List[LookRecord]:
    """Select a clean, brand-balanced batch of approved/featured looks ready for FitMVP."""
    looks = load_all_looks(db_path)
    allowed_statuses = {"featured"} if featured_only else set(READY_CURATION_STATUSES)

    excluded_prefixes: Set[str] = {s.strip().lower()[:12] for s in (exclude_sha256 or []) if s.strip()}
    if fitmvp_sources_path is not None and fitmvp_sources_path.exists():
        for row in parse_fitmvp_sources(fitmvp_sources_path):
            if row["sha256"]:
                excluded_prefixes.add(row["sha256"][:12])

    brand_set = {b.strip().lower() for b in (brands or []) if b.strip()}
    style_set = {s.strip().lower() for s in (styles or []) if s.strip()}
    season_set = {s.strip().lower() for s in (seasons or []) if s.strip()}
    gender_set = {g.strip().lower() for g in (genders or []) if g.strip()}
    shot_set = {s.strip().lower() for s in (shot_types or []) if s.strip()}
    context_set = {s.strip().lower() for s in (source_contexts or []) if s.strip()}
    angle_set = {s.strip().lower() for s in (view_angles or []) if s.strip()}
    visible_required = {s.strip().lower() for s in (require_visible or []) if s.strip()}

    pool: List[LookRecord] = []
    for r in looks:
        if r.curation_status not in allowed_statuses:
            continue
        if r.sha256[:12] in excluded_prefixes:
            continue
        if brand_set and r.brand.lower() not in brand_set and r.brand_slug.lower() not in brand_set:
            continue
        if style_set and not (style_set & {s.lower() for s in r.styles}):
            continue
        if season_set and r.season.lower() not in season_set:
            continue
        if gender_set and r.gender.lower() not in gender_set:
            continue
        if shot_set and r.shot_type.lower() not in shot_set:
            continue
        if context_set and r.source_context not in context_set:
            continue
        if angle_set and r.view_angle not in angle_set:
            continue
        if visible_required and not visible_required.issubset(set(r.visible_categories)):
            continue
        if color_reliable_only and r.color_reliable is not True:
            continue
        pool.append(r)

    # Round-robin across brands for balanced selection, prioritizing featured & higher quality scores
    by_brand: Dict[str, List[LookRecord]] = defaultdict(list)
    rng = random.Random(seed)
    for r in pool:
        by_brand[r.brand_slug].append(r)

    for items in by_brand.values():
        if seed is not None:
            rng.shuffle(items)
        items.sort(key=lambda r: (0 if r.curation_status == "featured" else 1, -(r.quality_score or 0)))

    brand_keys = sorted(by_brand.keys())
    if seed is not None:
        rng.shuffle(brand_keys)

    selected: List[LookRecord] = []
    idx = 0
    while len(selected) < limit:
        added_this_round = False
        for bk in brand_keys:
            items = by_brand[bk]
            if idx < len(items):
                selected.append(items[idx])
                added_this_round = True
                if len(selected) >= limit:
                    break
        if not added_this_round:
            break
        idx += 1

    if mark_exported and selected:
        tag = f"supplied:{_today_str()}"
        for r in selected:
            update_look_curation(
                r.id,
                downstream_refs={"fitmvp": tag},
                db_path=db_path,
                ledger_path=ledger_path,
                json_path=None,
            )
        if json_path is not None:
            export_json_snapshot(db_path, json_path)
        if log_path is not None:
            append_wiki_log(
                "export-fitmvp",
                f"{len(selected)} 张素材（{', '.join(r.id for r in selected[:5])}{'...' if len(selected) > 5 else ''}）",
                [f"brands={brands or 'all'}, styles={styles or 'all'}, featured_only={featured_only}"],
                log_path=log_path,
            )

    return selected


def format_fitmvp_sources_rows(records: Sequence[LookRecord]) -> str:
    """Format selected DATA records as exact FitMVP/looks_db/sources.md Markdown rows."""
    today = _today_str()
    lines: List[str] = []
    for r in records:
        note_parts = []
        if r.curation_status == "featured":
            note_parts.append("DATA精选")
        if r.shot_type != "unknown":
            note_parts.append(r.shot_type)
        if r.view_angle not in ("unknown", "front"):
            note_parts.append(f"视角{r.view_angle}")
        if r.visible_categories:
            note_parts.append("可见:" + _visible_cn(r))
        if r.color_reliable is False:
            note_parts.append(f"颜色不可信({r.color_cast})")
        if r.curation_notes:
            note_parts.append(r.curation_notes)
        note = _md_escape(" · ".join(note_parts))
        lines.append(
            f"| {r.id} | {r.sha256[:12]} | DATA/data/{r.image_path} | "
            f"{_md_escape(r.brand)} · {_md_escape(r.season)} | {r.source_page_url} | "
            f"{today} | pending | - | - | {note} |"
        )
    return "\n".join(lines)


def _cmd_sync(args: argparse.Namespace) -> None:
    res = sync_wiki()
    if args.log:
        append_wiki_log("sync", f"刷新 Wiki（共 {res['total_looks']} 张，可用 {res['ready_looks']} 张）")
    print(json.dumps(res, ensure_ascii=False, indent=2))


def _cmd_curate(args: argparse.Namespace) -> None:
    updated_records: List[LookRecord] = []

    if args.batch_json:
        batch_data = json.loads(Path(args.batch_json).read_text(encoding="utf-8"))
        if not isinstance(batch_data, list):
            raise SystemExit("batch-json must contain a JSON array of curation objects")
        if not args.no_strict_eval:
            eval_failures = []
            for entry in batch_data:
                chk = validate_triage_item(entry, db_path=DB_PATH)
                if not chk["passed"]:
                    eval_failures.append(chk)
            if eval_failures:
                print(
                    json.dumps(
                        {
                            "error": "batch_eval_gate_failed",
                            "failed_count": len(eval_failures),
                            "failures": eval_failures,
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                raise SystemExit(2)
        for entry in batch_data:
            target_id = entry.get("id")
            if not target_id and entry.get("sha256"):
                matches = find_looks_by_sha256(entry["sha256"])
                if len(matches) == 1:
                    target_id = matches[0].id
            if not target_id:
                continue
            rec = update_look_curation(
                target_id,
                curation_status=entry.get("curation_status") or entry.get("status"),
                shot_type=entry.get("shot_type"),
                reject_reason=entry.get("reject_reason"),
                quality_score=entry.get("quality_score"),
                curation_notes=entry.get("curation_notes") if "curation_notes" in entry else entry.get("notes"),
                curated_by=entry.get("curated_by") or args.by,
                source_context=entry.get("source_context"),
                view_angle=entry.get("view_angle"),
                visible_categories=entry.get("visible_categories"),
                color_reliable=entry.get("color_reliable"),
                color_cast=entry.get("color_cast"),
                json_path=None,
            )
            if rec is not None:
                updated_records.append(rec)
        export_json_snapshot(DB_PATH, JSON_SNAPSHOT_PATH)
    else:
        targets: List[str] = list(args.ids or [])
        if args.sha256:
            for prefix in args.sha256:
                for m in find_looks_by_sha256(prefix):
                    if m.id not in targets:
                        targets.append(m.id)
        if not targets:
            raise SystemExit("Provide --ids, --sha256, or --batch-json")
        for look_id in targets:
            rec = update_look_curation(
                look_id,
                curation_status=args.status,
                shot_type=args.shot_type,
                reject_reason=args.reject_reason,
                quality_score=args.score,
                curation_notes=args.notes,
                curated_by=args.by,
                source_context=args.source_context,
                view_angle=args.view_angle,
                visible_categories=args.visible,
                color_reliable=None if args.color_reliable is None else args.color_reliable == "true",
                color_cast=args.color_cast,
                json_path=None,
            )
            if rec is not None:
                updated_records.append(rec)
        export_json_snapshot(DB_PATH, JSON_SNAPSHOT_PATH)

    if updated_records:
        summary_counts = Counter(r.curation_status for r in updated_records)
        summary_str = ", ".join(f"{k}={v}" for k, v in summary_counts.items())
        append_wiki_log(
            "curate",
            f"{len(updated_records)} 张（{summary_str}）",
            [
                f"by={args.by}",
                "ids=" + ", ".join(r.id for r in updated_records[:12]) + ("..." if len(updated_records) > 12 else ""),
            ],
        )
        if not args.no_sync:
            sync_wiki()

    print(
        json.dumps(
            {
                "updated": len(updated_records),
                "ids": [r.id for r in updated_records],
                "statuses": dict(Counter(r.curation_status for r in updated_records)),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def _cmd_lint(args: argparse.Namespace) -> None:
    fitmvp_path = Path(args.fitmvp_sources) if args.fitmvp_sources else None
    fitmvp_root = Path(args.fitmvp_root) if args.fitmvp_root else None
    report = lint_data_and_wiki(
        fitmvp_sources_path=fitmvp_path,
        fitmvp_root_path=fitmvp_root,
        verify_sha256=args.verify_sha256,
        log_path=None if args.no_log else WIKI_LOG_PATH,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


def _cmd_export_fitmvp(args: argparse.Namespace) -> None:
    fitmvp_path = Path(args.fitmvp_sources) if args.fitmvp_sources else None
    records = export_for_fitmvp(
        brands=args.brands,
        styles=args.styles,
        seasons=args.seasons,
        genders=args.genders,
        shot_types=args.shot_types,
        featured_only=args.featured_only,
        limit=args.limit,
        seed=args.seed,
        exclude_sha256=args.exclude_sha256,
        fitmvp_sources_path=fitmvp_path,
        mark_exported=args.mark_exported,
        source_contexts=args.source_contexts,
        view_angles=args.view_angles,
        require_visible=args.require_visible,
        color_reliable_only=args.color_reliable_only,
    )
    if args.format == "sources-md":
        print(format_fitmvp_sources_rows(records))
    elif args.format == "json":
        print(json.dumps([r.model_dump() for r in records], ensure_ascii=False, indent=2))
    else:
        for r in records:
            print(
                f"{r.id:28s} | {r.sha256[:12]} | {r.curation_status:8s} | {r.shot_type:14s} | "
                f"{r.source_context:12s} | {r.view_angle:13s} | {_visible_cn(r)} | {_color_flag(r)} | "
                f"{r.brand} ({r.season}) | DATA/data/{r.image_path}"
            )


def _cmd_resolve(args: argparse.Namespace) -> None:
    matches = find_looks_by_sha256(args.sha256)
    if not matches:
        rec = get_look_by_id(args.sha256)
        if rec:
            matches = [rec]
    if matches:
        print(json.dumps([m.model_dump() for m in matches], ensure_ascii=False, indent=2))
        return
    dom_matches = find_domain_records_by_sha256(args.sha256)
    if not dom_matches:
        for dom in DOMAIN_NAMES:
            drec = get_domain_record_by_id(dom, args.sha256)
            if drec is not None:
                dom_matches.append((dom, drec))
    print(
        json.dumps(
            [{"domain": dom, **rec.model_dump()} for dom, rec in dom_matches],
            ensure_ascii=False,
            indent=2,
        )
    )


def _cmd_domain_curate(args: argparse.Namespace) -> None:
    domain = args.domain
    updated = []
    if args.batch_json:
        batch_data = json.loads(Path(args.batch_json).read_text(encoding="utf-8"))
        if not isinstance(batch_data, list):
            raise SystemExit("batch-json must contain a JSON array")
        if not args.no_strict_eval:
            failures = []
            for entry in batch_data:
                chk = validate_domain_curation_item(domain, entry, db_path=DB_PATH)
                if not chk["passed"]:
                    failures.append(chk)
            if failures:
                print(
                    json.dumps(
                        {"error": "domain_eval_gate_failed", "domain": domain, "failures": failures},
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                raise SystemExit(2)
        for entry in batch_data:
            rec = update_domain_curation(
                domain,
                entry["id"],
                curation_status=entry.get("curation_status") or entry.get("status"),
                shot_type=entry.get("shot_type"),
                color_cast=entry.get("color_cast"),
                color_reliable=entry.get("color_reliable"),
                fact_verified=entry.get("fact_verified"),
                reject_reason=entry.get("reject_reason"),
                quality_score=entry.get("quality_score"),
                curation_notes=entry.get("curation_notes") if "curation_notes" in entry else entry.get("notes"),
                curated_by=entry.get("curated_by") or args.by,
                export_snapshots=False,
            )
            if rec is not None:
                updated.append(rec)
        export_domain_snapshots(DB_PATH)
    else:
        if not args.ids:
            raise SystemExit("Provide --ids or --batch-json")
        for rid in args.ids:
            payload = {
                "id": rid,
                "curation_status": args.status,
                "shot_type": args.shot_type,
                "color_cast": args.color_cast,
                "color_reliable": None if args.color_reliable is None else args.color_reliable == "true",
                "fact_verified": True if args.fact_verified else None,
                "reject_reason": args.reject_reason,
                "quality_score": args.score,
                "curation_notes": args.notes or "",
            }
            if not args.no_strict_eval and args.status:
                chk = validate_domain_curation_item(domain, payload, db_path=DB_PATH)
                if not chk["passed"]:
                    print(json.dumps(chk, ensure_ascii=False, indent=2))
                    raise SystemExit(2)
            rec = update_domain_curation(
                domain,
                rid,
                curation_status=args.status,
                shot_type=args.shot_type,
                color_cast=args.color_cast,
                color_reliable=payload["color_reliable"],
                fact_verified=payload["fact_verified"],
                reject_reason=args.reject_reason,
                quality_score=args.score,
                curation_notes=args.notes,
                curated_by=args.by,
                export_snapshots=False,
            )
            if rec is not None:
                updated.append(rec)
        export_domain_snapshots(DB_PATH)

    if updated:
        counts = Counter(r.curation_status for r in updated)
        append_wiki_log(
            f"domain-curate:{domain}",
            f"{len(updated)} 条（{', '.join(f'{k}={v}' for k, v in counts.items())}）",
            [f"by={args.by}", "ids=" + ", ".join(r.id for r in updated[:12])],
        )
        if not args.no_sync:
            sync_wiki()

    print(json.dumps({"domain": domain, "updated": len(updated), "ids": [r.id for r in updated]}, ensure_ascii=False, indent=2))


def _cmd_domain_export(args: argparse.Namespace) -> None:
    records = export_domain_for_fitmvp(
        args.domain,
        concept_kind=args.concept_kind,
        featured_only=args.featured_only,
        limit=args.limit,
        mark_exported=args.mark_exported,
    )
    concepts = load_all_concepts(DB_PATH) if args.domain in ("home", "arch") else []
    if args.format == "json":
        payload = []
        for r in records:
            d = r.model_dump()
            if args.domain in ("home", "arch"):
                d["concept_candidates"] = resolve_tags_to_concepts(getattr(r, "tags", []), concepts)
            payload.append(d)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for r in records:
            label = getattr(r, "name", None) or getattr(r, "product_name", None) or getattr(r, "title", "")
            rec_flag = "可推荐" if getattr(r, "recommendable", False) else "非推荐"
            extra = ""
            if args.domain in ("home", "arch"):
                cands = resolve_tags_to_concepts(getattr(r, "tags", []), concepts)
                extra = f" | concepts={','.join(cands) or '-'}"
            print(f"{r.id:30s} | {r.sha256[:12]} | {r.curation_status:8s} | {rec_flag} | {label}{extra}")


def _cmd_eval_check(args: argparse.Namespace) -> None:
    report = evaluate_case_file(Path(args.case_path), db_path=DB_PATH)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


def _cmd_eval_suite(args: argparse.Namespace) -> None:
    cases_dir = Path(args.cases_dir) if args.cases_dir else EVAL_CASES_DIR
    report = run_eval_suite(cases_dir, db_path=DB_PATH)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["all_passed"]:
        raise SystemExit(1)


def _cmd_badcase(args: argparse.Namespace) -> None:
    case_payload = None
    if args.save_case_json:
        case_payload = json.loads(Path(args.save_case_json).read_text(encoding="utf-8"))
    res = append_badcase(
        stage=args.stage,
        sample=args.sample,
        raw_output=args.raw_output,
        failed_reason=args.failed_reason,
        fix_action=args.fix_action,
        after_effect=args.after_effect,
        badcase_id=args.id,
        eval_log_path=EVAL_LOG_PATH,
        case_json=case_payload,
        cases_dir=EVAL_CASES_DIR,
    )
    append_wiki_log(
        "badcase",
        f"{res['badcase_id']} | {args.stage} | {args.sample}",
        [f"原因：{args.failed_reason}", f"修改：{args.fix_action}"],
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


def _cmd_link_fitmvp(args: argparse.Namespace) -> None:
    if args.from_fitmvp_root:
        res = sync_links_from_fitmvp_root(Path(args.from_fitmvp_root), db_path=DB_PATH)
        if res["linked_count"] > 0:
            append_wiki_log(
                "link-fitmvp",
                f"从 FitMVP frontmatter 同步 {res['linked_count']} 条编号映射",
                [f"fitmvp_root={args.from_fitmvp_root}"],
            )
            if not args.no_sync:
                sync_wiki()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return

    linked: List[Dict[str, str]] = []
    if args.batch_json:
        items = json.loads(Path(args.batch_json).read_text(encoding="utf-8"))
        if not isinstance(items, list):
            raise SystemExit("batch-json must contain a JSON array of {domain, id, fitmvp_id}")
        for entry in items:
            dom = str(entry["domain"]).strip()
            rid = str(entry["id"]).strip()
            fid = str(entry["fitmvp_id"]).strip()
            rec = link_fitmvp_id(dom, rid, fid, db_path=DB_PATH, export_snapshots=False, looks_json_path=None)
            if rec is not None:
                linked.append({"domain": dom, "data_id": rid, "fitmvp_id": fid})
        export_json_snapshot(DB_PATH, JSON_SNAPSHOT_PATH)
        export_domain_snapshots(DB_PATH)
    else:
        if not (args.domain and args.id and args.fitmvp_id):
            raise SystemExit("Provide --from-fitmvp-root, --batch-json, or (--domain, --id, --fitmvp-id)")
        rec = link_fitmvp_id(args.domain, args.id, args.fitmvp_id, db_path=DB_PATH)
        if rec is None:
            raise SystemExit(f"Record not found: {args.domain}:{args.id}")
        linked.append({"domain": args.domain, "data_id": args.id, "fitmvp_id": args.fitmvp_id})

    if linked:
        append_wiki_log(
            "link-fitmvp",
            f"写入 {len(linked)} 条 DATA ↔ FitMVP 编号映射",
            [f"{x['data_id']} -> {x['fitmvp_id']}" for x in linked[:12]],
        )
        if not args.no_sync:
            sync_wiki()
    print(json.dumps({"linked_count": len(linked), "linked": linked}, ensure_ascii=False, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="DATA LLM Wiki Manager & FitMVP Data Supply CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_sync = sub.add_parser("sync", help="Regenerate wiki/ Markdown pages from snapshot.db")
    p_sync.add_argument("--log", action="store_true", help="Append sync record to wiki/log.md")
    p_sync.set_defaults(func=_cmd_sync)

    p_curate = sub.add_parser("curate", help="Update curation/triage status for one or many looks")
    p_curate.add_argument("--ids", nargs="*", help="Look IDs to update")
    p_curate.add_argument("--sha256", nargs="*", help="sha256 prefixes to update")
    p_curate.add_argument("--batch-json", help="Path to JSON array of batch curation updates")
    p_curate.add_argument("--status", choices=list(CURATION_STATUSES), help="Target curation_status")
    p_curate.add_argument("--shot-type", choices=list(SHOT_TYPES), help="Shot framing type")
    p_curate.add_argument("--reject-reason", help="Reason code when rejecting")
    p_curate.add_argument("--score", type=int, choices=[1, 2, 3, 4, 5], help="Optional quality score (1-5)")
    p_curate.add_argument("--notes", help="Concise visual/factual curation notes")
    p_curate.add_argument("--source-context", choices=list(SOURCE_CONTEXTS), help="Image provenance context (runway / lookbook / campaign / pdp_on_model)")
    p_curate.add_argument("--view-angle", choices=list(VIEW_ANGLES), help="Body orientation to camera")
    p_curate.add_argument("--visible", nargs="*", choices=list(VISIBLE_CATEGORIES), help="Garment categories visibly present")
    p_curate.add_argument("--color-cast", choices=list(COLOR_CASTS), help="Overall colour cast of the photo")
    p_curate.add_argument("--color-reliable", choices=["true", "false"], help="Whether garment colours can be trusted for 色系 matching")
    p_curate.add_argument("--by", default="cli", help="Curator identifier (e.g. human_ui, llm_triage, cli)")
    p_curate.add_argument("--no-strict-eval", action="store_true", help="Bypass strict eval gate for --batch-json")
    p_curate.add_argument("--no-sync", action="store_true", help="Skip automatic wiki/ sync after curating")
    p_curate.set_defaults(func=_cmd_curate)

    p_lint = sub.add_parser("lint", help="Check DB, images, thumbs, ledger, and optional FitMVP sources/cards")
    p_lint.add_argument("--verify-sha256", action="store_true", help="Re-hash every JPEG on disk to verify sha256")
    p_lint.add_argument("--fitmvp-sources", help="Path to FitMVP/looks_db/sources.md for cross-repo check")
    p_lint.add_argument("--fitmvp-root", help="Path to FitMVP root directory for read-only card frontmatter (源ID/sha256) verification")
    p_lint.add_argument("--no-log", action="store_true", help="Do not append lint result to wiki/log.md")
    p_lint.set_defaults(func=_cmd_lint)

    p_link = sub.add_parser("link-fitmvp", help="Write assigned FitMVP card IDs (HOM-/ARC-/AES-/IDEA-/PER-/Look) into DATA downstream_refs")
    p_link.add_argument("--domain", choices=["looks", *DOMAIN_NAMES], help="Asset domain")
    p_link.add_argument("--id", help="DATA asset ID (e.g. home-artek-001)")
    p_link.add_argument("--fitmvp-id", help="Assigned FitMVP card ID (e.g. HOM-001)")
    p_link.add_argument("--batch-json", help="Path to JSON array of {domain, id, fitmvp_id}")
    p_link.add_argument("--from-fitmvp-root", help="Read-only scan FitMVP card frontmatter (源ID/sha256) and sync all verified IDs")
    p_link.add_argument("--no-sync", action="store_true", help="Skip automatic wiki/ sync")
    p_link.set_defaults(func=_cmd_link_fitmvp)

    p_export = sub.add_parser("export-fitmvp", help="Select FitMVP-ready curated looks (approved/featured)")
    p_export.add_argument("--brands", nargs="*", help="Brand names or slugs")
    p_export.add_argument("--styles", nargs="*", help="Style filters")
    p_export.add_argument("--seasons", nargs="*", help="Season filters")
    p_export.add_argument("--genders", nargs="*", help="Gender filters")
    p_export.add_argument("--shot-types", nargs="*", help="Shot type filters (e.g. full_body three_quarter)")
    p_export.add_argument("--source-contexts", nargs="*", choices=list(SOURCE_CONTEXTS), help="source_context filters (e.g. pdp_on_model)")
    p_export.add_argument("--view-angles", nargs="*", choices=list(VIEW_ANGLES), help="view_angle filters (e.g. front three_quarter)")
    p_export.add_argument("--require-visible", nargs="*", choices=list(VISIBLE_CATEGORIES), help="Only looks where ALL these categories are visible")
    p_export.add_argument("--color-reliable-only", action="store_true", help="Only looks with color_reliable=true")
    p_export.add_argument("--featured-only", action="store_true", help="Only select featured looks")
    p_export.add_argument("--limit", type=int, default=20, help="Max looks to select (brand-balanced)")
    p_export.add_argument("--seed", type=int, default=None, help="Random seed for deterministic sampling")
    p_export.add_argument("--exclude-sha256", nargs="*", help="sha256 prefixes to skip")
    p_export.add_argument("--fitmvp-sources", help="Path to FitMVP/looks_db/sources.md to auto-skip already registered sha256")
    p_export.add_argument("--mark-exported", action="store_true", help="Tag selected looks with downstream_refs.fitmvp")
    p_export.add_argument("--format", choices=["sources-md", "json", "table"], default="sources-md")
    p_export.set_defaults(func=_cmd_export_fitmvp)

    p_res = sub.add_parser("resolve", help="Resolve a look or multi-domain asset by sha256 prefix or ID")
    p_res.add_argument("sha256", help="Full or prefix sha256 (e.g. 12 chars) or Asset ID")
    p_res.set_defaults(func=_cmd_resolve)

    p_dcur = sub.add_parser("domain-curate", help="Curate home, arch, concepts, or persons with quality gate")
    p_dcur.add_argument("--domain", required=True, choices=list(DOMAIN_NAMES))
    p_dcur.add_argument("--ids", nargs="*", help="Asset IDs to update")
    p_dcur.add_argument("--batch-json", help="Path to JSON array of domain curation updates")
    p_dcur.add_argument("--status", choices=list(CURATION_STATUSES))
    p_dcur.add_argument("--shot-type", help="Shot type for home/arch")
    p_dcur.add_argument("--color-cast", choices=list(COLOR_CASTS))
    p_dcur.add_argument("--color-reliable", choices=["true", "false"])
    p_dcur.add_argument("--fact-verified", action="store_true")
    p_dcur.add_argument("--reject-reason", help="Reject reason code")
    p_dcur.add_argument("--score", type=int, choices=[1, 2, 3, 4, 5])
    p_dcur.add_argument("--notes", help="Objective curation note (no fluff words)")
    p_dcur.add_argument("--by", default="cli")
    p_dcur.add_argument("--no-strict-eval", action="store_true")
    p_dcur.add_argument("--no-sync", action="store_true")
    p_dcur.set_defaults(func=_cmd_domain_curate)

    p_dexp = sub.add_parser("domain-export", help="Export ready home/arch/concepts/persons assets for FitMVP")
    p_dexp.add_argument("--domain", required=True, choices=list(DOMAIN_NAMES))
    p_dexp.add_argument("--concept-kind", choices=list(CONCEPT_KINDS), default=None)
    p_dexp.add_argument("--featured-only", action="store_true")
    p_dexp.add_argument("--limit", type=int, default=30)
    p_dexp.add_argument("--mark-exported", action="store_true")
    p_dexp.add_argument("--format", choices=["json", "table"], default="json")
    p_dexp.set_defaults(func=_cmd_domain_export)

    p_ec = sub.add_parser("eval-check", help="Validate a triage batch JSON or eval case JSON against DATA rules")
    p_ec.add_argument("case_path", help="Path to JSON file to validate")
    p_ec.set_defaults(func=_cmd_eval_check)

    p_es = sub.add_parser("eval-suite", help="Run all eval cases under eval/cases/")
    p_es.add_argument("--cases-dir", default=None, help="Optional directory containing eval JSON cases")
    p_es.set_defaults(func=_cmd_eval_suite)

    p_bc = sub.add_parser("badcase", help="Append a BC-DATA-NNN record to eval/eval-log.md")
    p_bc.add_argument("--stage", required=True, help="Stage (e.g. 质检 / 构图 / 备注 / 供数)")
    p_bc.add_argument("--sample", required=True, help="Sample Look ID and sha256")
    p_bc.add_argument("--raw-output", required=True, help="Original problematic LLM output")
    p_bc.add_argument("--failed-reason", required=True, help="Dimension=false and concrete reason")
    p_bc.add_argument("--fix-action", required=True, help="Rule/Prompt/Script change taken")
    p_bc.add_argument("--after-effect", default="待复测", help="Result after re-running")
    p_bc.add_argument("--id", default=None, help="Optional explicit BC-DATA-NNN id")
    p_bc.add_argument("--save-case-json", default=None, help="Optional JSON file to snapshot into eval/cases/")
    p_bc.set_defaults(func=_cmd_badcase)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
