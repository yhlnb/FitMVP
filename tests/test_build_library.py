"""用临时三库和 DATA 快照验证内容编译；只有转码测试需要 Pillow。"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

try:
    from PIL import Image, features
except ImportError:
    Image = None

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_library.py"
DIGEST = "ab" * 32
PATH = "DATA/data/images/look.jpg"


class TestBuildLibrary(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.write("looks_db/index.md", "| ID | 风格 |\n|---|---|\n| 061 | 工装 |\n")
        self.write("items_db/index.md", "| Item ID | 品类 |\n|---|---|\n| ITM-204 | 外套 |\n")
        self.write("concepts_db/index.md", """## 审美
| ID | 名称 |
|---|---|
| AES-001 | 极简 |

## 思想
| ID | 一句话释义 |
|---|---|
| IDEA-001 | 测试释义 |
""")
        self.write("concepts_db/AES-001.md", """---
id: AES-001
type: aesthetic
roots: [IDEA-001]
源ID: concept
sha256: 123456789abc
---
概念正文
""")
        self.write("concepts_db/IDEA-001.md", "---\nid: IDEA-001\ntype: idea\n---\n")
        self.write("items_db/ITM-204.md", """---
id: ITM-204
type: item
looks: ["061"]
价格: "1280"
币种: CNY
---
""")
        self.put_look(DIGEST)

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def put_look(self, digest):
        self.write("looks_db/061.md", f"""---
id: "061"
type: look
原图: {PATH}
源ID: look
sha256: {digest[:12]}
items: [ITM-204]
dims:
  结构: [秩序, 层叠]
---
# 061
穿搭正文
""")
        self.write("DATA/data/snapshot.json", json.dumps({"looks": [
            {"id": "look", "sha256": digest, "image_path": "images/look.jpg",
             "brand": "测试品牌", "source_page_url": "https://brand.test/collection"},
            {"id": "unused", "sha256": "cd" * 32, "image_path": "images/unused.jpg"},
        ]}))

    def run_cli(self, *args, no_site=False, success=True):
        cmd = [sys.executable]
        if no_site:
            cmd.append("-S")  # 即使装了 Pillow 也能覆盖纯标准库路径
        result = subprocess.run([*cmd, str(SCRIPT), "--root", str(self.root), *args],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if success else 1, result.stderr)
        return result.stderr

    def read_json(self, name):
        return json.loads((self.root / "build" / name).read_text(encoding="utf-8"))

    def test_cards_indexes_and_missing_image_without_pillow(self):
        warnings = self.run_cli(no_site=True)
        self.assertIn(PATH, warnings)
        self.assertIn("Pillow", warnings)
        library = self.read_json("library.json")
        look = library["looks"]["061"]
        self.assertEqual(look["dims"]["结构"], ["秩序", "层叠"])
        self.assertEqual(look["body"], "# 061\n穿搭正文")
        self.assertEqual(look["index"]["风格"], "工装")
        self.assertEqual(look["sha256"], DIGEST[:12])
        item = library["items"]["ITM-204"]
        self.assertEqual(item["looks"], ["061"])
        self.assertEqual((item["价格"], item["币种"]), ("1280", "CNY"))
        self.assertNotIn("购买链接", item)
        self.assertEqual(library["concepts"]["IDEA-001"]["index"]["一句话释义"], "测试释义")
        self.assertEqual(library["concepts"]["AES-001"]["roots"], ["IDEA-001"])
        self.assertEqual(self.read_json("images.json"), [{
            "sha256": DIGEST, "image_path": PATH, "brand": "测试品牌",
            "source_page_url": "https://brand.test/collection",
        }])
        self.assertFalse((self.root / "build/images").exists())

    def test_only_referenced_images_deduplicated_across_libraries(self):
        self.write("items_db/ITM-204.md", f"""---
id: ITM-204
type: item
源ID: item
sha256: {DIGEST[:12]}
原图: {PATH}
---
""")
        self.write("DATA/data/items_snapshot.json", json.dumps([
            {"id": "item", "image_path": "images/look.jpg", "sha256": DIGEST}
        ]))
        self.run_cli("--skip-webp")
        self.assertEqual([r["sha256"] for r in self.read_json("images.json")], [DIGEST])

    def test_hash_resolves_drifted_source_id(self):
        self.write("DATA/data/snapshot.json", json.dumps([
            {"id": "look", "sha256": "cd" * 32, "image_path": "images/other.jpg"},
            {"id": "new-id", "sha256": DIGEST, "image_path": "images/new.jpg"},
        ]))
        self.run_cli("--skip-webp")
        self.assertEqual(self.read_json("images.json")[0]["image_path"], "DATA/data/images/new.jpg")

    def test_item_image_without_snapshot(self):
        self.write("DATA/data/images/item.jpg", "item")
        digest = hashlib.sha256(b"item").hexdigest()
        self.write("items_db/ITM-204.md", f"""---
