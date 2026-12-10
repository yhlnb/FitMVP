"""scripts/validate_ids.py 的单元测试（仅标准库）。

跑法：python3 -m unittest discover tests

每个测试在临时目录里搭一份迷你仓库（真实的 schema/ 词表 + 手写的两张索引、金标准、
DATA 快照），用 --root 指过去，所以不读也不改真实的 looks_db / items_db / eval / DATA。
测的是「文字里的约束已经由代码保证」这件事：每条规则都有一个应通过、一个应拦下的例子。
"""
import contextlib
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("validate_ids", REPO / "scripts" / "validate_ids.py")
V = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(V)

LOOKS = """# Looks DB 总索引

| ID | 风格 | 适用场景 | 温区 | 解决的核心痛点 | 避雷人群 | 文件路径 |
|---|---|---|---|---|---|---|
| 061 | 美式复古工装 | 城市周末 | 10–18℃ | 肩窄 | 身高 155 以下 | looks_db/061_测试.md |
| 062 | 极简同色 | 艺廊看展 | 15–22℃ | 胯宽 | 偏好暖光者 | looks_db/062_测试.md |
| 068 | 英式海军 | 通勤办公 | 2–10℃ | 显高需求 | 梨形且身高 155 以下 | looks_db/068_测试.md |
"""

ITEMS = """# Items DB 单品层总索引

| Item ID | 品类 | 单品描述（版型+特征） | 主色_色系 | 主色_具体 | 材质与厚度属性 | 适用温区层 | 关联 Look IDs |
|---|---|---|---|---|---|---|---|
| ITM-204 | 外套 | 落肩短款牛仔夹克 | 藏青色系 | 深靛蓝 | 原色牛仔·中厚 | 外层·防风不保暖 | 061 |
| ITM-207 | 下装 | 高腰宽直筒牛仔裤 | 驼卡其色系 | 卡其沙 | 染色牛仔·中厚 | 下装·中厚 | 061 |
| ITM-210 | 外套 | 单扣宽松西装 | 米色系 | 浅米灰 | 垂坠西装料·轻薄 | 外层·防风不保暖 | 062 |
| ITM-230 | 外套 | 双排扣粗呢大衣 | 藏青色系 | 藏青 | 粗纺羊毛·厚 | 外层·厚实保暖 | 068 |
"""

CLAUDE_MD = """# CLAUDE.md

## 四、表达红线（禁用词）

> 松弛感拉满、高级感、百搭、显气质、轻松拿捏、氛围感十足

调用 DATA 只用 `python -m src.wiki.manager export-fitmvp` 和 `python -m src.wiki.manager lint`。
"""

INTENT_COLS = V.GOLD_SETS["intent"][1]
GUIDE_COLS = V.GOLD_SETS["guide"][1]


def intent_gold(gid, **kw):
    row = {"编号": gid, "问题": "我有件黑色皮夹克，周末逛街穿，15℃ 左右怎么搭", "输入领域": "穿搭",
           "输出领域": "穿搭", "清晰度": "精准", "任务": "搭配", "锚点": "—", "硬约束": "温区=15℃",
           "明说痛点": "—", "期望概念 / 备注": "", "来源": "合成", "状态": "已确认"}
    row.update(kw)
    return row


def guide_gold(gid, **kw):
    row = {"编号": gid, "意图": "G01", "入口": "文字", "问题": "梨形，12℃ 见家长穿什么", "硬约束": "温区=12℃",
           "明说痛点": "梨形", "期望行为": "第一轮给方案", "库内覆盖要求": "≥2 套", "来源": "合成", "状态": "待确认"}
    row.update(kw)
    return row


