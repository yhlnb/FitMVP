from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from src.config import (
    BANNED_FLUFF_WORDS,
    COLOR_CASTS,
    CURATION_SCHEMA_VERSION,
    CURATION_STATUSES,
    DB_PATH,
    EVAL_CASES_DIR,
    EVAL_LOG_PATH,
    READY_CURATION_STATUSES,
    REJECT_REASONS,
    SHOT_TYPES,
    SOURCE_CONTEXTS,
    UNRELIABLE_COLOR_CASTS,
    VIEW_ANGLES,
    VISIBLE_CATEGORIES,
)
from src.db import find_looks_by_sha256, get_look_by_id, load_all_looks


NON_OUTFIT_SHOT_TYPES = {"closeup_detail", "flatlay_product", "editorial_mood", "collage"}
FULL_BODY_CONTRADICTION_HINTS = ("鞋出框", "鞋子出框", "脚出框", "缺鞋", "半身图", "仅半身", "切到膝")


def validate_triage_item(
    item: Dict[str, Any],
    *,
    db_path: Path = DB_PATH,
    allow_placeholder_id: bool = False,
    curation_schema: int = CURATION_SCHEMA_VERSION,
) -> Dict[str, Any]:
    """Validate a single LLM curation/triage item against DATA's hard rules & optional expected ground truth.

    curation_schema=1 only skips the v2 *required-for-ready* checks (legacy samples
    authored before the v2 fields existed); v2 values that are present are always validated.
    """
    errors: List[Dict[str, str]] = []

    raw_id = str(item.get("id") or "").strip()
    raw_sha = str(item.get("sha256") or "").strip().lower()
    status = str(item.get("curation_status") or item.get("status") or "").strip()
    shot_type = str(item.get("shot_type") or "unknown").strip()
    reject_reason = str(item.get("reject_reason") or "").strip()
    score = item.get("quality_score")
    notes = str(item.get("curation_notes") if "curation_notes" in item else item.get("notes", "") or "").strip()
    source_context = str(item.get("source_context") or "unknown").strip()
    view_angle = str(item.get("view_angle") or "unknown").strip()
    raw_visible = item.get("visible_categories")
    if raw_visible is None:
        visible: List[str] = []
    elif isinstance(raw_visible, str):
        visible = [v for v in re.split(r"[,\s]+", raw_visible.strip()) if v]
    else:
        visible = [str(v).strip() for v in raw_visible if str(v).strip()]
    color_cast = str(item.get("color_cast") or "unknown").strip()
    color_reliable = item.get("color_reliable")

    # 1. Provenance check: ID & sha256 exist and match in snapshot.db
    resolved_id = raw_id
    if allow_placeholder_id and raw_id == "__ANY_REAL_ID__":
        all_looks = load_all_looks(db_path)
        if all_looks:
            resolved_id = all_looks[0].id
    rec = get_look_by_id(resolved_id, db_path) if resolved_id else None
    if rec is None and raw_sha:
        matches = find_looks_by_sha256(raw_sha, db_path)
        if len(matches) == 1:
            rec = matches[0]
            resolved_id = rec.id
    if rec is None:
        errors.append(
            {
                "dimension": "供数契约与溯源合规",
                "code": "unknown_look_id",
                "detail": f"id='{raw_id}' sha256='{raw_sha}' 不存在于 snapshot.db",
            }
        )
    elif raw_sha and not rec.sha256.startswith(raw_sha):
        errors.append(
            {
                "dimension": "供数契约与溯源合规",
                "code": "sha256_id_mismatch",
                "detail": f"id='{rec.id}' 实际 sha256={rec.sha256[:12]}，与传入 {raw_sha} 不一致",
            }
        )

    # 2. Controlled vocabularies
    if status not in CURATION_STATUSES:
        errors.append(
            {
                "dimension": "构图与标签一致度",
                "code": "invalid_curation_status",
                "detail": f"非法 curation_status='{status}'（允许：{', '.join(CURATION_STATUSES)}）",
            }
        )
    if shot_type not in SHOT_TYPES:
        errors.append(
            {
                "dimension": "构图与标签一致度",
                "code": "invalid_shot_type",
                "detail": f"非法 shot_type='{shot_type}'（允许：{', '.join(SHOT_TYPES)}）",
            }
        )
    if reject_reason and reject_reason not in REJECT_REASONS:
        errors.append(
            {
                "dimension": "废图拦截准度",
                "code": "invalid_reject_reason",
                "detail": f"非法 reject_reason='{reject_reason}'",
            }
        )

    if source_context not in SOURCE_CONTEXTS:
        errors.append(
            {
                "dimension": "构图与标签一致度",
                "code": "invalid_source_context",
                "detail": f"非法 source_context='{source_context}'（允许：{', '.join(SOURCE_CONTEXTS)}）",
            }
        )
    if view_angle not in VIEW_ANGLES:
        errors.append(
            {
                "dimension": "构图与标签一致度",
                "code": "invalid_view_angle",
                "detail": f"非法 view_angle='{view_angle}'（允许：{', '.join(VIEW_ANGLES)}）",
            }
        )
    bad_visible = [v for v in visible if v not in VISIBLE_CATEGORIES]
    if bad_visible:
        errors.append(
            {
                "dimension": "构图与标签一致度",
                "code": "invalid_visible_categories",
                "detail": f"非法 visible_categories={bad_visible}（允许：{', '.join(VISIBLE_CATEGORIES)}）",
            }
        )
    if color_cast not in COLOR_CASTS:
        errors.append(
            {
                "dimension": "视觉事实与防幻觉",
                "code": "invalid_color_cast",
                "detail": f"非法 color_cast='{color_cast}'（允许：{', '.join(COLOR_CASTS)}）",
            }
        )
    if color_reliable is not None and not isinstance(color_reliable, bool):
        errors.append(
            {
                "dimension": "视觉事实与防幻觉",
                "code": "invalid_color_reliable",
                "detail": f"color_reliable 须为 true/false，当前为 {color_reliable!r}",
            }
        )
    if color_cast in UNRELIABLE_COLOR_CASTS and color_reliable is True:
        errors.append(
            {
                "dimension": "视觉事实与防幻觉",
                "code": "color_cast_reliable_conflict",
                "detail": f"color_cast='{color_cast}' 时颜色不可用于色系匹配，color_reliable 必须为 false",
            }
        )

    # 3. Triage & consistency guardrails
    if status == "rejected" and not reject_reason:
        errors.append(
            {
                "dimension": "废图拦截准度",
                "code": "missing_reject_reason",
                "detail": "curation_status='rejected' 时必须填写 reject_reason",
            }
        )

    if status in READY_CURATION_STATUSES:
        if shot_type == "unknown":
            errors.append(
                {
                    "dimension": "构图与标签一致度",
                    "code": "ready_unknown_shot_type",
                    "detail": f"status='{status}' 时必须明确标注 shot_type，不得为 unknown",
                }
            )
        if shot_type in NON_OUTFIT_SHOT_TYPES:
            errors.append(
                {
                    "dimension": "废图拦截准度",
                    "code": "ready_non_outfit_shot",
                    "detail": f"status='{status}' 但 shot_type='{shot_type}' 属于非穿搭构图，禁止进入 FitMVP 可用池",
                }
            )
        if reject_reason:
            errors.append(
                {
                    "dimension": "构图与标签一致度",
                    "code": "ready_with_reject_reason",
                    "detail": f"status='{status}' 不应携带 reject_reason='{reject_reason}'",
                }
            )

    if status in READY_CURATION_STATUSES and curation_schema >= 2:
        if source_context == "unknown":
            errors.append(
                {
                    "dimension": "构图与标签一致度",
                    "code": "ready_unknown_source_context",
                    "detail": f"status='{status}' 时必须标注 source_context，不得为 unknown",
                }
            )
        if view_angle == "unknown":
            errors.append(
                {
                    "dimension": "构图与标签一致度",
                    "code": "ready_unknown_view_angle",
                    "detail": f"status='{status}' 时必须标注 view_angle，不得为 unknown",
                }
            )
        if not visible:
            errors.append(
                {
                    "dimension": "构图与标签一致度",
                    "code": "ready_missing_visible_categories",
                    "detail": f"status='{status}' 时必须列出 visible_categories",
                }
            )
        elif "bottom" not in visible or not ({"top", "outerwear"} & set(visible)):
            errors.append(
                {
                    "dimension": "废图拦截准度",
                    "code": "ready_missing_top_or_bottom",
                    "detail": f"可用图须同时可见上装（top/outerwear）与下装（bottom），当前 visible_categories={visible}",
                }
            )
        if color_cast == "unknown":
            errors.append(
                {
                    "dimension": "视觉事实与防幻觉",
                    "code": "ready_unknown_color_cast",
                    "detail": f"status='{status}' 时必须标注 color_cast，不得为 unknown",
                }
            )
        if color_reliable is None and color_cast not in UNRELIABLE_COLOR_CASTS:
            errors.append(
                {
                    "dimension": "视觉事实与防幻觉",
                    "code": "ready_missing_color_reliable",
                    "detail": f"status='{status}' 时必须明确 color_reliable（true/false）",
                }
            )

    if shot_type == "full_body" and visible and "footwear" not in visible:
        errors.append(
            {
                "dimension": "构图与标签一致度",
                "code": "full_body_missing_footwear",
                "detail": f"shot_type='full_body' 但 visible_categories 未含 footwear：{visible}",
            }
        )

    if status == "featured":
        if shot_type != "full_body":
            errors.append(
                {
                    "dimension": "构图与标签一致度",
                    "code": "featured_not_full_body",
                    "detail": f"featured 标杆图要求 shot_type='full_body'，当前为 '{shot_type}'",
                }
            )
        if score is not None and (not isinstance(score, int) or score < 4):
            errors.append(
                {
                    "dimension": "构图与标签一致度",
                    "code": "featured_low_score",
                    "detail": f"featured 标杆图 quality_score 须 >= 4，当前为 {score}",
                }
            )

    if score is not None and (not isinstance(score, int) or score < 1 or score > 5):
        errors.append(
            {
                "dimension": "构图与标签一致度",
                "code": "invalid_quality_score",
                "detail": f"quality_score 须为 1–5 整数，当前为 {score}",
            }
        )

    # 4. Factual grounding & banned fluff checks
    hit_fluff = [w for w in BANNED_FLUFF_WORDS if w in notes]
    if hit_fluff:
        errors.append(
            {
                "dimension": "视觉事实与防幻觉",
                "code": "banned_fluff_word",
                "detail": f"curation_notes 命中禁用空词：{', '.join(hit_fluff)}",
            }
        )

    if shot_type == "full_body":
        hit_contradictions = [h for h in FULL_BODY_CONTRADICTION_HINTS if h in notes]
        if hit_contradictions:
            errors.append(
                {
                    "dimension": "构图与标签一致度",
                    "code": "shot_notes_contradiction",
                    "detail": f"shot_type='full_body' 但备注含矛盾描述：{', '.join(hit_contradictions)}",
                }
            )

    # 5. Dimension-level true/false scorecard
    failed_dims = {e["dimension"] for e in errors}
    dimensions = {
        "废图拦截准度": "废图拦截准度" not in failed_dims,
        "构图与标签一致度": "构图与标签一致度" not in failed_dims,
        "视觉事实与防幻觉": "视觉事实与防幻觉" not in failed_dims,
        "供数契约与溯源合规": "供数契约与溯源合规" not in failed_dims,
    }

    return {
        "id": resolved_id or raw_id,
        "passed": len(errors) == 0,
        "dimensions": dimensions,
        "errors": errors,
    }


