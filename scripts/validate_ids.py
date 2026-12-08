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
       "constraints": {"色系": ["驼卡其色系"], "品类": ["外套"], "温区": "16–25℃"},
       "look_ids": ["001", "013"],
       "item_ids": ["ITM-001"],
       "anchor_item_ids": ["ITM-048"]
     }
   constraints（硬约束）中任一键缺省或为 null / 空列表 = 该维度不设约束。
   兼容 V2：旧结果块里的 "gui" 键按 constraints 读取。
   constraints 只写用户明说的硬约束；推断条件写在 inferred 等其他键里，脚本不校验。
   anchor_item_ids（V3，可选）：用户单品在库里的对应款。只校验存在、且属于某个推荐 Look，
   不受 constraints 色系 / 品类约束（锚点和推荐单品通常颜色、品类都不同）。
   色系可写受控词表里的色系名，也可写同义词（如「驼色」），脚本按词表归一。

2) 按硬约束列出合法候选（重选时用，替代模型自己理解颜色文本）：
     python3 scripts/validate_ids.py candidates --color 驼色 --category 外套 --temp 12–18℃

3) 双库对比（V3）：把用户输入即时拆成的结构化查询，同时和两张索引比对：
     python3 scripts/validate_ids.py match - <<'JSON' ... JSON

   JSON 格式（字段名与两张索引的列名一致）：
     {
       "constraints": {"温区": "5℃"},
       "look_query": {"温区": "12–20℃"},
       "item_queries": [
         {"角色": "持有", "品类": "外套", "主色_色系": "黑色系", "适用温区层": "外层·防风不保暖"}
       ]
     }
   只计算能精确比对的字段：品类、主色_色系、适用温区层、温区。
   单品得分 = 色系相同 2 分 + 层位相同 1 分 + 保暖等级相同 1 分（品类不同直接排除）；
   Look 的「单品匹配分」= 每个单品查询在该 Look 里最高单品得分之和，用来找两个库都命中的 Look。
   风格、场景、版型、材质等自由文本不在这里打分，由模型在输出的候选行上判断。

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


# ---------- check ----------

def check(payload):
    looks, items = load_looks(), load_items()
    families, synonyms = load_colors()
    errors, fails, notes = [], [], []

    cons = get_constraints(payload)
    colors, cats, temp, temp_ranges = normalize_constraints(cons, families, synonyms, errors, notes)
    look_ids = [str(x) for x in as_list(payload.get("look_ids"))]
    item_ids = [str(x) for x in as_list(payload.get("item_ids"))]
    anchor_ids = [str(x) for x in as_list(payload.get("anchor_item_ids"))]

    if errors:
        return 2, errors, notes

    if not look_ids and not item_ids and not anchor_ids:
        fails.append("结果块为空：没有任何 look_ids / item_ids / anchor_item_ids")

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
    for iid in item_ids + anchor_ids:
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
                fails.append(f"Look {lid} 温区「{looks[lid]['温区']}」与硬约束温区「{temp}」无交集")
    for iid in item_ids:
        if iid not in items:
            continue
        it = items[iid]
        fam = it.get("主色_色系", "")
        if fam not in families:
            fails.append(f"{iid} 的主色_色系「{fam}」不在受控词表（数据需修复）")
        if colors and fam not in colors:
            fails.append(f"{iid} 主色_色系 =「{fam}」（具体：{it.get('主色_具体', '')}），不满足硬约束色系 {colors}")
        if cats and it["品类"] not in cats:
            fails.append(f"{iid} 品类 =「{it['品类']}」，不满足硬约束品类 {cats}")
        # 一致性：推荐的单品必须出现在推荐的 Look 里（有 look_ids 时）
        if look_ids:
            linked = set(it["关联 Look IDs"].split("/"))
            if not linked & set(look_ids):
                fails.append(f"{iid} 的关联 Look「{it['关联 Look IDs']}」与本次推荐的 Look {look_ids} 无交集")

    # 3) 锚点对应款（V3）：只查存在性和是否属于推荐 Look，不套硬约束色系 / 品类
    for iid in anchor_ids:
        if iid in items and look_ids:
            linked = set(items[iid]["关联 Look IDs"].split("/"))
            if not linked & set(look_ids):
                fails.append(f"锚点 {iid} 的关联 Look「{items[iid]['关联 Look IDs']}」与本次推荐的 Look {look_ids} 无交集")

    return (1 if fails else 0), fails, notes


# ---------- candidates ----------

def candidates(color, category, temp, limit):
    looks, items = load_looks(), load_items()
    families, synonyms = load_colors()
    errors, notes = [], []
    cons = {"色系": color, "品类": category, "温区": temp}
    colors, cats, temp, temp_ranges = normalize_constraints(cons, families, synonyms, errors, notes)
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


# ---------- match（V3 双库对比） ----------

LAYER_ORDER = {"✔": 0, "△": 1, "–": 2, "▽": 3}


def covers(look_ranges, q_ranges):
    return all(any(lo <= qlo and hi >= qhi for lo, hi in look_ranges) for qlo, qhi in q_ranges)


def split_layer(text):
    parts = [p.strip() for p in (text or "").split("·", 1)]
    return (parts + ["", ""])[:2]


