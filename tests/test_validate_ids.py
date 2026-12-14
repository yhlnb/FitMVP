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
           "明说痛点": "—", "期望概念 / 备注": "", "来源": "合成", "划分": "dev", "状态": "已确认"}
    row.update(kw)
    return row


def guide_gold(gid, **kw):
    row = {"编号": gid, "意图": "G01", "入口": "文字", "问题": "梨形，12℃ 见家长穿什么", "硬约束": "温区=12℃",
           "明说痛点": "梨形", "期望行为": "第一轮给方案", "库内覆盖要求": "≥2 套", "来源": "合成", "划分": "dev", "状态": "待确认"}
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

    def test_alt_items_allowed_only_for_real_color_gap(self):
        # 库里没有黑色系外套：近似替代 ITM-204 可以通过，并提示回答里说明是近似色
        ok, out = self.check({"constraints": {"色系": ["黑色系"], "品类": ["外套"]},
                              "look_ids": ["061"], "alt_item_ids": ["ITM-204"]})
        self.assertEqual(ok, 0, out)
        self.assertIn("近似替代", out)
        # 库里有藏青色系外套：不是缺口，不能用 alt_item_ids 绕开色系
        bad, out = self.check({"constraints": {"色系": ["藏青色系"], "品类": ["外套"]},
                               "look_ids": ["061"], "alt_item_ids": ["ITM-204"]})
        self.assertEqual(bad, 1)
        self.assertIn("不是缺口", out)

    def test_alt_items_still_check_category_and_look(self):
        bad, out = self.check({"constraints": {"色系": ["黑色系"], "品类": ["外套"]},
                               "look_ids": ["061"], "alt_item_ids": ["ITM-207", "ITM-210"]})
        self.assertEqual(bad, 1)
        self.assertIn("不满足硬约束品类", out)
        self.assertIn("无交集", out)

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


class TestGoldSplit(Repo):
    """V6：金标准分 dev / test，同一句问题必须在同一边。"""

    def test_split_value_is_controlled(self):
        self.put_gold("guide", guide_gold("RC01", 划分="test"))
        self.put_gold("intent", intent_gold("G01", 划分="test"))
        self.assertEqual(self.run_cli("gold", "--write")[0], 0)
        for bad in ("train", "Test", ""):
            self.put_gold("guide", guide_gold("RC01", 划分=bad))
            code, out = self.run_cli("gold", "--write")
            self.assertEqual(code, 1, bad)
            self.assertIn("划分只能是", out)

    def test_linked_question_must_share_split(self):
        self.put_gold("guide", guide_gold("RC01", 划分="test"))   # G01 仍在 dev
        code, out = self.run_cli("gold", "--write")
        self.assertEqual(code, 1)
        self.assertIn("划分不同", out)
        self.put_gold("intent", intent_gold("G01", 划分="test"))
        self.assertEqual(self.run_cli("gold", "--write")[0], 0)

    def test_unlinked_guide_question_is_free(self):
        self.put_gold("guide", guide_gold("RC02", 意图="—", 划分="test", 状态="已确认"))
        code, out = self.run_cli("gold", "--write")
        self.assertEqual(code, 0, out)

    def test_linked_intent_must_exist(self):
        self.put_gold("guide", guide_gold("RC01", 意图="G99"))
        code, out = self.run_cli("gold", "--write")
        self.assertEqual(code, 1)
        self.assertIn("G99", out)

    def test_pending_test_question_is_noted_not_failed(self):
        self.put_gold("guide", guide_gold("RC01", 划分="test", 状态="待确认"))
        self.put_gold("intent", intent_gold("G01", 划分="test"))
        code, out = self.run_cli("gold", "--write")
        self.assertEqual(code, 0, out)
        self.assertIn("确认前不计入 test：RC01", out)
        md = (self.root / "eval/guide-gold.md").read_text(encoding="utf-8")
        self.assertIn("dev 0 / test 1（test 已确认 0）", md)
        self.put_gold("guide", guide_gold("RC01", 划分="test", 状态="已确认"))
        code, out = self.run_cli("gold", "--write")
        self.assertEqual(code, 0, out)
        self.assertNotIn("确认前不计入 test", out)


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


