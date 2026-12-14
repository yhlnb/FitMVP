"""编译三库到 build/。用法：python3 scripts/build_library.py [--skip-webp]

library.json 的 looks / items / concepts 按编号索引，每条保留卡片字段，
另附 body（Markdown 正文）和 index（原索引行）。
images.json 是按原图 SHA-256 去重的列表。卡片保留原有短哈希，
清单用 DATA 快照或文件补全，转码输出 images/{宽度上限}/{完整哈希}.webp。
已有的档位文件会跳过，修改转码参数后需移除对应旧文件才能重建。
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fitcore
from fitcore.hydrate import load_data_snapshot
from fitcore.tables import read_all_tables


def compile_library(root):
    fitcore.set_root(root)
    indexes = {
        "looks": fitcore.load_looks(),
        "items": fitcore.load_items(),
        "concepts": {r["ID"]: r for r in read_all_tables(root / "concepts_db/index.md", "ID")},
    }
    groups = {f"{name}_db": name for name in indexes}
    library = {name: {} for name in indexes}
    cards, errors = fitcore.load_cards()
    for path, error in errors:
        if Path(path).parent.name in groups:
            raise ValueError(f"{path}：{error}")

    for card in cards:
        path, fields = Path(card["path"]), card["fm"]
        name = groups.get(path.parent.name)
        if not name:
            continue
        cid = fields.get("id")
        if not cid or cid in library[name]:
            raise ValueError(f"{path}：编号缺失或重复 {cid}")
        # load_cards 只返回结构化字段，正文也交给 fitcore 提取。
        _, body = fitcore.parse_frontmatter((root / path).read_text(encoding="utf-8"))
        library[name][cid] = {**fields, "body": body, "index": indexes[name].get(cid)}

    for name, rows in indexes.items():
        diff = rows.keys() ^ library[name].keys()
        if diff:
            raise ValueError(f"{name}_db 卡片与索引编号不一致：{', '.join(sorted(diff))}")
    return library


def warn(message):
    print(f"警告：{message}", file=sys.stderr)


def image_record(card, snapshot, prefix):
    """源 ID 发生漂移时，按卡片短哈希反查，避免选错原图。"""
    record = snapshot.get(card.get("源ID"), {})
    if not prefix or (record.get("sha256") or "").startswith(prefix):
        return record
    matches = [r for r in snapshot.values() if (r.get("sha256") or "").startswith(prefix)]
    if len({r["sha256"] for r in matches}) > 1:
        raise ValueError(f"{card['id']}：sha256 前缀不唯一 {prefix}")
    return matches[0] if matches else {}


def image_manifest(root, library):
    images = {}
    for group, kind in (("looks", "look"), ("items", "item")):
        snapshot = load_data_snapshot(kind) or {}
        for card in library[group].values():
            prefix = (card.get("sha256") or "").lower()
            if not prefix and not card.get("原图"):
                continue
            record = image_record(card, snapshot, prefix)
            digest = record.get("sha256") or prefix
            path = record.get("image_path") or card.get("原图")
            if not path:
                warn(f"{card['id']} 缺少原图路径")
                continue
            # 只检查路径分量，允许 worktree 的 images 目录软链接到本地原图库。
            relative = Path(path)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"{card['id']}：原图路径超出 DATA/data/：{path}")
            if not relative.is_relative_to("DATA/data"):
                relative = Path("DATA/data") / relative
            path = relative.as_posix()
            source = root / relative
            if source.is_file():
                try:
                    actual = hashlib.sha256(source.read_bytes()).hexdigest()
                except OSError as exc:
                    warn(f"{path} 无法读取，跳过该图：{exc}")
                    continue
                if not actual.startswith(digest):
                    warn(f"{path} 与 sha256 不符，跳过该图")
                    continue
                digest = actual
            else:
                warn(f"原图文件不存在：{path}")
            if not re.fullmatch(r"[0-9a-f]{12,64}", digest):
                raise ValueError(f"{card['id']}：无效的 sha256 {digest}")
            # 同一原图可能被 Look 和单品分别引用，优先使用本地存在的路径。
            if digest in images:
                if source.is_file() and not (root / images[digest]["image_path"]).is_file():
                    images[digest]["image_path"] = path
                continue
            images[digest] = {
                "sha256": digest,
                "image_path": path,
                "brand": record.get("brand") or card.get("品牌", ""),
                "source_page_url": (record.get("source_page_url") or card.get("source")
                                    or record.get("product_url") or card.get("购买链接", "")),
            }
    return list(images.values())


def transcode(root, images):
    try:
        from PIL import Image, ImageOps, features
    except ImportError:
        warn("未安装 Pillow，跳过 WebP 转码")
        return
    if not features.check("webp"):
        warn("Pillow 不支持 WebP，跳过转码")
        return

    for entry in images:
        source = root / entry["image_path"]
        if not source.is_file():
            continue
        filename = f"{entry['sha256']}.webp"
        targets = {tier: root / "build/images" / str(tier) / filename for tier in (480, 1200)}
        pending = {tier: dest for tier, dest in targets.items() if not dest.is_file()}
        if not pending:
            continue
        try:
            with Image.open(source) as original:
                image = ImageOps.exif_transpose(original)
                if image.mode not in ("RGB", "RGBA"):
                    image = image.convert("RGB")
        except (OSError, ValueError) as exc:
            warn(f"{source} 无法读取，跳过转码：{exc}")
            continue
        for tier, dest in pending.items():
            width = min(tier, image.width)
            height = max(1, round(image.height * width / image.width))
            try:
                output = image
                if width < image.width:
                    output = image.resize((width, height), Image.Resampling.LANCZOS)
                dest.parent.mkdir(parents=True, exist_ok=True)
                # 只在写完后发布，避免下次增量编译跳过未写完的文件。
                with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
                    staged = Path(tmp) / filename
                    output.save(staged, quality=85)
                    staged.replace(dest)
            except (OSError, ValueError) as exc:
                warn(f"{dest} 无法保存，跳过该档：{exc}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT, help="FitMVP 根目录")
    parser.add_argument("--skip-webp", action="store_true", help="只生成 JSON")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        library = compile_library(root)
        images = image_manifest(root, library)
        build = root / "build"
        build.mkdir(exist_ok=True)
        for name, data in (("library", library), ("images", images)):
            (build / f"{name}.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if not args.skip_webp:
            transcode(root, images)
    except (ValueError, OSError) as exc:
        print(f"编译失败：{exc}", file=sys.stderr)
        return 1
    print(f"编译完成：Look {len(library['looks'])}，单品 {len(library['items'])}，"
          f"概念 {len(library['concepts'])}，原图 {len(images)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