def evaluate_case_file(case_path: Path, *, db_path: Path = DB_PATH) -> Dict[str, Any]:
    """Evaluate a single JSON case file (either guardrail expect_fail/expect_pass or batch list)."""
    payload = json.loads(case_path.read_text(encoding="utf-8"))

    # Case format: {"case_id", "title", "mode": "expect_pass"|"expect_fail", "item": {...}, "expected": {...}}
    if isinstance(payload, dict) and "item" in payload:
        case_id = str(payload.get("case_id") or case_path.stem)
        title = str(payload.get("title") or case_id)
        mode = str(payload.get("mode") or "expect_pass")
        item = payload["item"]
        case_schema = int(payload.get("curation_schema") or CURATION_SCHEMA_VERSION)
        res = validate_triage_item(item, db_path=db_path, allow_placeholder_id=True, curation_schema=case_schema)
        actual_codes = [e["code"] for e in res["errors"]]

        # Compare against optional golden ground truth ("expected")
        expected = payload.get("expected") or {}
        golden_mismatches: List[str] = []
        if expected:
            actual_status = item.get("curation_status") or item.get("status")
            actual_shot = item.get("shot_type")
            actual_reason = item.get("reject_reason", "")
            if "curation_status_in" in expected and actual_status not in expected["curation_status_in"]:
                golden_mismatches.append(f"status={actual_status} not in {expected['curation_status_in']}")
            if "shot_type_in" in expected and actual_shot not in expected["shot_type_in"]:
                golden_mismatches.append(f"shot_type={actual_shot} not in {expected['shot_type_in']}")
            if "reject_reason_in" in expected and actual_reason not in expected["reject_reason_in"]:
                golden_mismatches.append(f"reject_reason={actual_reason} not in {expected['reject_reason_in']}")

        if mode == "expect_fail":
            expected_codes = payload.get("expected_error_codes") or []
            missing_codes = [c for c in expected_codes if c not in actual_codes]
            suite_passed = (not res["passed"]) and (len(missing_codes) == 0)
            detail = (
                f"正确拦截：{actual_codes}"
                if suite_passed
                else f"未按预期拦截（期望错误码={expected_codes}，实际={actual_codes}）"
            )
        else:
            suite_passed = res["passed"] and len(golden_mismatches) == 0
            detail = "通过全部门禁与真值比对" if suite_passed else f"errors={actual_codes}, golden={golden_mismatches}"

        return {
            "case_id": case_id,
            "title": title,
            "file": case_path.name,
            "mode": mode,
            "passed": suite_passed,
            "validator_passed": res["passed"],
            "dimensions": res["dimensions"],
            "error_codes": actual_codes,
            "golden_mismatches": golden_mismatches,
            "detail": detail,
        }

    # Plain batch list of triage items
    items = payload if isinstance(payload, list) else [payload]
    results = [validate_triage_item(entry, db_path=db_path) for entry in items]
    failed = [r for r in results if not r["passed"]]
    return {
        "case_id": case_path.stem,
        "title": f"Batch validation ({len(items)} items)",
        "file": case_path.name,
        "mode": "batch",
        "passed": len(failed) == 0,
        "total_items": len(items),
        "failed_items": len(failed),
        "results": results,
    }