class TestJudge(Repo):
    """V6 judge：格式、引文必须在回答里、维度是否适用、一致率与可信门槛。"""

    ANSWER = "先说结论：**灰色粗纺大衣**落肩直筒，挡住胯宽。\n下装选直筒裤，从胯最宽处直落到脚面。"

    def case(self, judge=None, label=None, answer=None, **kw):
        o = {"look_ids": ["061"], "item_ids": ["ITM-204"], "answer": answer or self.ANSWER, **kw}
        if judge is not None:
            o["judge"] = judge
        if label is not None:
            o["label"] = {"判定": label}
        return o

    def judge(self, verdicts, reasons=None, ver="judge-v1"):
        return {"判定": verdicts, "理由": reasons or {d: "「灰色粗纺大衣落肩」" for d in verdicts},
                "版本": ver, "时间": "2026-12-13T10:00:00Z"}

    def report(self, d="eval/cases/guide/R1"):
        code, out = self.run_cli("report", str(self.root / d))
        self.assertEqual(code, 0, out)
        return json.loads((self.root / d / "_report.json").read_text(encoding="utf-8")), out

    def test_valid_judge_counts_toward_dev_agreement(self):
        self.write_json("eval/cases/guide/R1/RC01.json", self.case(
            self.judge({"意图与痛点匹配": True, "去 AI 味": False},
                       {"意图与痛点匹配": "「先说结论…挡住胯宽」", "去 AI 味": "「从胯最宽处直落」之后没讲上身体感【未提及】"}),
            label={"意图与痛点匹配": True, "去 AI 味": True}))
        rep, out = self.report()
        r = rep["results"]["RC01"]
        self.assertEqual(r["judge"]["problems"], [])
        self.assertEqual(r["划分"], "dev")
        self.assertEqual(rep["agreement"]["dev"]["意图与痛点匹配"]["一致"], 1)
        self.assertEqual(rep["agreement"]["dev"]["去 AI 味"]["都判过"], 1)
        self.assertEqual(rep["agreement"]["dev"]["去 AI 味"]["一致"], 0)
        self.assertIn("judge 与人工一致（dev）", out)

    def test_quote_must_appear_in_answer(self):
        self.write_json("eval/cases/guide/R1/RC01.json", self.case(
            self.judge({"审美与搭配逻辑": False}, {"审美与搭配逻辑": "「羊毛的垂坠」和卡片不符"})))
        rep, out = self.report()
        self.assertEqual(rep["results"]["RC01"]["judge"]["valid"], {})
        self.assertIn("不在回答里", out)

    def test_reason_needs_quote_or_absent_marker(self):
        self.write_json("eval/cases/guide/R1/RC01.json", self.case(
            self.judge({"意图与痛点匹配": False}, {"意图与痛点匹配": "没回应梨形"})))
        rep, _ = self.report()
        self.assertEqual(rep["results"]["RC01"]["judge"]["valid"], {})
        self.write_json("eval/cases/guide/R1/RC01.json", self.case(
            self.judge({"意图与痛点匹配": False}, {"意图与痛点匹配": "【未提及】没回应梨形"})))
        rep, _ = self.report()
        self.assertEqual(rep["results"]["RC01"]["judge"]["valid"], {"意图与痛点匹配": False})

    def test_visual_dim_only_for_image_questions(self):
        self.write_json("eval/cases/guide/R1/RC01.json", self.case(self.judge({"视觉解析准度": True})))
        rep, out = self.report()
        self.assertIn("不适用", out)
        self.assertEqual(rep["results"]["RC01"]["judge"]["valid"], {})
        self.put_gold("guide", guide_gold("RC02", 意图="—", 入口="图片-单品"))
        self.run_cli("gold", "--write")
        self.write_json("eval/cases/guide/R1/RC02.json", self.case(self.judge({"视觉解析准度": True})))
        rep, _ = self.report()
        self.assertEqual(rep["results"]["RC02"]["judge"]["valid"], {"视觉解析准度": True})
        self.assertIn("视觉解析准度", rep["results"]["RC02"]["dims"])
        self.assertNotIn("视觉解析准度", rep["results"]["RC01"]["dims"])

    def test_bad_version_voids_whole_block(self):
        self.write_json("eval/cases/guide/R1/RC01.json", self.case(self.judge({"去 AI 味": True}, ver="v1")))
        rep, out = self.report()
        self.assertEqual(rep["results"]["RC01"]["judge"]["valid"], {})
        self.assertIn("judge-v1", out)

    def test_banned_word_in_answer_fails_script_item(self):
        self.write_json("eval/cases/guide/R1/RC01.json", self.case())
        self.write_json("eval/cases/guide/R1/RC02.json", self.case(answer="这套高级感拉满"))
        rep, out = self.report()
        self.assertTrue(rep["results"]["RC01"]["pass"])
        self.assertFalse(rep["results"]["RC02"]["pass"])
        self.assertEqual(rep["results"]["RC02"]["banned"], ["高级感"])

    def test_pending_test_question_not_counted(self):
        self.put_gold("guide", guide_gold("RC01", 划分="test", 状态="待确认"))
        self.put_gold("intent", intent_gold("G01", 划分="test"))
        self.run_cli("gold", "--write")
        self.write_json("eval/cases/guide/R1/RC01.json", self.case(
            self.judge({"去 AI 味": True}), label={"去 AI 味": True}))
        rep, _ = self.report()
        self.assertEqual(rep["results"]["RC01"]["划分"], "未计入")
        self.assertNotIn("dev", rep["agreement"])

    def test_trust_needs_twenty_agreeing_dev_cases(self):
        def fill(n):
            for i in range(n):
                self.write_json(f"eval/cases/guide/R{i}/RC01.json", self.case(
                    self.judge({"去 AI 味": True, "意图与痛点匹配": True}),
                    label={"去 AI 味": True, "意图与痛点匹配": i % 2 == 0}))
        fill(19)
        res = V.run_agreement(self.root / "eval/cases/guide")
        self.assertFalse(res["judge-v1"]["去 AI 味"]["可信"])
        fill(20)
        code, out = self.run_cli("agreement", str(self.root / "eval/cases/guide"))
        self.assertEqual(code, 0, out)
        self.assertIn("✔ 可信  去 AI 味：一致 20/20", out)
        self.assertIn("· 未可信  意图与痛点匹配：一致 10/20", out)

    def test_agreement_ignores_test_split(self):
        self.put_gold("guide", guide_gold("RC01", 划分="test", 状态="已确认"))
        self.put_gold("intent", intent_gold("G01", 划分="test"))
        self.run_cli("gold", "--write")
        self.write_json("eval/cases/guide/R1/RC01.json", self.case(
            self.judge({"去 AI 味": True}), label={"去 AI 味": True}))
        self.assertEqual(V.run_agreement(self.root / "eval/cases/guide"), {})
        rep, _ = self.report()
        self.assertEqual(rep["agreement"]["test"]["去 AI 味"]["一致"], 1)


