"""fitcore.paths — 项目根目录与各数据文件路径。

其他模块一律以 `P.LOOKS_INDEX` 这种属性方式读路径，所以 set_root() 改完立即对所有模块生效。
后端和测试切换根目录都调用 set_root()。
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOOKS_INDEX = ROOT / "looks_db" / "index.md"
ITEMS_INDEX = ROOT / "items_db" / "index.md"
COLORS = ROOT / "schema" / "colors.md"
DIMENSIONS = ROOT / "schema" / "dimensions.md"
INTENT_GOLD = ROOT / "eval" / "intent-gold.md"
GOLD_DIR = ROOT / "eval" / "gold"

_RESET_HOOKS = []


def on_reset(fn):
    """注册切换根目录时要清空的缓存。"""
    _RESET_HOOKS.append(fn)
    return fn


def set_root(root):
    """切换项目根目录，并清空依赖旧根目录的缓存。"""
    global ROOT, LOOKS_INDEX, ITEMS_INDEX, COLORS, DIMENSIONS, INTENT_GOLD, GOLD_DIR
    ROOT = Path(root).resolve()
    LOOKS_INDEX = ROOT / "looks_db" / "index.md"
    ITEMS_INDEX = ROOT / "items_db" / "index.md"
    COLORS = ROOT / "schema" / "colors.md"
    DIMENSIONS = ROOT / "schema" / "dimensions.md"
    INTENT_GOLD = ROOT / "eval" / "intent-gold.md"
    GOLD_DIR = ROOT / "eval" / "gold"
    for fn in _RESET_HOOKS:
        fn()
