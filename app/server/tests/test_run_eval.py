"""跑题脚本：题目选择、封存 test、结果格式和失败处理。模型用脚本代替，不访问网络。"""
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

import fitcore
from app.server.main import ROOT
from app.server.tests.test_api import CHAT, Script, check, make_library, plan

sys.path.insert(0, str(ROOT / "scripts"))
import run_eval  # noqa: E402


def gold(root, gid, *, split="dev", status="待确认", entry="文字", question="15℃ 怎么穿"):
    folder = root / "eval/gold/guide"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{gid}.json").write_text(json.dumps(
        {"编号": gid, "入口": entry, "问题": question, "划分": split, "状态": status}, ensure_ascii=False))


def answer(block, text):
    return [block, "\n===ANSWER===\n", text]


class RunEvalTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        make_library(self.root)
        fitcore.set_root(self.root)
        self.addCleanup(fitcore.set_root, ROOT)
        self.model = Script()
        self.out = self.root / "eval/cases/guide/T1"

    async def go(self, *steps, **kwargs):
        self.model.steps = list(steps)
        with contextlib.redirect_stdout(io.StringIO()) as log:
            results = await run_eval.run(self.root, "T1", model=self.model, **kwargs)
        self.log = log.getvalue()
        return results

    def saved(self, gid):
        return json.loads((self.out / f"{gid}.json").read_text(encoding="utf-8"))

    async def test_saves_constraints_choices_and_answer(self):
        gold(self.root, "RC01")
        await self.go(plan("按 15℃ 来找。", 温区="15℃"),
                      answer(check(item_ids=["ITM-205"], anchor_item_ids=["ITM-204"]), "黑色圆领衫压住外套。"),
                      meta={"model": "假模型"})
        row = self.saved("RC01")
        self.assertEqual(row["constraints"], {"温区": "15℃"})
        self.assertEqual(row["inferred"], {"温区": "15℃"})
        self.assertEqual((row["look_ids"], row["item_ids"], row["anchor_item_ids"]),
                         (["061"], ["ITM-205"], ["ITM-204"]))
        self.assertEqual(row["answer"], "按 15℃ 来找。\n\n黑色圆领衫压住外套。")
        self.assertEqual((row["run"]["model"], row["run"]["model_calls"], row["run"]["error"]), ("假模型", 2, None))
        self.assertGreaterEqual(row["run"]["total_ms"], row["run"]["first_delta_ms"])
        self.assertNotIn("label", row)
        self.assertNotIn("judge", row)
        # 存下来的结果块能直接交给 report 用的同一个校验。
        self.assertTrue(fitcore.run_check(row)["ok"])

    async def test_color_gap_keeps_alternatives(self):
        gold(self.root, "RC05")
        await self.go(plan(category="内搭", 色系="粉紫色系", 品类="内搭"),
                      answer(check(alt_item_ids=["ITM-205"]), "库里没有粉色，黑色圆领衫是近似替代。"))
        row = self.saved("RC05")
        self.assertEqual((row["alt_item_ids"], row["item_ids"]), (["ITM-205"], []))
        self.assertTrue(row["cards"]["gaps"])

    async def test_failure_is_saved_without_partial_answer_and_run_continues(self):
        gold(self.root, "RC01")
        gold(self.root, "RC02")
        results = await self.go(plan("先复述一句。"), RuntimeError("密钥 secret-key"), CHAT, ["好的。"])
        row = self.saved("RC01")
        self.assertEqual((row["answer"], row["look_ids"], row["run"]["error"]), ("", [], "RuntimeError"))
        self.assertNotIn("secret-key", json.dumps(row))
        self.assertIsNone(self.saved("RC02")["run"]["error"])
        self.assertIn("失败 1 题", run_eval.summarize(results)[0])

    async def test_existing_results_and_human_labels_are_kept(self):
        gold(self.root, "RC01")
        await self.go(CHAT, ["第一次。"])
        self.assertEqual(await self.go(), {})
        await self.go(CHAT, ["第二次。"], overwrite=True)
        row = self.saved("RC01")
        self.assertEqual(row["answer"], "第二次。")
        for key in ("label", "judge"):
            (self.out / "RC01.json").write_text(json.dumps({**row, key: {}}))
            self.assertEqual(await self.go(overwrite=True), {})
            self.assertIn(key, self.saved("RC01"))

    async def test_test_split_is_separate_and_only_confirmed(self):
        gold(self.root, "RC01")
        gold(self.root, "RC03", split="test", status="已确认")
        gold(self.root, "RC07", split="test")
        self.assertEqual(list(await self.go(CHAT, ["好的。"])), ["RC01"])
        self.assertEqual(list(await self.go(CHAT, ["好的。"], split="test")), ["RC03"])
        self.assertIn("RC07　跳过：test 题还没确认", self.log)
        with self.assertRaises(ValueError):
            await self.go(only=["RC03"])
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            await run_eval.main(["T1", "--split", "test", "--dry-run"])

    async def test_image_question_needs_file_and_hides_description(self):
        gold(self.root, "RC20", entry="图片", question="[图片：炭灰短夹克] + 这件怎么搭")
        self.assertEqual(await self.go(), {})
        self.assertIn("没有图片", self.log)
        folder = self.root / "photos"
        folder.mkdir()
        Image.new("RGB", (8, 8)).save(folder / "RC20.png")
        await self.go(CHAT, ["好的。"], images=folder)
        content = self.model.requests[0][0][-1]["content"]
        self.assertEqual(content[0]["text"], "这件怎么搭")
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/jpeg"))
        self.assertNotIn("data:image", (self.out / "RC20.json").read_text())

    async def test_dry_run_calls_nothing(self):
        gold(self.root, "RC01")
        self.assertEqual(await self.go(dry_run=True), {})
        self.assertFalse(self.out.exists())
        self.assertEqual(self.model.requests, [])


if __name__ == "__main__":
    unittest.main()
