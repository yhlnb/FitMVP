"""fitcore.check — 校验结构化结果块：编号存在、硬约束、价格上限、V4 跨领域追溯。"""

import re

from . import paths as P
from .tables import ITEM_ID_RE, LOOK_ID_RE, as_list, get_constraints, load_colors, load_items, load_looks, normalize_constraints, overlaps, parse_price_limit, parse_ranges, price_mark, split_cell
from .cards import RECOMMENDABLE_TIERS, TYPES, UNSURE, load_dimensions, load_entity_index, type_of_id


def dims_of(fm):
    out = {}
    for k, v in (fm.get("dims") or {}).items():
        out[k] = [str(x) for x in as_list(v) if x not in (None, "")]
    return out


# ---------- check 的 V4 扩展 ----------

BANNED_FALLBACK = ["松弛感拉满", "高级感", "百搭", "显气质", "轻松拿捏", "氛围感十足"]


def load_banned():
    """从 CLAUDE.md 第四节的引用行读禁用词；读不到时用内置列表。"""
    p = P.ROOT / "CLAUDE.md"
    if p.exists():
        in_sec = False
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                in_sec = "禁用词" in line
                continue
            if in_sec and line.startswith(">") and "、" in line:
                words = [w.strip() for w in line.lstrip("> ").split("、") if w.strip()]
                if words:
                    return words
    return BANNED_FALLBACK





def row_profile(row, dim_names):
    """索引行 → (概念集合, {维度: 取值集合})；索引没有这些列时返回 None。"""
    has = "挂接概念" in row or any(d in row for d in dim_names)
    if not has:
        return None
    concepts = set(split_cell(row.get("挂接概念")))
    if row.get("类型") == "审美概念":
        concepts.add(row["ID"])
    dims = {d: set(split_cell(row.get(d))) - {UNSURE} for d in dim_names if d in row}
    return concepts, dims


def shares(profile, concepts, dims):
    pc, pd = profile
    if pc & set(concepts):
        return True
    return any(pd.get(d, set()) & set(as_list(v)) for d, v in (dims or {}).items())