def match(payload, top_items, top_looks):
    looks, items = load_looks(), load_items()
    families, synonyms = load_colors()
    errors, notes = [], []
    _, _, gtemp, gtemp_ranges = normalize_constraints(get_constraints(payload), families, synonyms, errors, notes)
    lq = payload.get("look_query") or {}
    qtemp = lq.get("温区") or ""
    q_ranges = parse_ranges(qtemp) if qtemp else []
    if qtemp and not q_ranges:
        errors.append(f"look_query 温区「{qtemp}」无法解析")

    item_results, look_hits = [], {}
    for k, q in enumerate(payload.get("item_queries") or [], 1):
        cat = q.get("品类") or ""
        if cat and cat not in CATEGORIES:
            errors.append(f"item_queries[{k}] 品类「{cat}」不在枚举 {sorted(CATEGORIES)} 里")
        color = q.get("主色_色系") or ""
        if color and color != "待人工确认":
            if color in synonyms:
                color = synonyms[color]
            else:
                errors.append(f"item_queries[{k}] 颜色「{color}」不在 schema/colors.md 词表或同义词里")
        elif color == "待人工确认":
            color = ""
        q_pos, q_warm = split_layer(q.get("适用温区层"))
        rows = []
        for it in items.values():
            if cat and it["品类"] != cat:
                continue
            i_pos, i_warm = split_layer(it["适用温区层"])
            m_color = "–" if not color else ("✔" if it["主色_色系"] == color else "✘")
            m_pos = "–" if not q_pos else ("✔" if i_pos == q_pos else "✘")
            m_warm = "–" if not q_warm or "待人工确认" in q_warm else ("✔" if i_warm == q_warm else "✘")
            score = 2 * (m_color == "✔") + (m_pos == "✔") + (m_warm == "✔")
            rows.append((score, it, m_color, m_pos, m_warm))
        rows.sort(key=lambda r: (-r[0], r[1]["Item ID"]))
        rows = rows[:top_items]
        for score, it, *_ in rows:
            if score <= 0:
                continue
            for lid in it["关联 Look IDs"].split("/"):
                best = look_hits.setdefault(lid, {})
                best[k] = max(best.get(k, 0), score)
        item_results.append((k, q, color, rows))
    if errors:
        return 2, errors, notes, [], [], 0

    look_rows, excluded = [], 0
    for lid, lk in looks.items():
        lr = parse_ranges(lk["温区"])
        if gtemp_ranges and not overlaps(lr, gtemp_ranges):
            excluded += 1
            continue
        if not q_ranges:
            mark = "–"
        elif covers(lr, q_ranges):
            mark = "✔"
        elif overlaps(lr, q_ranges):
            mark = "△"
        else:
            mark = "▽"
        look_rows.append((sum(look_hits.get(lid, {}).values()), mark, lk))
    look_rows.sort(key=lambda r: (-r[0], LAYER_ORDER[r[1]], r[2]["ID"]))
    if item_results:
        look_rows = look_rows[:top_looks]
    return 0, [], notes, item_results, look_rows, excluded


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
    m = sub.add_parser("match", help="V3 双库对比：结构化查询同时比对 Look 索引与单品索引")
    m.add_argument("file", help="JSON 文件路径，- 表示从 stdin 读")
    m.add_argument("--top-items", type=int, default=8, help="每个单品查询保留的候选数")
    m.add_argument("--top-looks", type=int, default=10, help="有单品查询时保留的 Look 候选数；没有单品查询时列出全部")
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
                print(f"  ✔ looks={payload.get('look_ids') or []} items={payload.get('item_ids') or []} anchors={payload.get('anchor_item_ids') or []} 全部存在且满足硬约束")
            return code
        if a.cmd == "match":
            raw = sys.stdin.read() if a.file == "-" else Path(a.file).read_text(encoding="utf-8")
            code, reasons, notes, item_results, look_rows, excluded = match(json.loads(raw), a.top_items, a.top_looks)
            for n in notes:
                print(f"说明：{n}")
            if code:
                print("对比结果：输入错误")
                for r in reasons:
                    print(f"  ✘ {r}")
                return code
            for k, q, color, rows in item_results:
                label = "、".join(f"{x}={q[x]}" for x in ("角色", "品类", "主色_色系", "适用温区层") if q.get(x))
                print(f"【单品库 · 查询 {k}】{label or '（无可比字段）'}")
                if not rows:
                    print("  库里没有同品类单品")
                for score, it, mc, mp, mw in rows:
                    print(f"  {it['Item ID']} | {it['品类']} | 色系{mc} 层位{mp} 保暖{mw} | {it['主色_色系']}（{it['主色_具体']}）| {it['单品描述（版型+特征）']} | {it['材质与厚度属性']} | {it['适用温区层']} | Look {it['关联 Look IDs']}")
            print(f"【Look 库】温区标记：✔ 覆盖 / △ 部分重叠 / ▽ 无交集 / – 未给温区" + (f"；按硬约束温区淘汰 {excluded} 套" if excluded else ""))
            for hits, mark, lk in look_rows:
                print(f"  {lk['ID']} | 单品匹配分 {hits} | 温区{mark} {lk['温区']} | {lk['风格']} | {lk['适用场景']} | 痛点：{lk['解决的核心痛点']} | 避雷：{lk['避雷人群']} | {lk['文件路径']}")
            if not look_rows and not any(r for *_, r in item_results):
                print("库里没有符合条件的候选")
                return 1
            return 0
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
