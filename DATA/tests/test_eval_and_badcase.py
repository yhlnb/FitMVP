from __future__ import annotations

import json
from pathlib import Path

from src.config import EVAL_CASES_DIR, EVAL_LOG_PATH
from src.wiki.eval_runner import append_badcase, run_eval_suite, validate_triage_item


def test_real_eval_suite_passes() -> None:
    report = run_eval_suite(EVAL_CASES_DIR)
    assert report["total"] >= 5
    assert report["failed"] == 0, f"Eval suite failures: {report}"
    assert report["all_passed"] is True


def test_validator_catches_featured_and_provenance_errors() -> None:
    # Featured but non-full_body and low score + unknown id
    res = validate_triage_item(
        {
            "id": "nonexistent-look-999",
            "curation_status": "featured",
            "shot_type": "three_quarter",
            "quality_score": 3,
            "curation_notes": "光线不错但松弛感拉满",
        }
    )
    assert res["passed"] is False
    codes = {e["code"] for e in res["errors"]}
    assert "unknown_look_id" in codes
    assert "featured_not_full_body" in codes
    assert "featured_low_score" in codes
    assert "banned_fluff_word" in codes
    assert res["dimensions"]["供数契约与溯源合规"] is False
    assert res["dimensions"]["构图与标签一致度"] is False
    assert res["dimensions"]["视觉事实与防幻觉"] is False


def test_append_badcase_isolated(tmp_path: Path) -> None:
    log_copy = tmp_path / "eval-log.md"
    log_copy.write_text(EVAL_LOG_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    cases_dir = tmp_path / "cases"

    res1 = append_badcase(
        stage="质检/构图",
        sample="auralee-2025-001 (abcd12345678)",
        raw_output="status=featured, shot_type=full_body",
        failed_reason="构图与标签一致度=false：鞋子出框误标 full_body",
        fix_action="在 curation.md 增加脚踝/鞋出框判别示例",
        after_effect="复测判为 approved + three_quarter，通过",
        eval_log_path=log_copy,
        case_json={"case_id": "BC-DATA-001", "mode": "expect_pass"},
        cases_dir=cases_dir,
    )
    assert res1["badcase_id"] == "BC-DATA-001"
    assert (cases_dir / "BC-DATA-001.json").exists()

    # Second append auto-increments to BC-DATA-002 and keeps BC-DATA-001 untouched
    res2 = append_badcase(
        stage="备注",
        sample="lemaire-ss26-002",
        raw_output="notes=高级感十足",
        failed_reason="视觉事实与防幻觉=false：命中禁用词",
        fix_action="加入 eval_runner 禁用词拦截",
        eval_log_path=log_copy,
        cases_dir=cases_dir,
    )
    assert res2["badcase_id"] == "BC-DATA-002"
    text = log_copy.read_text(encoding="utf-8")
    assert "| BC-DATA-001 |" in text
    assert "| BC-DATA-002 |" in text
    assert text.index("| BC-DATA-001 |") < text.index("| BC-DATA-002 |") < text.index("## 三、")