def check_v4(payload, looks, items, fails, notes):
    entity_ids = [str(x) for x in as_list(payload.get("entity_ids"))]
    anchors = [str(x) for x in as_list(payload.get("copy_anchors"))]
    origin = payload.get("origin") or {}
    copy = payload.get("copy") or ""
    if not (entity_ids or anchors or origin or copy):
        return
    ent_rows = load_entity_index(entity_ids + anchors)
    try:
        dim_names = list(load_dimensions())
    except (OSError, ValueError):
        dim_names = []

    def row_of(x):
        t = type_of_id(x)
        if t == "look":
            return looks.get(x)
        if t == "item":
            r = items.get(x)
            if r is None or "挂接概念" not in r:
                return r
            # 单品一般不单独挂概念：继承它所属 Look 的挂接概念
            inherited = set(split_cell(r.get("挂接概念")))
            for lid in split_cell(r.get("关联 Look IDs"), "/"):
                inherited |= set(split_cell((looks.get(lid) or {}).get("挂接概念")))
            return dict(r, 挂接概念="、".join(sorted(inherited)))
        return ent_rows.get(x)

    # 1) 新前缀的存在性、可推荐性、tier
    valid_entities = []
    for x in entity_ids:
        t = type_of_id(x)
        if t is None or t not in TYPES or not re.match(TYPES[t][1], x):
            fails.append(f"entity_ids「{x}」编号格式不对")
            continue
        if t in ("look", "item"):
            fails.append(f"entity_ids「{x}」是 {t}，请放进 look_ids / item_ids")
            continue
        if not TYPES[t][2]:
            fails.append(f"「{x}」是 {t}，不可被推荐（只能作为文案锚点写进 copy_anchors）")
            continue
        if x not in ent_rows:
            fails.append(f"「{x}」不在 {TYPES[t][0]}/index.md")
            continue
        valid_entities.append(x)
    recommended = [str(x) for x in as_list(payload.get("look_ids")) + as_list(payload.get("item_ids"))] + valid_entities
    for x in recommended:
        r = row_of(x)
        if r and "tier" in r and r["tier"] not in RECOMMENDABLE_TIERS:
            fails.append(f"「{x}」tier =「{r['tier']}」，只有收录 / 精选能被推荐")

    # 2) 关联可追溯
    o_concepts = [str(x) for x in as_list(origin.get("concepts"))]
    o_dims = origin.get("dims") or {}
    if origin:
        for x in recommended:
            r = row_of(x)
            if not r:
                continue
            prof = row_profile(r, dim_names)
            if prof is None:
                notes.append(f"「{x}」所在索引没有维度 / 概念列，跳过关联可追溯检查")
            elif not shares(prof, o_concepts, o_dims):
                fails.append(f"「{x}」和出发点没有共享的审美概念或维度值，关联不可追溯")

    # 3) 文案：禁用词
    for w in load_banned():
        if w and w in copy:
            fails.append(f"文案出现禁用词「{w}」")

    # 4) 文案锚点
    for x in anchors:
        r = row_of(x)
        if not r:
            fails.append(f"文案锚点「{x}」不在库里，不能用作推荐理由")
            continue
        if "tier" in r and r["tier"] not in RECOMMENDABLE_TIERS:
            fails.append(f"文案锚点「{x}」tier =「{r['tier']}」，只有收录 / 精选能被引用")
        names = [r.get(k) for k in ("名称", "姓名", "标题") if r.get(k)] + split_cell(r.get("别名"))
        if copy and names and not any(n in copy for n in names):
            fails.append(f"文案锚点「{x}」（{names[0]}）的名称没有出现在文案里")
        prof = row_profile(r, dim_names)
        if prof is None:
            continue
        ok = False
        for y in recommended:
            ry = row_of(y)
            py = row_profile(ry, dim_names) if ry else None
            if py and (prof[0] & py[0] or any(prof[1].get(d, set()) & v for d, v in py[1].items())):
                ok = True
                break
        if recommended and not ok:
            fails.append(f"文案锚点「{x}」和本次推荐的条目没有共享的审美概念或维度值")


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
    alt_ids = [str(x) for x in as_list(payload.get("alt_item_ids"))]

    price_limit = parse_price_limit(cons, errors)
    if errors:
        return 2, errors, notes

    entity_ids = [str(x) for x in as_list(payload.get("entity_ids"))]
    if not look_ids and not item_ids and not anchor_ids and not entity_ids and not alt_ids:
        fails.append("结果块为空：没有任何 look_ids / item_ids / anchor_item_ids / alt_item_ids / entity_ids")

    # 1) ID 存在性
    for lid in look_ids:
        if not LOOK_ID_RE.match(lid):
            fails.append(f"Look ID「{lid}」格式不对（应为三位数字，如 001）")
        elif lid not in looks:
            fails.append(f"Look ID「{lid}」不在 looks_db/index.md")
        else:
            p = P.ROOT / looks[lid]["文件路径"]
            if not p.exists():
                fails.append(f"Look {lid} 的文件路径不存在：{looks[lid]['文件路径']}")
    for iid in item_ids + anchor_ids + alt_ids:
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
        pm = price_mark(it, price_limit)
        if pm == "超限":
            fails.append(f"{iid} 价格 {it.get('价格')} 超过硬约束价格上限 {price_limit[0]:g} {price_limit[1]}")
        elif pm in ("价格待补", "币种不同未比较"):
            notes.append(f"{iid} {pm}：价格上限这一条未保证，回答里要如实说明")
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

    # 3b) 近似替代（V6.1）：库里没有用户要的色系时才用；不校验色系，其余照常
    if alt_ids:
        if not colors:
            fails.append("alt_item_ids 只用于色系缺口：constraints 里没有色系，近似替代应写进 item_ids")
        elif any(items[i].get("主色_色系") in colors for i in items if not cats or items[i]["品类"] in cats):
            fails.append(f"库里有满足色系 {colors} 的单品，不是缺口，不能用 alt_item_ids 绕开色系约束")
    for iid in alt_ids:
        if iid not in items:
            continue
        it = items[iid]
        if colors and it.get("主色_色系") in colors:
            fails.append(f"{iid} 满足色系 {colors}，应写进 item_ids，不是近似替代")
        if cats and it["品类"] not in cats:
            fails.append(f"近似替代 {iid} 品类 =「{it['品类']}」，不满足硬约束品类 {cats}")
        if price_mark(it, price_limit) == "超限":
            fails.append(f"近似替代 {iid} 价格 {it.get('价格')} 超过硬约束价格上限 {price_limit[0]:g} {price_limit[1]}")
        if look_ids and not set(it["关联 Look IDs"].split("/")) & set(look_ids):
            fails.append(f"近似替代 {iid} 的关联 Look「{it['关联 Look IDs']}」与本次推荐的 Look {look_ids} 无交集")
    if alt_ids:
        notes.append(f"近似替代 {alt_ids} 不是用户要的色系 {colors}，回答里要先说库内缺口，再说明这是近似色")

    # 4) V4：其他领域、出发点追溯、文案
    check_v4(payload, looks, items, fails, notes)

    return (1 if fails else 0), fails, notes
