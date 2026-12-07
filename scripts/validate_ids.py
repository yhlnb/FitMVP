#!/usr/bin/env python3
"""FitMVP V2 · 推荐结果 ID 与硬约束校验（仅标准库）。

只读三张表：looks_db/index.md、items_db/index.md、schema/colors.md。
不打开任何 Look 卡片正文，符合 CLAUDE.md 的检索铁律。

用法
----
1) 校验 skills/02 输出的结构化结果块（文件或 stdin）：
     python3 scripts/validate_ids.py check result.json
     python3 scripts/validate_ids.py check - <<'JSON' ... JSON

   JSON 格式：
     {
       "query": "用户原话（可选，仅记录）",
       "gui":   {"色系": ["驼卡其色系"], "品类": ["外套"], "温区": "16–25℃"},
       "look_ids": ["001", "013"],
       "item_ids": ["ITM-001"]
     }
   gui 中任一键缺省或为 null / 空列表 = 该维度不设约束。
   色系可写受控词表里的色系名，也可写同义词（如「驼色」），脚本按词表归一。

2) 按硬约束列出合法候选（重选时用，替代模型自己理解颜色文本）：
     python3 scripts/validate_ids.py candidates --color 驼色 --category 外套 --temp 12–18℃

退出码：0 = 通过，1 = 不通过，2 = 输入 / 数据错误。
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOOKS_INDEX = ROOT / "looks_db" / "index.md"
ITEMS_INDEX = ROOT / "items_db" / "index.md"
COLORS = ROOT / "schema" / "colors.md"

LOOK_ID_RE = re.compile(r"^\d{3}$")
ITEM_ID_RE = re.compile(r"^ITM-\d{3}$")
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
    return {r["ID"]: r for r in read_table(LOOKS_INDEX, "ID")}


def load_items():
    return {r["Item ID"]: r for r in read_table(ITEMS_INDEX, "Item ID")}


def load_colors():
    """返回 (色系集合, 同义词 -> 色系)。"""
    families, synonyms = set(), {}
    for r in read_table(COLORS, "色系"):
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


# ---------- 归一 GUI 参数 ----------

def as_list(v):
    if v is None or v == "":
        return []
    return [v] if isinstance(v, str) else list(v)


def normalize_gui(gui, families, synonyms, errors, notes):
    color_in = as_list(gui.get("色系"))
    colors = []
    for c in color_in:
        if c in synonyms:
            fam = synonyms[c]
            if fam != c:
                notes.append(f"GUI 颜色「{c}」按词表归一为「{fam}」")
            colors.append(fam)
        else:
            errors.append(f"GUI 颜色「{c}」不在 schema/colors.md 词表或同义词里，请让用户在 GUI 里选色系")
    cats = as_list(gui.get("品类"))
    for c in cats:
        if c not in CATEGORIES:
            errors.append(f"GUI 品类「{c}」不在枚举 {sorted(CATEGORIES)} 里")
    temp = gui.get("温区") or ""
    temp_ranges = parse_ranges(temp) if temp else []
    if temp and not temp_ranges:
        errors.append(f"GUI 温区「{temp}」无法解析（应形如 16–25℃ / 5℃以下 / 18℃以上）")
    return colors, cats, temp, temp_ranges


# ---------- check ----------

def check(payload):
    looks, items = load_looks(), load_items()
    families, synonyms = load_colors()
    errors, fails, notes = [], [], []

    gui = payload.get("gui") or {}
    colors, cats, temp, temp_ranges = normalize_gui(gui, families, synonyms, errors, notes)
    look_ids = [str(x) for x in as_list(payload.get("look_ids"))]
    item_ids = [str(x) for x in as_list(payload.get("item_ids"))]

    if errors:
        return 2, errors, notes

    if not look_ids and not item_ids:
        fails.append("结果块为空：没有任何 look_ids / item_ids")

    # 1) ID 存在性
    for lid in look_ids:
        if not LOOK_ID_RE.match(lid):
            fails.append(f"Look ID「{lid}」格式不对（应为三位数字，如 001）")
        elif lid not in looks:
            fails.append(f"Look ID「{lid}」不在 looks_db/index.md")
        else:
            p = ROOT / looks[lid]["文件路径"]
            if not p.exists():
                fails.append(f"Look {lid} 的文件路径不存在：{looks[lid]['文件路径']}")
    for iid in item_ids:
        if not ITEM_ID_RE.match(iid):
            fails.append(f"Item ID「{iid}」格式不对（应为 ITM-三位数字）")
        elif iid not in items:
            fails.append(f"Item ID「{iid}」不在 items_db/index.md")

    # 2) 硬约束
    for lid in look_ids:
        if lid in looks and temp_ranges:
            lr = parse_ranges(looks[lid]["温区"])
            if not lr:
                fails.append(f"Look {lid} 温区「{looks[lid]['温区']}」无法解析")
            elif not overlaps(lr, temp_ranges):
                fails.append(f"Look {lid} 温区「{looks[lid]['温区']}」与 GUI 温区「{temp}」无交集")
    for iid in item_ids:
        if iid not in items:
            continue
        it = items[iid]
        fam = it.get("主色_色系", "")
        if fam not in families:
            fails.append(f"{iid} 的主色_色系「{fam}」不在受控词表（数据需修复）")
        if colors and fam not in colors:
            fails.append(f"{iid} 主色_色系 =「{fam}」（具体：{it.get('主色_具体', '')}），不满足 GUI 色系 {colors}")
        if cats and it["品类"] not in cats:
            fails.append(f"{iid} 品类 =「{it['品类']}」，不满足 GUI 品类 {cats}")
        # 一致性：推荐的单品必须出现在推荐的 Look 里（有 look_ids 时）
        if look_ids:
            linked = set(it["关联 Look IDs"].split("/"))
            if not linked & set(look_ids):
                fails.append(f"{iid} 的关联 Look「{it['关联 Look IDs']}」与本次推荐的 Look {look_ids} 无交集")

    return (1 if fails else 0), fails, notes


# ---------- candidates ----------

def candidates(color, category, temp, limit):
    looks, items = load_looks(), load_items()
    families, synonyms = load_colors()
    errors, notes = [], []
    gui = {"色系": color, "品类": category, "温区": temp}
    colors, cats, temp, temp_ranges = normalize_gui(gui, families, synonyms, errors, notes)
    if errors:
        return 2, errors, notes, [], []
    ok_items = [
        it for it in items.values()
        if (not colors or it["主色_色系"] in colors) and (not cats or it["品类"] in cats)
    ]
    ok_looks = [
        lk for lk in looks.values()
        if not temp_ranges or overlaps(parse_ranges(lk["温区"]), temp_ranges)
    ]
    if colors or cats:
        linked = set()
        for it in ok_items:
            linked |= set(it["关联 Look IDs"].split("/"))
        ok_looks = [lk for lk in ok_looks if lk["ID"] in linked]
        ok_look_ids = {lk["ID"] for lk in ok_looks}
        if temp_ranges:
            ok_items = [it for it in ok_items if set(it["关联 Look IDs"].split("/")) & ok_look_ids]
    return 0, [], notes, ok_items[:limit], ok_looks[:limit]


# ---------- CLI ----------

def main(argv=None):
    ap = argparse.ArgumentParser(description="FitMVP 推荐结果 ID / 硬约束校验")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="校验结构化结果块 JSON")
    c.add_argument("file", help="JSON 文件路径，- 表示从 stdin 读")
    d = sub.add_parser("candidates", help="按硬约束列出合法候选")
    d.add_argument("--color", action="append", help="色系或同义词，可多次")
    d.add_argument("--category", action="append", help="品类，可多次")
    d.add_argument("--temp", help="温区，如 16–25℃")
    d.add_argument("--limit", type=int, default=30)
    a = ap.parse_args(argv)

    try:
        if a.cmd == "check":
            raw = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
            payload = json.loads(raw)
            code, reasons, notes = check(payload)
            label = {0: "通过", 1: "不通过", 2: "输入错误"}[code]
            print(f"校验结果：{label}")
            for n in notes:
                print(f"  · 说明：{n}")
            for r in reasons:
                print(f"  ✘ {r}")
            if code == 0:
                print(f"  ✔ looks={payload.get('look_ids') or []} items={payload.get('item_ids') or []} 全部存在且满足 GUI 硬约束")
            return code
        code, reasons, notes, its, lks = candidates(a.color, a.category, a.temp, a.limit)
        for n in notes:
            print(f"说明：{n}")
        if code:
            for r in reasons:
                print(f"✘ {r}")
            return code
        print(f"合法单品候选 {len(its)} 条：")
        for it in its:
            print(f"  {it['Item ID']} | {it['品类']} | {it['主色_色系']}（{it['主色_具体']}）| {it['单品描述（版型+特征）']} | Look {it['关联 Look IDs']}")
        print(f"合法 Look 候选 {len(lks)} 条：")
        for lk in lks:
            print(f"  {lk['ID']} | {lk['风格']} | {lk['适用场景']} | {lk['温区']} | {lk['文件路径']}")
        if not its and not lks:
            print("库里没有符合条件的候选")
            return 1
        return 0
    except (ValueError, json.JSONDecodeError, OSError) as e:
        print(f"校验结果：输入错误\n  ✘ {e}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
