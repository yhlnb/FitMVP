"""fitcore — FitMVP 导购的共享核心（只用标准库）。

`scripts/validate_ids.py`（命令行）和产品后端都调用这里，规则只维护一份。
用法和公开 API 见 fitcore/README.md。
"""

from .api import run_check, run_match
from .cards import load_cards, load_dimensions
from .check import check
from .frontmatter import FrontmatterError, parse_frontmatter
from .hydrate import hydrate_result
from .match import candidates, match
from .paths import set_root
from .tables import load_colors, load_items, load_looks

__all__ = [
    "FrontmatterError", "candidates", "check", "hydrate_result", "load_cards", "load_colors",
    "load_dimensions", "load_items", "load_looks", "match", "parse_frontmatter", "run_check",
    "run_match", "set_root",
]