class TestHydrate(Repo):
    """check --hydrate：校验通过后按 源ID / sha256 只读回查 DATA 快照，拼出确定性媒体元数据。"""

    def setUp(self):
        super().setUp()
        self.write(
            "looks_db/061_测试.md",
            "# 061 美式复古工装 · 城市周末 · 秋\n\n"
            "> 原图：`DATA/data/images/ald/curated/ald-006.jpg`（源 ID：ald-006 · sha256 c49ce7c2f10c · ALD）\n",
        )
        self.write("DATA/data/images/ald/curated/ald-006.jpg", "fake-jpg")
        self.write("DATA/data/thumbs/ald/curated/ald-006.jpg", "fake-thumb")
        self.write("DATA/data/images/items/ald/curated/item-ald-001.jpg", "fake-item-jpg")
        self.write_json("DATA/data/snapshot.json", [
            {
                "id": "ald-006",
                "brand": "Aimé Leon Dore",
                "season": "curated",
                "sha256": "c49ce7c2f10c" + "0" * 52,
                "image_path": "images/ald/curated/ald-006.jpg",
                "thumb_path": "thumbs/ald/curated/ald-006.jpg",
                "source_page_url": "https://example.com/ald-006",
                "curation_status": "featured",
                "color_reliable": True,
                "downstream_refs": {},
            }
        ])
        self.write_json("DATA/data/items_snapshot.json", [
            {
                "id": "item-ald-001",
                "brand": "Aimé Leon Dore",
                "brand_slug": "ald",
                "season": "curated",
                "product_name": "Denim Chore Jacket",
                "category": "outerwear",
                "item_shot_type": "flatlay",
                "materials_raw": "100% Cotton",
                "color_name_raw": "Indigo",
                "price_amount": 395,
                "price_currency": "USD",
                "product_url": "https://www.aimeleondore.com/products/denim-chore-jacket",
                "source_page_url": "https://www.aimeleondore.com/collections/outerwear",
                "image_path": "images/items/ald/curated/item-ald-001.jpg",
                "thumb_path": "",
                "sha256": "abcdef123456" + "0" * 52,
                "curation_status": "approved",
                "license_note": "Brand lookbook",
                "downstream_refs": {},
            }
        ])

    def check_hydrate(self, payload, *extra):
        f = self.write_json("_payload.json", payload)
        return self.run_cli("check", str(f), "--hydrate", "--json", *extra)

    def test_hydrate_look_and_item_fallback(self):
        code, out = self.check_hydrate({"look_ids": ["061"], "item_ids": ["ITM-204"]})
        self.assertEqual(code, 0, out)
        data = json.loads(out)
        self.assertTrue(data["ok"])
        h = data["hydrated"]
        self.assertTrue(h["media_ready"])
        self.assertEqual(h["looks"][0]["image_path"], "DATA/data/images/ald/curated/ald-006.jpg")
        self.assertEqual(h["looks"][0]["source_page_url"], "https://example.com/ald-006")
        self.assertEqual(h["items"][0]["image_source"], "look_fallback")
        self.assertEqual(h["items"][0]["fallback_look_id"], "061")
        self.assertEqual(h["items"][0]["image_path"], "DATA/data/images/ald/curated/ald-006.jpg")

    def test_hydrate_fallback_link_is_look_page(self):
        snap = json.loads((self.root / "DATA/data/snapshot.json").read_text(encoding="utf-8"))
        snap[0]["source_page_url"] = "https://www.aimeleondore.com/blogs/news"
        self.write_json("DATA/data/snapshot.json", snap)
        code, out = self.check_hydrate({"look_ids": ["061"], "item_ids": ["ITM-204"]})
        self.assertEqual(code, 0, out)
        it = json.loads(out)["hydrated"]["items"][0]
        self.assertEqual((it["link_kind"], it["link_ready"]), ("look_page", True))
        self.assertEqual(it["product_url"], "https://www.aimeleondore.com/blogs/news")

    def test_hydrate_fallback_placeholder_look_page_is_not_a_link(self):
        code, out = self.check_hydrate({"look_ids": ["061"], "item_ids": ["ITM-204"]})
        it = json.loads(out)["hydrated"]["items"][0]
        self.assertEqual((it["link_kind"], it["link_ready"], it["product_url"]), ("", False, ""))

    def test_hydrate_dedicated_item_asset(self):
        self.write(
            "items_db/ITM-204.md",
            "---\nid: ITM-204\ntype: item\ntitle: Denim Chore Jacket\n源ID: item-ald-001\nsha256: abcdef123456\n---\n",
        )
        code, out = self.check_hydrate({"look_ids": ["061"], "item_ids": ["ITM-204"]})
        self.assertEqual(code, 0, out)
        it = json.loads(out)["hydrated"]["items"][0]
        self.assertEqual(it["image_source"], "item_asset")
        self.assertEqual(it["image_path"], "DATA/data/images/items/ald/curated/item-ald-001.jpg")
        self.assertEqual(it["materials_raw"], "100% Cotton")
        self.assertEqual(it["product_url"], "https://www.aimeleondore.com/products/denim-chore-jacket")
        self.assertTrue(it["link_ready"])
        self.assertEqual((it["price_amount"], it["price_currency"]), (395, "USD"))

    def test_hydrate_placeholder_link_is_blanked(self):
        snap = json.loads((self.root / "DATA/data/items_snapshot.json").read_text(encoding="utf-8"))
        snap[0]["product_url"] = "https://example.com/suiting"
        snap[0]["price_amount"] = None
        self.write_json("DATA/data/items_snapshot.json", snap)
        self.write(
            "items_db/ITM-204.md",
            "---\nid: ITM-204\ntype: item\ntitle: Denim Chore Jacket\n源ID: item-ald-001\nsha256: abcdef123456\n---\n",
        )
        code, out = self.check_hydrate({"look_ids": ["061"], "item_ids": ["ITM-204"]})
        self.assertEqual(code, 0, out)
        it = json.loads(out)["hydrated"]["items"][0]
        self.assertFalse(it["link_ready"])
        self.assertEqual(it["product_url"], "")
        self.assertIsNone(it["price_amount"])
        self.assertTrue(any("链接待补" in w for w in it["warnings"]))

    def test_hydrate_calibrates_id_drift_via_sha256(self):
        self.write_json("DATA/data/snapshot.json", [
            {
                "id": "ald-renamed-006",
                "brand": "Aimé Leon Dore",
                "season": "curated",
                "sha256": "c49ce7c2f10c" + "0" * 52,
                "image_path": "images/ald/curated/ald-006.jpg",
                "source_page_url": "https://example.com/renamed",
                "curation_status": "approved",
                "downstream_refs": {},
            }
        ])
        code, out = self.check_hydrate({"look_ids": ["061"]})
        self.assertEqual(code, 0, out)
        lk = json.loads(out)["hydrated"]["looks"][0]
        self.assertEqual(lk["source_id"], "ald-renamed-006")
        self.assertTrue(any("漂移" in w for w in lk["warnings"]))

    def test_hydrate_blocks_archived_in_strict_media(self):
        self.write_json("DATA/data/snapshot.json", [
            {
                "id": "ald-006",
                "brand": "Aimé Leon Dore",
                "season": "curated",
                "sha256": "c49ce7c2f10c" + "0" * 52,
                "image_path": "images/ald/curated/ald-006.jpg",
                "source_page_url": "https://example.com/ald-006",
                "curation_status": "archived",
                "downstream_refs": {},
            }
        ])
        code, out = self.check_hydrate({"look_ids": ["061"]}, "--strict-media")
        self.assertEqual(code, 1, out)
        data = json.loads(out)
        self.assertFalse(data["hydrated"]["media_ready"])
        self.assertFalse(data["hydrated"]["looks"][0]["data_ready"])


