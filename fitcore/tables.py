"""fitcore.tables — 索引表读取、受控颜色词表、温区与硬约束归一、价格与购买链接。在线导购只读这些表，不打开卡片正文。"""

import re

from . import paths as P


LOOK_ID_RE = re.compile(r"^\d{3}$")
ITEM_ID_RE = re.compile(r"^ITM-\d{3,}$")
CATEGORIES = {"外套", "内搭", "下装", "鞋履", "包袋配饰"}
SPECIAL_COLORS = {"多色/拼色", "待人工确认"}


# ---------- 读表 ----------

def read_table(path, first_col):
    """读取 markdown 表格，返回 [ {表头: 值} ]。first_col 用来定位表头行。"""
    rows, header = [], None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            if header is not None and rows:
                break
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            if cells and cells[0] == first_col:
                header = cells
            continue
        if set(line.replace("|", "").strip()) <= set("-: "):
            continue
        if len(cells) != len(header):
            raise ValueError(f"{path.name} 列数不对：{line}")
        rows.append(dict(zip(header, cells)))
    if header is None:
        raise ValueError(f"{path.name} 找不到以「{first_col}」开头的表头")
    return rows


def load_looks():
    return {r["ID"]: r for r in read_table(P.LOOKS_INDEX, "ID")}


def load_items():
    return {r["Item ID"]: r for r in read_table(P.ITEMS_INDEX, "Item ID")}


def load_colors():
    """返回 (色系集合, 同义词 -> 色系)。"""
    families, synonyms = set(), {}
    for r in read_table(P.COLORS, "色系"):
        fam = r["色系"]
        families.add(fam)
        synonyms[fam] = fam
        for w in re.split(r"[、,，]", r.get("同义词（用户可能这么说 → 都归到本色系）", "")):
            w = w.strip()
            if w:
                synonyms.setdefault(w, fam)
    families |= SPECIAL_COLORS
    for s in SPECIAL_COLORS:
        synonyms[s] = s
    return families, synonyms


# ---------- 温区 ----------

RANGE_RE = re.compile(r"(-?\d+)\s*[–\-~～至到]\s*(-?\d+)\s*℃")
BELOW_RE = re.compile(r"(-?\d+)\s*℃\s*以下")
ABOVE_RE = re.compile(r"(-?\d+)\s*℃\s*以上")
SINGLE_RE = re.compile(r"(-?\d+)\s*℃")


def parse_ranges(text):
    """把「单穿 12–20℃ / 叠穿 0–8℃」「5℃以下」等解析成 [(lo, hi)]。"""
    out = [(int(a), int(b)) for a, b in RANGE_RE.findall(text)]
    out += [(-50, int(x)) for x in BELOW_RE.findall(text)]
    out += [(int(x), 50) for x in ABOVE_RE.findall(text)]
    if not out:  # 单点温度，如「12℃」「12℃左右」
        out = [(int(x), int(x)) for x in SINGLE_RE.findall(text)]
    return out


def overlaps(a, b):
    return any(lo1 <= hi2 and lo2 <= hi1 for lo1, hi1 in a for lo2, hi2 in b)


# ---------- 归一硬约束 ----------

def as_list(v):
    if v is None or v == "":
        return []
    return [v] if isinstance(v, str) else list(v)


def normalize_constraints(cons, families, synonyms, errors, notes):
    color_in = as_list(cons.get("色系"))
    colors = []
    for c in color_in:
        if c in synonyms:
            fam = synonyms[c]
            if fam != c:
                notes.append(f"颜色「{c}」按词表归一为「{fam}」")
            colors.append(fam)
        else:
            errors.append(f"颜色「{c}」不在 schema/colors.md 词表或同义词里，请问用户更接近哪个色系")
    cats = as_list(cons.get("品类"))
    for c in cats:
        if c not in CATEGORIES:
            errors.append(f"品类「{c}」不在枚举 {sorted(CATEGORIES)} 里")
    temp = cons.get("温区") or ""
    temp_ranges = parse_ranges(temp) if temp else []
    if temp and not temp_ranges:
        errors.append(f"温区「{temp}」无法解析（应形如 16–25℃ / 5℃以下 / 18℃以上）")
    return colors, cats, temp, temp_ranges


