"""fitcore.cards — 维度词表、卡片类型与各库、逐张读取卡片（离线维护与内容编译用，不在导购检索中调用）。"""

import re

from . import paths as P
from .tables import LOOK_ID_RE, read_all_tables, read_table
from .frontmatter import FrontmatterError, parse_frontmatter


# ---------- V4 · 维度词表 ----------

def load_dimensions():
    """读 schema/dimensions.md → {维度: {mode, limit, required, values, synonyms}}（按总表顺序）。"""
    text = P.DIMENSIONS.read_text(encoding="utf-8")
    dims = {}
    for r in read_table(P.DIMENSIONS, "维度"):
        try:
            limit = int(r["上限"])
        except (KeyError, ValueError):
            raise ValueError(f"dimensions.md 维度「{r.get('维度')}」的上限不是数字")
        dims[r["维度"]] = {"mode": r["选择方式"], "limit": limit, "required": r["必填"] == "是",
                          "values": [], "synonyms": {}}
    current, header = None, None
    for line in text.splitlines():
        m = re.match(r"^###\s*维度[:：]\s*(\S+)", line)
        if m:
            current, header = m.group(1), None
            if current not in dims:
                raise ValueError(f"dimensions.md 有「### 维度：{current}」小节，但第一节总表里没有这个维度")
            continue
        if line.startswith("#"):
            current, header = None, None
            continue
        if current is None or not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            if cells[0] == "取值":
                header = cells
            continue
        if set(line.replace("|", "").strip()) <= set("-: "):
            continue
        row = dict(zip(header, cells))
        val = row["取值"]
        d = dims[current]
        d["values"].append(val)
        d["synonyms"][val] = val
        for w in re.split(r"[、,，]", row.get("同义词", "")):
            w = w.strip()
            if w and w not in ("—", "-"):
                d["synonyms"].setdefault(w, val)
    for name, d in dims.items():
        if d["mode"] != "自由" and not d["values"]:
            raise ValueError(f"dimensions.md 维度「{name}」没有取值表")
    return dims


# ---------- V4 · 卡片类型与库 ----------

TYPES = {
    #  type:       (库目录,        编号正则,                   可推荐)
    "look":      ("looks_db",    r"^\d{3}$",                True),
    "item":      ("items_db",    r"^ITM-\d{3,}$",           True),
    "aesthetic": ("concepts_db", r"^AES-\d{3,}$",           False),
    "idea":      ("concepts_db", r"^IDEA-\d{3,}$",          False),
    "person":    ("concepts_db", r"^PER-\d{3,}$",           False),
    "home":      ("home_db",     r"^HOM-\d{3,}$",           True),
    "arch":      ("arch_db",     r"^ARC-\d{3,}$",           True),
    "music":     ("music_db",    r"^MUS-\d{3,}$",           True),
    "art":       ("art_db",      r"^ART-\d{3,}$",           True),
    "film":      ("film_db",     r"^FLM-\d{3,}$",           True),
}
PREFIX_TYPE = {"AES": "aesthetic", "IDEA": "idea", "PER": "person", "HOM": "home", "ARC": "arch",
               "MUS": "music", "ART": "art", "FLM": "film", "ITM": "item"}
DB_NAMES = {"looks": "looks_db", "items": "items_db", "concepts": "concepts_db", "home": "home_db",
            "arch": "arch_db", "music": "music_db", "art": "art_db", "film": "film_db"}
NON_CARD_FILES = {"index.md", "sources.md", "README.md"}
TIERS = {"草稿", "收录", "精选"}
RECOMMENDABLE_TIERS = {"收录", "精选"}
LINK_KINDS = {"同一创作者", "引用", "致敬", "同一场景"}
NEIGHBOR_KINDS = {"相近", "对立"}
HOME_CATEGORIES = {"家具", "器物", "灯具", "织物", "空间"}
LAYER_POSITIONS = {"外层", "中层", "内层", "下装", "足部", "配饰"}
WARMTH_LEVELS = {"透气", "轻薄", "中厚", "厚实保暖", "防风不保暖"}
EMOTION_SUPPORT = ("质感", "结构", "体量", "色温", "明度", "饱和度")
UNSURE = "待人工确认"

COMMON_REQUIRED = ["id", "type", "title", "tier", "added"]
TYPE_REQUIRED = {
    "look": ["原图", "源ID", "sha256", "品牌", "季节", "风格", "场景", "温区", "痛点", "避雷", "items", "dims", "concepts",
             "检索描述"],
    "item": ["品类", "描述", "主色_色系", "主色_具体", "材质与厚度", "温区层", "looks", "检索描述"],
    "aesthetic": ["dims"],
    "idea": ["一句话释义", "衍生出的审美"],
    "person": ["领域", "dims", "concepts"],
    "home": ["类别", "材料", "source", "dims", "concepts"],
    "arch": ["建筑师", "地点", "材料", "source", "dims", "concepts"],
    "music": ["creator", "source", "dims", "concepts"],
    "art": ["creator", "source", "dims", "concepts"],
    "film": ["creator", "source", "dims", "concepts"],
}
# 带 dims 且必填维度必须有的类型（item 选填，idea 没有 dims）
DIMS_REQUIRED_TYPES = {"look", "aesthetic", "person", "home", "arch", "music", "art", "film"}


def type_of_id(cid):
    cid = str(cid)
    if LOOK_ID_RE.match(cid):
        return "look"
    return PREFIX_TYPE.get(cid.split("-")[0]) if "-" in cid else None


def card_files():
    """离线维护用：列出所有库里的卡片文件（不含 index.md / sources.md）。"""
    out = []
    for db in sorted(set(v[0] for v in TYPES.values())):
        d = P.ROOT / db
        if d.is_dir():
            out += sorted(p for p in d.glob("*.md") if p.name not in NON_CARD_FILES)
    return out


def load_cards():
    """离线维护用：读所有卡片的 frontmatter → (cards, errors)。cards: [{path, fm}]。"""
    cards, errors = [], []
    for p in card_files():
        rel = p.relative_to(P.ROOT).as_posix()
        try:
            fm, _ = parse_frontmatter(p.read_text(encoding="utf-8"))
        except FrontmatterError as e:
            errors.append((rel, f"frontmatter 解析失败：{e}"))
            continue
        if fm is None:
            errors.append((rel, "缺 frontmatter（V4 卡片必须以 --- 开头，见 schema/cards.md）"))
            continue
        cards.append({"path": rel, "fm": fm})
    return cards, errors


def load_entity_index(ids):
    """按编号前缀读对应库的 index.md（只读索引，不读卡片）→ {id: 行}。"""
    rows = {}
    dbs = {TYPES[t][0] for t in (type_of_id(x) for x in ids) if t in TYPES and t not in ("look", "item")}
    for db in dbs:
        p = P.ROOT / db / "index.md"
        if p.exists():
            for r in read_all_tables(p, "ID"):
                rows[r["ID"]] = r
    return rows