class TestLint(Repo):
    def test_card_without_frontmatter_fails(self):
        code, out = self.run_cli("lint")
        self.assertEqual(code, 1)
        self.assertIn("缺 frontmatter", out)


PRICED_ITEMS = """# Items DB 单品层总索引

| Item ID | 品类 | 单品描述（版型+特征） | 主色_色系 | 主色_具体 | 材质与厚度属性 | 适用温区层 | 关联 Look IDs | 品牌 | 场景 | 价格 | 购买链接 | 检索描述 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ITM-204 | 外套 | 落肩短款牛仔夹克 | 藏青色系 | 深靛蓝 | 原色牛仔·中厚 | 外层·防风不保暖 | 061 | A | 城市周末 | 400 CNY | — | 短款落肩，腰线以上收住 |
| ITM-205 | 外套 | 短款工装夹克 | 藏青色系 | 藏青 | 帆布·中厚 | 外层·防风不保暖 | 061 | B | 城市周末 | 900 CNY | — | 方正肩线的帆布短夹克 |
| ITM-206 | 外套 | 短款机车夹克 | 藏青色系 | 藏青 | 皮革·单层 | 外层·防风不保暖 | 061 | C | 城市周末 | — | — | 硬挺皮革短夹克 |
| ITM-207 | 外套 | 短款哈灵顿夹克 | 藏青色系 | 藏青 | 棉混纺·轻薄 | 外层·防风不保暖 | 061 | D | 城市周末 | 6000 JPY | — | 立领短夹克 |
"""