def get_constraints(payload):
    """V3 用 constraints；兼容 V2 结果块里的 gui。"""
    return payload.get("constraints") or payload.get("gui") or {}


# ---------- V5 · 价格与购买链接 ----------

CURRENCIES = {"CNY", "JPY", "USD", "EUR", "GBP"}
CURRENCY_WORDS = {"元": "CNY", "人民币": "CNY", "RMB": "CNY", "日元": "JPY", "円": "JPY", "美元": "USD",
                  "欧元": "EUR", "英镑": "GBP"}
PRICE_LIMIT_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([A-Za-z]{3}|元|人民币|日元|円|美元|欧元|英镑)?\s*(?:以内|以下|内)?\s*$")
PRICE_CELL_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*([A-Z]{3})\s*$")
PLACEHOLDER_HOST_RE = re.compile(r"(^|\.)(example\.(com|org|net)|example|invalid|localhost)$", re.I)


def _currency(word):
    if not word:
        return "CNY"
    w = word.strip()
    return CURRENCY_WORDS.get(w, CURRENCY_WORDS.get(w.upper(), w.upper()))


def parse_price_limit(cons, errors):
    """constraints.价格上限 → (金额, 币种)；没写返回 None。"""
    raw = cons.get("价格上限")
    if raw in (None, ""):
        return None
    m = PRICE_LIMIT_RE.match(str(raw))
    cur = _currency(m.group(2)) if m else ""
    if not m or cur not in CURRENCIES:
        errors.append(f"价格上限「{raw}」无法解析（应形如 500 / 500元 / 500 CNY / 20000 JPY，币种只认 {sorted(CURRENCIES)}）")
        return None
    return float(m.group(1)), cur


def parse_price_cell(text):
    """索引「价格」列「1280 JPY」→ (1280.0, 'JPY')；空或 — 返回 None。"""
    m = PRICE_CELL_RE.match(str(text or ""))
    return (float(m.group(1)), m.group(2)) if m else None


def price_mark(row, limit):
    """单品相对价格上限的标记：✔ / 超限 / 价格待补 / 币种不同未比较；没有上限返回 –。"""
    if not limit:
        return "–"
    price = parse_price_cell(row.get("价格"))
    if price is None:
        return "价格待补"
    if price[1] != limit[1]:
        return "币种不同未比较"
    return "✔" if price[0] <= limit[0] else "超限"


def is_placeholder_url(url):
    """空、非 http(s)、或 example.com / localhost 等占位地址。"""
    from urllib.parse import urlparse
    u = str(url or "").strip()
    if not u:
        return True
    pr = urlparse(u)
    if pr.scheme not in ("http", "https") or not pr.hostname:
        return True
    return bool(PLACEHOLDER_HOST_RE.search(pr.hostname))


# ---------- V4 · 通用：多表读取 ----------

def read_all_tables(path, first_col):
    """读取文件里所有以 first_col 开头的表格，合并返回 [ {表头: 值} ]（各表表头可不同）。"""
    rows, header = [], None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            header = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if header is None:
            if cells and cells[0] == first_col:
                header = cells
            continue
        if set(line.replace("|", "").strip()) <= set("-: "):
            continue
        if len(cells) != len(header):
            raise ValueError(f"{path.name} 列数不对：{line}")
        rows.append(dict(zip(header, cells)))
    return rows


def split_cell(text, sep="、"):
    """索引单元格里的列表：「粗粝、哑光」→ ['粗粝', '哑光']；「—」或空 → []。"""
    text = (text or "").strip()
    if not text or text in ("—", "-", "–"):
        return []
    return [x.strip() for x in re.split(sep, text) if x.strip()]