id: ITM-204
type: item
原图: DATA/data/images/item.jpg
sha256: {digest[:12]}
品牌: 单品品牌
source: https://brand.test/item
---
""")
        self.run_cli("--skip-webp")
        self.assertIn({"sha256": digest, "image_path": "DATA/data/images/item.jpg",
                       "brand": "单品品牌", "source_page_url": "https://brand.test/item"},
                      self.read_json("images.json"))

    def test_different_ids_with_same_counts_fail(self):
        self.write("items_db/index.md", "| Item ID | 品类 |\n|---|---|\n| ITM-205 | 外套 |\n")
        warnings = self.run_cli(success=False)
        self.assertIn("ITM-204", warnings)
        self.assertIn("ITM-205", warnings)
        self.assertFalse((self.root / "build/library.json").exists())

    def test_bad_card_fails(self):
        self.write("looks_db/061.md", "---\nid: 061\n")
        self.assertIn("looks_db/061.md", self.run_cli(success=False))

    def test_symlinked_image_directory(self):
        self.write("originals/look.jpg", "look")
        (self.root / "DATA/data/images").symlink_to(self.root / "originals", target_is_directory=True)
        self.put_look(hashlib.sha256(b"look").hexdigest())
        self.assertEqual(self.run_cli("--skip-webp"), "")
        self.assertEqual(self.read_json("images.json")[0]["image_path"], PATH)

    def test_image_path_rejects_parent_components_and_absolute_paths(self):
        for path in ("images/../look.jpg", "DATA/data/../../look.jpg", "/other/look.jpg"):
            with self.subTest(path=path):
                self.write("DATA/data/snapshot.json", json.dumps([
                    {"id": "look", "sha256": DIGEST, "image_path": path},
                ]))
                self.assertIn("原图路径", self.run_cli("--skip-webp", success=False))

    def test_mismatched_file_never_transcoded(self):
        self.write(PATH, "wrong")
        self.assertIn("sha256 不符", self.run_cli())
        self.assertEqual(self.read_json("images.json"), [])

    @unittest.skipUnless(Image and features.check("webp"), "需要 Pillow 和 WebP 支持")
    def test_webp_preserves_aspect_ratio_without_upscaling(self):
        source = self.root / PATH
        source.parent.mkdir(parents=True)
        Image.new("RGB", (800, 1200), "white").save(source)
        original = source.read_bytes()
        digest = hashlib.sha256(original).hexdigest()
        self.put_look(digest)
        self.run_cli("--skip-webp")
        self.assertFalse((self.root / "build/images").exists())
        self.assertEqual(self.run_cli(), "")
        for tier, width in ((480, 480), (1200, 800)):
            with Image.open(self.root / f"build/images/{tier}/{digest}.webp") as image:
                self.assertEqual(image.format, "WEBP")
                self.assertEqual(image.size, (width, width * 3 // 2))
        self.assertEqual(source.read_bytes(), original)

    @unittest.skipUnless(Image and features.check("webp"), "需要 Pillow 和 WebP 支持")
    def test_webp_save_failure_and_incremental_retry(self):
        source = self.root / PATH
        source.parent.mkdir(parents=True)
        Image.new("CMYK", (320, 480)).save(source)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        self.put_look(digest)
        small = self.root / f"build/images/480/{digest}.webp"
        large = self.root / f"build/images/1200/{digest}.webp"
        small.mkdir(parents=True)  # 同名目录让 480 档写入失败
        self.assertIn("警告", self.run_cli())
        with Image.open(large) as image:
            self.assertEqual(image.size, (320, 480))
            self.assertEqual(image.mode, "RGB")

        small.rmdir()
        os.utime(large, (1, 1))
        self.assertEqual(self.run_cli(), "")
        self.assertTrue(small.is_file())
        self.assertEqual(large.stat().st_mtime, 1)