def run_eval_suite(
    cases_dir: Path = EVAL_CASES_DIR,
    *,
    db_path: Path = DB_PATH,
) -> Dict[str, Any]:
    """Run all JSON eval cases in eval/cases/ and return structured summary."""
    case_files = sorted(p for p in cases_dir.glob("*.json") if p.is_file()) if cases_dir.exists() else []
    results = [evaluate_case_file(p, db_path=db_path) for p in case_files]
    passed = sum(1 for r in results if r["passed"])
    failed = len(results) - passed
    return {
        "cases_dir": str(cases_dir),
        "total": len(results),
        "passed": passed,
        "failed": failed,
        "all_passed": failed == 0,
        "cases": results,
    }


def _next_badcase_id(eval_log_path: Path) -> str:
    if not eval_log_path.exists():
        return "BC-DATA-001"
    content = eval_log_path.read_text(encoding="utf-8")
    nums = [int(m) for m in re.findall(r"^\|\s*BC-DATA-(\d{3})\s*\|", content, flags=re.MULTILINE)]
    real_nums = [n for n in nums if n > 0]
    next_num = (max(real_nums) + 1) if real_nums else 1
    return f"BC-DATA-{next_num:03d}"


def _md_cell(text: str) -> str:
    return (text or "-").replace("|", "\\|").replace("\n", " ").strip() or "-"