class Repo(unittest.TestCase):
    """搭迷你仓库，提供 run(*argv) → (退出码, 输出)。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        shutil.copytree(REPO / "schema", self.root / "schema")
        self.write("looks_db/index.md", LOOKS)
        self.write("items_db/index.md", ITEMS)
        for lid in ("061", "062", "068"):
            self.write(f"looks_db/{lid}_测试.md", f"# {lid}\n")
        self.write("CLAUDE.md", CLAUDE_MD)
        for name, (md, _) in V.GOLD_SETS.items():
            self.write(f"eval/{md}", f"# {name}\n\n<!-- gold:begin {name} -->\n<!-- gold:end -->\n\n## 运行记录\n")
        self.put_gold("intent", intent_gold("G01"))
        self.put_gold("intent", intent_gold("G02", 硬约束="温区=15℃；色系=黑色系"))
        self.put_gold("guide", guide_gold("RC01"))
        code, out = self.run_cli("gold", "--write")
        assert code == 0, out

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return p

    def write_json(self, rel, obj):
        return self.write(rel, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")

    def put_gold(self, name, row):
        self.write_json(f"eval/gold/{name}/{row['编号']}.json", row)

    def run_cli(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = V.main(["--root", str(self.root), *argv])
        return code, buf.getvalue()

    def check(self, payload):
        f = self.write_json("_payload.json", payload)
        return self.run_cli("check", str(f))


class TestCheck(Repo):
    """check：编号必须真实存在，硬约束（色系 / 品类 / 温区）必须满足。"""

    def test_valid_result_passes(self):
        code, out = self.check({"constraints": {"温区": "12℃"}, "look_ids": ["061"], "item_ids": ["ITM-204"]})
        self.assertEqual(code, 0, out)

    def test_unknown_ids_fail(self):
        code, out = self.check({"look_ids": ["099"], "item_ids": ["ITM-999"]})
        self.assertEqual(code, 1)
        self.assertIn("099", out)
        self.assertIn("ITM-999", out)

    def test_bad_id_format_fails(self):
        code, out = self.check({"look_ids": ["61"], "item_ids": ["ITM-2O4"]})
        self.assertEqual(code, 1)
        self.assertIn("格式不对", out)

    def test_missing_card_file_fails(self):
        (self.root / "looks_db/062_测试.md").unlink()
        code, out = self.check({"look_ids": ["062"]})
        self.assertEqual(code, 1)
        self.assertIn("文件路径不存在", out)

    def test_empty_result_fails(self):
        # 已知限制：正确说出「库内缺口」时结果块为空，也会判不通过
        code, out = self.check({"constraints": {"温区": "12℃"}})
        self.assertEqual(code, 1)
        self.assertIn("结果块为空", out)

    def test_temperature_out_of_range_fails(self):
        code, out = self.check({"constraints": {"温区": "28℃"}, "look_ids": ["068"]})
        self.assertEqual(code, 1)
        self.assertIn("无交集", out)

    def test_color_synonym_is_normalized(self):
        code, out = self.check({"constraints": {"色系": ["深蓝"]}, "look_ids": ["061"], "item_ids": ["ITM-204"]})
        self.assertEqual(code, 0, out)

    def test_color_violation_fails(self):
        code, out = self.check({"constraints": {"色系": ["黑色系"]}, "look_ids": ["061"], "item_ids": ["ITM-204"]})
        self.assertEqual(code, 1)
        self.assertIn("不满足硬约束色系", out)

    def test_unknown_color_is_input_error(self):
        code, _ = self.check({"constraints": {"色系": ["荧光绿"]}, "look_ids": ["061"]})
        self.assertEqual(code, 2)

    def test_category_violation_fails(self):
        code, out = self.check({"constraints": {"品类": ["外套"]}, "look_ids": ["061"], "item_ids": ["ITM-207"]})
        self.assertEqual(code, 1)
        self.assertIn("不满足硬约束品类", out)

    def test_item_must_belong_to_recommended_look(self):
        code, out = self.check({"look_ids": ["061"], "item_ids": ["ITM-210"]})
        self.assertEqual(code, 1)
        self.assertIn("无交集", out)

    def test_anchor_ignores_color_constraint_but_must_belong(self):
        ok, out = self.check({"constraints": {"色系": ["驼卡其色系"]}, "look_ids": ["061"],
                              "item_ids": ["ITM-207"], "anchor_item_ids": ["ITM-204"]})
        self.assertEqual(ok, 0, out)
        bad, _ = self.check({"look_ids": ["061"], "anchor_item_ids": ["ITM-230"]})
        self.assertEqual(bad, 1)

    def test_banned_words_in_copy_fail(self):
        base = {"look_ids": ["061"], "item_ids": ["ITM-204"]}
        ok, out = self.check({**base, "copy": "落肩牛仔夹克撑起肩线，宽直筒裤从胯部直落到鞋面。"})
        self.assertEqual(ok, 0, out)
        bad, out = self.check({**base, "copy": "这套高级感拉满，百搭又好穿。"})
        self.assertEqual(bad, 1)
        self.assertIn("高级感", out)

    def test_banned_words_are_read_from_claude_md(self):
        self.assertEqual(V.load_banned()[:2], ["松弛感拉满", "高级感"])


class TestCandidatesAndMatch(Repo):
    def test_candidates_filters_by_color_and_temperature(self):
        code, out = self.run_cli("candidates", "--color", "藏青", "--temp", "0–5℃")
        self.assertEqual(code, 0, out)
        self.assertIn("ITM-230", out)
        self.assertNotIn("ITM-204", out)

    def test_candidates_none_found(self):
        code, _ = self.run_cli("candidates", "--color", "粉色")
        self.assertEqual(code, 1)

    def test_match_ranks_looks_hit_by_both_indexes(self):
        f = self.write_json("_q.json", {"look_query": {"温区": "12–16℃"}, "item_queries": [
            {"角色": "持有", "品类": "外套", "主色_色系": "藏青色系", "适用温区层": "外层·防风不保暖"}]})
        code, out = self.run_cli("match", str(f))
        self.assertEqual(code, 0, out)
        looks = [ln.split("|")[0].strip() for ln in out.split("【Look 库】")[1].splitlines()[1:] if ln.strip()]
        self.assertEqual(looks[0], "061")

    def test_match_hard_temperature_excludes_looks(self):
        f = self.write_json("_q.json", {"constraints": {"温区": "28℃"}})
        code, out = self.run_cli("match", str(f))
        self.assertEqual(code, 1)
        self.assertIn("淘汰 3 套", out)

    def test_match_rejects_unknown_category(self):
        f = self.write_json("_q.json", {"item_queries": [{"品类": "帽子"}]})
        code, _ = self.run_cli("match", str(f))
        self.assertEqual(code, 2)


class TestBoundary(Repo):
    """boundary：导购判断不回写 DATA。"""

    def setUp(self):
        super().setUp()
        self.snapshot = [{"id": "ald-001", "sha256": "abc", "visible_categories": ["outerwear"],
                          "notes": "深靛蓝牛仔夹克，宽腿短裤", "downstream_refs": {"fitmvp": "061", "fitmvp_linked_at": "2026-12-10"}}]
        self.write_json("DATA/data/snapshot.json", self.snapshot)
        self.write("DATA/wiki/brands/ald.md", "# Aimé Leon Dore\n\n纽约品牌，常见落肩夹克。\n")

    def test_clean_data_passes(self):
        code, out = self.run_cli("boundary")
        self.assertEqual(code, 0, out)

    def test_write_command_in_docs_fails(self):
        self.write("skills/01-look-tagger.md", "跑 `python -m src.wiki.manager curate --brand x`\n")
        code, out = self.run_cli("boundary")
        self.assertEqual(code, 1)
        self.assertIn("curate", out)

    def test_pipeline_command_in_docs_fails(self):
        self.write("docs/x.md", "python -m src.pipeline.fetch\n")
        code, _ = self.run_cli("boundary")
        self.assertEqual(code, 1)

    def test_extra_downstream_key_fails(self):
        self.snapshot[0]["downstream_refs"]["fitmvp_style"] = "美式复古"
        self.write_json("DATA/data/snapshot.json", self.snapshot)
        code, out = self.run_cli("boundary")
        self.assertEqual(code, 1)
        self.assertIn("fitmvp_style", out)

    def test_bad_downstream_value_fails(self):
        self.snapshot[0]["downstream_refs"]["fitmvp"] = "适合梨形"
        self.write_json("DATA/data/snapshot.json", self.snapshot)
        code, _ = self.run_cli("boundary")
        self.assertEqual(code, 1)

    def test_judgment_word_in_snapshot_fails(self):
        self.snapshot[0]["notes"] = "落肩设计能遮胯，适合梨形"
        self.write_json("DATA/data/snapshot.json", self.snapshot)
        code, out = self.run_cli("boundary")
        self.assertEqual(code, 1)
        self.assertIn("梨形", out)

    def test_fitmvp_id_in_brand_page_fails(self):
        self.write("DATA/wiki/brands/ald.md", "# ALD\n\n对应 ITM-204。\n")
        code, out = self.run_cli("boundary")
        self.assertEqual(code, 1)
        self.assertIn("ITM-204", out)

    def test_no_data_dir_only_checks_docs(self):
        shutil.rmtree(self.root / "DATA")
        code, out = self.run_cli("boundary")
        self.assertEqual(code, 0, out)
        self.assertIn("跳过", out)


class TestGold(Repo):
    """gold：JSON 是唯一数据源，Markdown 表由它生成。"""

    def test_generated_table_matches_json(self):
        code, out = self.run_cli("gold")
        self.assertEqual(code, 0, out)
        md = (self.root / "eval/guide-gold.md").read_text(encoding="utf-8")
        self.assertIn("| RC01 | G01 | 文字 |", md)
        self.assertIn("## 运行记录", md)  # 标记外的内容保留

    def test_stale_table_is_detected_then_fixed(self):
        self.put_gold("guide", guide_gold("RC01", 状态="已确认"))
        code, out = self.run_cli("gold")
        self.assertEqual(code, 1)
        self.assertIn("gold --write", out)
        self.assertEqual(self.run_cli("gold", "--write")[0], 0)
        self.assertEqual(self.run_cli("gold")[0], 0)

    def test_pipe_or_newline_rejected(self):
        for bad in ("梨形|胯宽", "梨形\n胯宽"):
            self.put_gold("guide", guide_gold("RC01", 明说痛点=bad))
            code, out = self.run_cli("gold", "--write")
            self.assertEqual(code, 1)
            self.assertIn("单行文本", out)

    def test_id_must_match_filename(self):
        self.write_json("eval/gold/guide/RC02.json", guide_gold("RC03"))
        code, out = self.run_cli("gold", "--write")
        self.assertEqual(code, 1)
        self.assertIn("编号", out)

    def test_status_and_source_are_controlled(self):
        # 用 --write：表格过期也会返回 1，要排除这个干扰，只看格式报错
        self.put_gold("guide", guide_gold("RC01", 状态="差不多"))
        code, out = self.run_cli("gold", "--write")
        self.assertEqual(code, 1)
        self.assertIn("状态只能是", out)
        for bad in ("真实", "真实·昨天", "人工"):
            self.put_gold("guide", guide_gold("RC01", 来源=bad))
            code, out = self.run_cli("gold", "--write")
            self.assertEqual(code, 1, bad)
            self.assertIn("来源只能是", out)
        self.put_gold("guide", guide_gold("RC01", 来源="真实·2026-12-10"))
        self.assertEqual(self.run_cli("gold", "--write")[0], 0)

    def test_missing_or_extra_field_rejected(self):
        row = guide_gold("RC01")
        del row["期望行为"]
        self.put_gold("guide", row)
        code, out = self.run_cli("gold", "--write")
        self.assertEqual(code, 1)
        self.assertIn("字段不对", out)
        self.put_gold("guide", {**guide_gold("RC01"), "打分": "8"})
        code, out = self.run_cli("gold", "--write")
        self.assertEqual(code, 1)
        self.assertIn("打分", out)

    def test_underscore_keys_allowed(self):
        self.put_gold("guide", {**guide_gold("RC01"), "_note": "标注台私有字段"})
        self.assertEqual(self.run_cli("gold")[0], 0)


class TestIntentAndReport(Repo):
    """intent / report：意图块逐字段对金标准，结果块走 check。"""

    def out_block(self, **kw):
        b = {"输入领域": "穿搭", "输出领域": "穿搭", "清晰度": "精准", "任务": "搭配", "锚点": [],
             "硬约束": {"温区": "15℃"}, "明说痛点": []}
        b.update(kw)
        return b

    def test_intent_pass_and_field_mismatch(self):
        self.write_json("run/G01.json", self.out_block())
        self.write_json("run/G02.json", self.out_block())  # 金标准还要 色系=黑色系
        code, out = self.run_cli("intent", str(self.root / "run"), "--threshold", "0.5")
        self.assertEqual(code, 0, out)
        self.assertIn("✔ G01", out)
        self.assertIn("✘ G02", out)
        self.assertIn("按来源", out)

    def test_intent_below_threshold_fails(self):
        self.write_json("run/G01.json", self.out_block(任务="平替"))
        code, _ = self.run_cli("intent", str(self.root / "run"))
        self.assertEqual(code, 1)

    def test_report_writes_json_and_ignores_labels(self):
        d = "eval/cases/guide/R1"
        self.write_json(f"{d}/RC01.json", {"look_ids": ["061"], "item_ids": ["ITM-204"], "answer": "…",
                                            "label": {"判定": {"视觉解析准度": False}}})
        self.write_json(f"{d}/RC02.json", {"look_ids": ["099"]})
        self.write(f"{d}/RC03.json", "{坏 JSON")
        self.write_json("eval/cases/intent/R1/G02.json", self.out_block(硬约束={"温区": "15℃", "色系": ["黑色系"]}))
        code, out = self.run_cli("report", str(self.root / d))
        self.assertEqual(code, 0, out)
        rep = json.loads((self.root / d / "_report.json").read_text(encoding="utf-8"))
        self.assertTrue(rep["results"]["RC01"]["pass"])
        self.assertFalse(rep["results"]["RC02"]["pass"])
        self.assertIn("error", rep["results"]["RC03"])
        self.run_cli("report", str(self.root / "eval/cases/intent/R1"))
        rep = json.loads((self.root / "eval/cases/intent/R1/_report.json").read_text(encoding="utf-8"))
        self.assertTrue(rep["results"]["G02"]["pass"], rep)

    def test_report_messages_have_no_python_lists(self):
        self.write_json("run/G02.json", self.out_block())
        self.run_cli("report", str(self.root / "run"))
        rep = (self.root / "run/_report.json").read_text(encoding="utf-8")
        self.assertNotIn("['", rep)


class TestLint(Repo):
    def test_card_without_frontmatter_fails(self):
        code, out = self.run_cli("lint")
        self.assertEqual(code, 1)
        self.assertIn("缺 frontmatter", out)


if __name__ == "__main__":
    unittest.main()