class TestPrice(Repo):
    """V5 价格上限：超限淘汰；价格为空、币种不同不淘汰但要说明；写法不对是输入错误。"""

    def setUp(self):
        super().setUp()
        self.write("items_db/index.md", PRICED_ITEMS)

    def test_parse_price_limit(self):
        errs = []
        self.assertEqual(V.parse_price_limit({"价格上限": "500元"}, errs), (500.0, "CNY"))
        self.assertEqual(V.parse_price_limit({"价格上限": "20000 JPY"}, errs), (20000.0, "JPY"))
        self.assertEqual(errs, [])
        V.parse_price_limit({"价格上限": "三百块"}, errs)
        self.assertEqual(len(errs), 1)

    def test_check_within_limit_passes(self):
        code, out = self.check({"constraints": {"价格上限": "500"}, "look_ids": ["061"], "item_ids": ["ITM-204"]})
        self.assertEqual(code, 0, out)

    def test_check_over_limit_fails(self):
        code, out = self.check({"constraints": {"价格上限": "500"}, "look_ids": ["061"], "item_ids": ["ITM-205"]})
        self.assertEqual(code, 1, out)
        self.assertIn("超过硬约束价格上限", out)

    def test_check_missing_price_passes_with_note(self):
        code, out = self.check({"constraints": {"价格上限": "500"}, "look_ids": ["061"], "item_ids": ["ITM-206", "ITM-207"]})
        self.assertEqual(code, 0, out)
        self.assertIn("ITM-206 价格待补", out)
        self.assertIn("ITM-207 币种不同未比较", out)

    def test_bad_price_limit_is_input_error(self):
        code, out = self.check({"constraints": {"价格上限": "便宜点"}, "look_ids": ["061"]})
        self.assertEqual(code, 2, out)

    def test_match_excludes_over_limit_keeps_missing(self):
        f = self.write_json("_q.json", {"constraints": {"价格上限": "500"},
                                        "item_queries": [{"角色": "想要", "品类": "外套", "主色_色系": "藏青色系"}]})
        code, out = self.run_cli("match", str(f))
        self.assertEqual(code, 0, out)
        self.assertIn("ITM-204", out)
        self.assertNotIn("ITM-205", out)
        self.assertIn("ITM-206", out)
        self.assertIn("价格：价格待补", out)
        self.assertIn("检索描述：短款落肩", out)