def append_badcase(
    *,
    stage: str,
    sample: str,
    raw_output: str,
    failed_reason: str,
    fix_action: str,
    after_effect: str = "待复测",
    badcase_id: Optional[str] = None,
    eval_log_path: Path = EVAL_LOG_PATH,
    case_json: Optional[Dict[str, Any]] = None,
    cases_dir: Path = EVAL_CASES_DIR,
) -> Dict[str, Any]:
    """Append a new BC-DATA-NNN row to Section 二 of eval/eval-log.md without modifying history."""
    if not eval_log_path.exists():
        raise FileNotFoundError(f"Eval log not found: {eval_log_path}")

    bc_id = badcase_id or _next_badcase_id(eval_log_path)
    row = (
        f"| {bc_id} | {_md_cell(stage)} | {_md_cell(sample)} | {_md_cell(raw_output)} | "
        f"{_md_cell(failed_reason)} | {_md_cell(fix_action)} | {_md_cell(after_effect)} |"
    )

    content = eval_log_path.read_text(encoding="utf-8")
    marker = "## 三、"
    if marker in content:
        before, after = content.split(marker, 1)
        new_content = before.rstrip() + "\n" + row + "\n\n" + marker + after
    else:
        new_content = content.rstrip() + "\n" + row + "\n"
    eval_log_path.write_text(new_content, encoding="utf-8")

    saved_case_path: Optional[str] = None
    if case_json is not None:
        cases_dir.mkdir(parents=True, exist_ok=True)
        out_path = cases_dir / f"{bc_id}.json"
        out_path.write_text(json.dumps(case_json, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        saved_case_path = str(out_path)

    return {
        "badcase_id": bc_id,
        "eval_log_path": str(eval_log_path),
        "saved_case_path": saved_case_path,
        "row": row,
    }