ITEM_CARD = """---
id: ITM-204
type: item
title: 测试单品
品类: 外套
描述: 落肩短款牛仔夹克
主色_色系: 藏青色系
主色_具体: 深靛蓝
材质与厚度: 原色牛仔·中厚
温区层: 外层·防风不保暖
looks: ["061"]
tier: 收录
added: 2026-12-12
{extra}
---
"""


class TestLintV5(Repo):
    """V5 lint：检索描述必填且不含禁用词；价格要数字 + 币种；购买链接不能是占位地址。"""

    def lint_item(self, extra):
        self.write("items_db/ITM-204.md", ITEM_CARD.format(extra=extra))
        return self.run_cli("lint", str((self.root / "items_db/ITM-204.md").resolve()))

    def test_good_fields_have_no_v5_errors(self):
        _, out = self.lint_item("检索描述: 短款落肩，腰线以上收住，适合周末逛街\n价格: \"1280\"\n币种: CNY\n"
                                "购买链接: https://www.aimeleondore.com/products/x")
        for msg in ("检索描述", "价格", "币种", "购买链接"):
            self.assertNotIn(msg, out)

    def test_missing_search_desc_fails(self):
        _, out = self.lint_item("")
        self.assertIn("缺必填字段 `检索描述`", out)

    def test_banned_word_in_search_desc_fails(self):
        _, out = self.lint_item("检索描述: 这件百搭又高级感")
        self.assertIn("检索描述含禁用词", out)

    def test_bad_price_and_currency_fail(self):
        _, out = self.lint_item("检索描述: 短款落肩\n价格: 一千\n币种: RMB")
        self.assertIn("应为纯数字", out)
        self.assertIn("币种「RMB」", out)

    def test_price_without_currency_fails(self):
        _, out = self.lint_item("检索描述: 短款落肩\n价格: \"500\"")
        self.assertIn("必须写 `币种`", out)

    def test_placeholder_link_fails(self):
        _, out = self.lint_item("检索描述: 短款落肩\n购买链接: https://example.com/suiting")
        self.assertIn("不是真实的 http(s) 地址", out)

    def test_index_has_v5_columns(self):
        self.lint_item("检索描述: 短款落肩\n价格: \"1280\"\n币种: JPY")
        code, out = self.run_cli("index", "--db", "items", "--force")
        self.assertIn("| 检索描述 |", out)
        self.assertIn("1280 JPY", out)


class TestFitcoreApi(Repo):
    """fitcore：后端直接 import 的入口，结果必须和命令行一致。"""

    def setUp(self):
        super().setUp()
        import fitcore
        self.F = fitcore
        fitcore.set_root(self.root)

    def test_run_check_equals_cli_json(self):
        for payload in ({"constraints": {"温区": "12℃"}, "look_ids": ["061"], "item_ids": ["ITM-204"]},
                        {"look_ids": ["099"], "item_ids": ["ITM-999"]}):
            f = self.write_json("_payload.json", payload)
            code, out = self.run_cli("check", str(f), "--json")
            got = self.F.run_check(payload)
            self.assertEqual(got, json.loads(out))
            self.assertEqual(got["code"], code)

    def test_run_match_is_structured(self):
        got = self.F.run_match({"look_query": {"温区": "12–16℃"}, "item_queries": [
            {"角色": "持有", "品类": "外套", "主色_色系": "藏青色系", "适用温区层": "外层·防风不保暖"}]})
        self.assertTrue(got["ok"])
        self.assertFalse(got["empty"])
        self.assertEqual(got["looks"][0]["look"]["ID"], "061")
        self.assertEqual(got["items"][0]["candidates"][0]["item"]["品类"], "外套")
        json.dumps(got, ensure_ascii=False)

    def test_run_match_input_error(self):
        got = self.F.run_match({"item_queries": [{"品类": "帽子"}]})
        self.assertFalse(got["ok"])
        self.assertEqual(got["code"], 2)

    def test_set_root_clears_data_cache(self):
        from fitcore import hydrate
        hydrate._DATA_CACHE["look"] = {"stale": True}
        self.F.set_root(self.root)
        self.assertEqual(hydrate._DATA_CACHE, {})


if __name__ == "__main__":
    unittest.main()
